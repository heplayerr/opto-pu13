import { useEffect, useRef, useState } from 'react';
import {
  Play,
  Square,
  Zap,
  Upload,
  Video,
  Image as ImageIcon,
  Radio,
  AlertCircle,
  Eye,
  RotateCcw,
  Download,
} from 'lucide-react';
import { api, wsLiveUrl } from '../api';
import type {
  CycleDetail,
  CycleProgram,
  FrameAnalysis,
  PanelConfig,
  SamplesResponse,
} from '../types';
import { EvidenceModal } from './EvidenceModal';

interface LiveMonitorTabProps {
  panels: PanelConfig[];
  programs: CycleProgram[];
  samples: SamplesResponse | null;
  operatorId: string;
  shiftName: string;
  onRefreshSamples: () => void;
  onCycleFinished: (cycle: CycleDetail) => void;
}

function StatusDot({ verdict }: { verdict: string }) {
  const color =
    verdict === 'соответствует'
      ? 'bg-[#16A34A]'
      : verdict === 'расхождение' || verdict === 'индикатор не обнаружен'
      ? 'bg-[#DC2626]'
      : 'bg-[#D97706]';
  return <span className={`inline-block w-2 h-2 rounded-full shrink-0 ${color}`} />;
}

export function LiveMonitorTab({
  panels,
  programs,
  samples,
  operatorId,
  shiftName,
  onRefreshSamples,
  onCycleFinished,
}: LiveMonitorTabProps) {
  const [sourceType, setSourceType] = useState<'video' | 'png_sequence' | 'stream'>('video');
  const [sourceTarget, setSourceTarget] = useState<string>('data/samples/cycle_nominal_8m.mp4');
  const [customStreamUrl, setCustomStreamUrl] = useState<string>('');
  const [panelId, setPanelId] = useState<string>('pu13_default');
  const [programId, setProgramId] = useState<string>('gk_8min_nominal');
  const [startStepId, setStartStepId] = useState<number>(1);

  const [isStreaming, setIsStreaming] = useState(false);
  const [isRunningFast, setIsRunningFast] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [liveAnalysis, setLiveAnalysis] = useState<FrameAnalysis | null>(null);
  const [overlayImg, setOverlayImg] = useState<string>('');
  const [rawImg, setRawImg] = useState<string>('');
  const [liveEvents, setLiveEvents] = useState<Array<{ level: 'info' | 'ok' | 'err'; text: string }>>([]);
  const [completedCycle, setCompletedCycle] = useState<CycleDetail | null>(null);
  const [evidenceView, setEvidenceView] = useState<{
    title: string;
    subtitle?: string;
    overlayUrl: string | null;
    rawUrl: string | null;
  } | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const intentionalCloseRef = useRef<boolean>(false);
  const selectedProgram = programs.find((p) => p.id === programId);

  useEffect(() => {
    return () => {
      intentionalCloseRef.current = true;
      wsRef.current?.close();
    };
  }, []);

  const handleSourceTypeChange = (nextType: 'video' | 'png_sequence' | 'stream') => {
    setSourceType(nextType);
    if (!samples) return;
    if (nextType === 'video' && samples.videos.length > 0) {
      const preferred = samples.videos.find((v) => v.path.includes('cycle_nominal_8m')) || samples.videos[0];
      setSourceTarget(preferred.path);
    } else if (nextType === 'png_sequence' && samples.png_sequences.length > 0) {
      setSourceTarget(samples.png_sequences[0].path);
    } else if (nextType === 'stream' && samples.streams.length > 0) {
      setSourceTarget(samples.streams[0].path);
    }
  };

  const activeTarget = sourceType === 'stream' && customStreamUrl.trim() ? customStreamUrl.trim() : sourceTarget;

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0) return;
    setUploading(true);
    setErrorMsg(null);
    try {
      const res = await api.uploadSource(e.target.files);
      setSourceType(res.source_type);
      setSourceTarget(res.source_target);
      onRefreshSamples();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Ошибка загрузки файла');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const stopLive = () => {
    intentionalCloseRef.current = true;
    wsRef.current?.close();
    wsRef.current = null;
    setIsStreaming(false);
  };

  const startLive = () => {
    stopLive();
    intentionalCloseRef.current = false;
    setErrorMsg(null);
    setCompletedCycle(null);
    setLiveEvents([{ level: 'info', text: `Подключение к источнику (${sourceType})` }]);
    setIsStreaming(true);

    const ws = new WebSocket(wsLiveUrl());
    wsRef.current = ws;
    let finishedNormally = false;

    ws.onopen = () => {
      ws.send(
        JSON.stringify({
          source_type: sourceType,
          source_target: activeTarget,
          panel_config_id: panelId,
          program_id: programId,
          operator_id: operatorId,
          shift_name: shiftName,
          start_step_id: startStepId,
          frame_step: 3,
          delay_ms: 45,
          save_cycle: true,
        })
      );
    };

    ws.onmessage = (evt) => {
      const msg = JSON.parse(evt.data);
      if (msg.type === 'frame') {
        const an: FrameAnalysis = msg.analysis;
        setLiveAnalysis(an);
        setOverlayImg(msg.overlay_image || '');
        setRawImg(msg.raw_image || '');
        if (!an.detected) {
          setLiveEvents((prev) => [{ level: 'err' as const, text: `Кадр ${an.frame_idx}: ${an.detection_reason}` }, ...prev].slice(0, 40));
        } else {
          const st = an.fields.state?.value || '';
          const warn = an.fields.warning?.value || '';
          if (warn) {
            setLiveEvents((prev) =>
              [{ level: 'err' as const, text: `Кадр ${an.frame_idx}: индикатор предупреждения ${warn}` }, ...prev].slice(0, 40)
            );
          } else if (an.frame_idx % 15 === 0) {
            setLiveEvents((prev) =>
              [
                {
                  level: 'info' as const,
                  text: `Кадр ${an.frame_idx} · ${st || '—'} · Курс ${an.fields.course?.value || '—'} · ${an.timings_ms.total_ms} мс`,
                },
                ...prev,
              ].slice(0, 40)
            );
          }
        }
      } else if (msg.type === 'completed') {
        finishedNormally = true;
        const cyc: CycleDetail = msg.cycle;
        setCompletedCycle(cyc);
        setIsStreaming(false);
        setLiveEvents((prev) => [
          { level: cyc.overall_verdict === 'соответствует' ? 'ok' : 'err', text: `Цикл ${cyc.cycle_code} завершён: ${cyc.overall_verdict}` },
          ...prev,
        ]);
        onCycleFinished(cyc);
      } else if (msg.type === 'error') {
        finishedNormally = true;
        setErrorMsg(msg.message);
        setIsStreaming(false);
      }
    };

    ws.onerror = () => {
      if (intentionalCloseRef.current || finishedNormally) return;
      setErrorMsg('Не удалось установить WebSocket соединение — проверьте, что сервер запущен (./start.sh), или нажмите «Быстрый прогон»');
      setIsStreaming(false);
    };

    ws.onclose = () => {
      setIsStreaming(false);
    };
  };

  const runFastAnalysis = async (rerunStep?: number) => {
    setIsRunningFast(true);
    setErrorMsg(null);
    try {
      const detail = await api.runCycle({
        source_type: sourceType,
        source_target: activeTarget,
        program_id: programId,
        panel_config_id: panelId,
        operator_id: operatorId,
        shift_name: shiftName,
        start_step_id: startStepId,
        frame_step: 2,
        existing_cycle_code: rerunStep ? completedCycle?.cycle_code : undefined,
        rerun_step_id: rerunStep,
      });
      setCompletedCycle(detail);
      const lastWithEv = [...detail.steps].reverse().find((s) => s.evidence_overlay_path);
      if (lastWithEv?.evidence_overlay_path) setOverlayImg(lastWithEv.evidence_overlay_path);
      if (lastWithEv?.evidence_frame_path) setRawImg(lastWithEv.evidence_frame_path);
      const mappedEvents: Array<{ level: 'info' | 'ok' | 'err'; text: string }> = (detail.events || [])
        .slice(-20)
        .reverse()
        .map((ev) => ({
          level: ev.level === 'error' ? 'err' : ev.level === 'warning' ? 'err' : 'info',
          text: ev.message,
        }));
      setLiveEvents([
        {
          level: detail.overall_verdict === 'соответствует' ? 'ok' : 'err',
          text: `Цикл ${detail.cycle_code} завершён: ${detail.overall_verdict} (${detail.avg_frame_ms} мс/к)`,
        },
        ...mappedEvents,
      ]);
      onCycleFinished(detail);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Ошибка выполнения цикла');
    } finally {
      setIsRunningFast(false);
    }
  };

  const sourceList =
    sourceType === 'video'
      ? samples?.videos || []
      : sourceType === 'png_sequence'
      ? samples?.png_sequences || []
      : samples?.streams || [];

  return (
    <div className="space-y-6">
      {/* Заголовок и панель подключения источника */}
      <div className="rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)] space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-[18px] font-medium text-[#111827]">Контроль цикла испытаний ПУ-13</h1>
            <p className="text-[13px] text-[#6B7280] mt-0.5">
              Подключите видеозапись, серию PNG или камеру, затем запустите цикл
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => runFastAnalysis()}
              disabled={isStreaming || isRunningFast}
              className="h-9 inline-flex items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] disabled:opacity-50 px-4 text-[13px] font-medium text-[#111827] transition-colors"
            >
              <Zap className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
              {isRunningFast ? 'Обработка...' : 'Быстрый прогон'}
            </button>
            {!isStreaming ? (
              <button
                onClick={startLive}
                disabled={isRunningFast}
                className="h-9 inline-flex items-center gap-2 rounded-lg bg-[#0B4399] hover:bg-[#08347A] disabled:opacity-50 px-4 text-[13px] font-medium text-white transition-colors"
              >
                <Play className="w-4 h-4" strokeWidth={1.5} />
                Начать цикл
              </button>
            ) : (
              <button
                onClick={stopLive}
                className="h-9 inline-flex items-center gap-2 rounded-lg bg-[#DC2626] hover:bg-[#B91C1C] px-4 text-[13px] font-medium text-white transition-colors"
              >
                <Square className="w-4 h-4" strokeWidth={1.5} />
                Остановить
              </button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 pt-2 border-t border-[#E4E7EC]">
          {/* Тип источника */}
          <div className="lg:col-span-3">
            <label className="block text-[12px] text-[#6B7280] mb-1.5">Тип источника</label>
            <div className="grid grid-cols-3 gap-1 rounded-lg border border-[#E4E7EC] bg-[#F1F3F6] p-1">
              {[
                { id: 'video' as const, label: 'Видео', icon: Video },
                { id: 'png_sequence' as const, label: 'PNG', icon: ImageIcon },
                { id: 'stream' as const, label: 'Поток', icon: Radio },
              ].map((t) => {
                const Icon = t.icon;
                return (
                  <button
                    key={t.id}
                    onClick={() => handleSourceTypeChange(t.id)}
                    className={`h-8 flex items-center justify-center gap-1.5 rounded-md text-[12px] transition-colors ${
                      sourceType === t.id
                        ? 'bg-white text-[#111827] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                        : 'text-[#6B7280] hover:text-[#111827]'
                    }`}
                  >
                    <Icon className="w-4 h-4" strokeWidth={1.5} />
                    {t.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Выбор файла или камеры */}
          <div className="lg:col-span-4">
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-[12px] text-[#6B7280]">Источник</label>
              <label className="cursor-pointer inline-flex items-center gap-1.5 text-[12px] font-medium text-[#0B4399] hover:text-[#08347A]">
                <Upload className="w-3.5 h-3.5" strokeWidth={1.5} />
                {uploading ? 'Загрузка...' : 'Загрузить файл'}
                <input type="file" multiple accept=".mp4,.avi,.mov,.png,.jpg,.jpeg" className="hidden" onChange={handleUpload} />
              </label>
            </div>
            <select
              value={sourceTarget}
              onChange={(e) => setSourceTarget(e.target.value)}
              className="h-10 w-full rounded-lg border border-[#E4E7EC] bg-white px-3 text-[13px] text-[#111827] hover:border-[#CBD5E1]"
            >
              {sourceList.map((s) => (
                <option key={s.path} value={s.path}>
                  {s.name}
                </option>
              ))}
            </select>
            {sourceType === 'stream' && (
              <input
                type="text"
                value={customStreamUrl}
                onChange={(e) => setCustomStreamUrl(e.target.value)}
                placeholder="RTSP/HTTP адрес или номер камеры (0)"
                className="mt-2 h-9 w-full rounded-lg border border-[#E4E7EC] bg-white px-3 text-[12px] text-[#111827] placeholder-[#9CA3AF]"
              />
            )}
          </div>

          {/* Конфигурация пульта */}
          <div className="lg:col-span-2 min-w-0">
            <label className="block text-[12px] text-[#6B7280] mb-1.5 truncate">Конфигурация пульта</label>
            <select
              value={panelId}
              onChange={(e) => setPanelId(e.target.value)}
              className="h-10 w-full truncate rounded-lg border border-[#E4E7EC] bg-white px-3 text-[13px] text-[#111827]"
            >
              {panels.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>

          {/* Программа цикла */}
          <div className="lg:col-span-2">
            <label className="block text-[12px] text-[#6B7280] mb-1.5">Программа цикла</label>
            <select
              value={programId}
              onChange={(e) => {
                setProgramId(e.target.value);
                setStartStepId(1);
              }}
              className="h-10 w-full rounded-lg border border-[#E4E7EC] bg-white px-3 text-[13px] text-[#111827]"
            >
              {programs.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>

          {/* Старт с шага */}
          <div className="lg:col-span-1">
            <label className="block text-[12px] text-[#6B7280] mb-1.5">С шага</label>
            <select
              value={startStepId}
              onChange={(e) => setStartStepId(Number(e.target.value))}
              className="h-10 w-full rounded-lg border border-[#E4E7EC] bg-white px-2.5 text-[13px] font-vfd text-[#111827]"
            >
              {(selectedProgram?.steps || [{ step_id: 1 }]).map((s) => (
                <option key={s.step_id} value={s.step_id}>
                  {s.step_id}
                </option>
              ))}
            </select>
          </div>
        </div>

        {errorMsg && (
          <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-[13px] text-[#B91C1C]">
            <AlertCircle className="w-4 h-4 shrink-0" strokeWidth={1.5} />
            <span>{errorMsg}</span>
          </div>
        )}
      </div>

      {/* Главная пара: Живой приборный монитор ПУ-13 + Таблица показаний */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Левая колонка (7/12): Индикатор ПУ-13 — главный визуальный акцент экрана */}
        <div className="xl:col-span-7 space-y-4">
          <div className="rounded-xl border border-[#E4E7EC] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)] overflow-hidden">
            <div className="flex items-center justify-between gap-4 border-b border-[#E4E7EC] px-5 py-3">
              <div className="flex items-center gap-2.5">
                <span
                  className={`h-2 w-2 rounded-full ${
                    isStreaming
                      ? 'bg-[#0B4399]'
                      : liveAnalysis?.detected
                      ? 'bg-[#16A34A]'
                      : 'bg-[#D1D5DB]'
                  }`}
                />
                <span className="text-[14px] font-medium text-[#111827]">
                  Выпрямленный индикатор ПУ-13
                </span>
              </div>
              {liveAnalysis && (
                <div className="flex items-center gap-4 font-vfd text-[12px] text-[#6B7280]">
                  <span>Кадр {liveAnalysis.frame_idx}</span>
                  <span>Поворот {liveAnalysis.angle_deg > 0 ? '+' : ''}{liveAnalysis.angle_deg}°</span>
                  <span className={liveAnalysis.timings_ms.total_ms <= 300 ? 'text-[#15803D]' : 'text-[#DC2626]'}>
                    {liveAnalysis.timings_ms.total_ms} мс
                  </span>
                </div>
              )}
            </div>

            {/* Приборная оправа дисплея — единственный тёмный остров на светлом экране */}
            <div className="bg-[#0C1014] p-4 min-h-[224px] flex items-center justify-center">
              {overlayImg ? (
                <img
                  src={overlayImg}
                  alt="Индикатор ПУ-13 с зонами показания"
                  className="w-full max-h-[270px] object-contain rounded-md border border-white/10"
                />
              ) : (
                <div className="text-center py-10">
                  <p className="text-[13px] text-[#9CA3AF]">
                    Нажмите «Начать цикл» для потокового контроля или «Быстрый прогон» для ретроспективы
                  </p>
                </div>
              )}
            </div>

            {(rawImg || (liveAnalysis && Object.keys(liveAnalysis.buttons).length > 0)) && (
              <div className="grid grid-cols-1 md:grid-cols-12 gap-4 border-t border-[#E4E7EC] bg-[#FAFAFB] p-4">
                {rawImg && (
                  <div className="md:col-span-5">
                    <div className="text-[12px] text-[#6B7280] mb-1.5">Исходный кадр камеры</div>
                    <img
                      src={rawImg}
                      alt="Исходный кадр камеры"
                      className="w-full h-24 object-contain bg-[#111827] rounded-lg border border-[#E4E7EC]"
                    />
                  </div>
                )}
                <div className="md:col-span-7">
                  <div className="text-[12px] text-[#6B7280] mb-2">Состояние кнопок корпуса</div>
                  <div className="flex flex-wrap gap-2">
                    {liveAnalysis && Object.entries(liveAnalysis.buttons).length > 0 ? (
                      Object.entries(liveAnalysis.buttons).map(([bid, b]) => (
                        <span
                          key={bid}
                          className="inline-flex items-center gap-1.5 rounded-md border border-[#E4E7EC] bg-white px-2.5 py-1 text-[12px] text-[#4B5563]"
                        >
                          <span
                            className={`h-1.5 w-1.5 rounded-full ${
                              b.state === 'подсвечена'
                                ? 'bg-[#16A34A]'
                                : b.state === 'нажата'
                                ? 'bg-[#0B4399]'
                                : 'bg-[#D1D5DB]'
                            }`}
                          />
                          <span className="font-medium text-[#111827]">{b.label}</span>
                          <span className="text-[#6B7280]">{b.state}</span>
                        </span>
                      ))
                    ) : (
                      <span className="text-[12px] text-[#6B7280]">Появится во время обработки потока</span>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Лента событий */}
          <div className="rounded-xl border border-[#E4E7EC] bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.03)]">
            <div className="text-[13px] font-medium text-[#111827] mb-2">Лента событий</div>
            <div className="h-28 overflow-y-auto space-y-1 font-vfd text-[12px]">
              {liveEvents.length === 0 ? (
                <div className="text-[#6B7280]">Событий пока нет</div>
              ) : (
                liveEvents.map((ev, i) => (
                  <div
                    key={i}
                    className={`flex items-center gap-2 py-0.5 ${
                      ev.level === 'err'
                        ? 'text-[#DC2626]'
                        : ev.level === 'ok'
                        ? 'text-[#15803D]'
                        : 'text-[#4B5563]'
                    }`}
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full shrink-0 ${
                        ev.level === 'err'
                          ? 'bg-[#DC2626]'
                          : ev.level === 'ok'
                          ? 'bg-[#16A34A]'
                          : 'bg-[#9CA3AF]'
                      }`}
                    />
                    <span className="truncate">{ev.text}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Правая колонка (5/12): Выровненная таблица расшифрованных полей */}
        <div className="xl:col-span-5 rounded-xl border border-[#E4E7EC] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)] flex flex-col overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#E4E7EC] px-5 py-3">
            <h2 className="text-[14px] font-medium text-[#111827]">Расшифрованные поля</h2>
            {liveAnalysis && !liveAnalysis.detected && (
              <span className="text-[12px] font-medium text-[#DC2626]">Индикатор не обнаружен</span>
            )}
          </div>

          {liveAnalysis?.detected ? (
            <div className="divide-y divide-[#F1F3F6] flex-1">
              {Object.values(liveAnalysis.fields).map((f) => {
                const pct = Math.round(f.confidence * 100);
                return (
                  <div
                    key={f.field_id}
                    className={`px-5 py-2.5 flex items-center justify-between gap-4 ${
                      f.needs_review ? 'bg-[#FFFBEB]' : ''
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="text-[12px] text-[#6B7280] flex items-center gap-2">
                        <span className="truncate">{f.label}</span>
                        {f.needs_review && (
                          <span className="text-[11px] font-medium text-[#B45309] shrink-0">
                            Требуется проверка
                          </span>
                        )}
                        {!f.label_present && (
                          <span className="text-[11px] font-medium text-[#DC2626] shrink-0">
                            Нет подписи
                          </span>
                        )}
                      </div>
                      <div className="font-vfd text-[14px] font-medium text-[#111827] truncate mt-0.5">
                        {f.value === '' ? (
                          <span className="text-[#9CA3AF] font-sans text-[13px] font-normal">Пусто</span>
                        ) : (
                          f.value
                        )}
                      </div>
                    </div>

                    <div className="w-24 shrink-0 text-right">
                      <div
                        className={`font-vfd text-[12px] font-medium ${
                          pct >= 75 ? 'text-[#15803D]' : pct >= 55 ? 'text-[#B45309]' : 'text-[#DC2626]'
                        }`}
                      >
                        {pct}%
                      </div>
                      <div className="h-1 w-full rounded-full bg-[#ECEFF4] mt-1.5 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            pct >= 75 ? 'bg-[#0B4399]' : pct >= 55 ? 'bg-[#D97706]' : 'bg-[#DC2626]'
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="flex-1 flex items-center justify-center p-10 text-center text-[13px] text-[#6B7280]">
              {liveAnalysis ? liveAnalysis.detection_reason : 'Показания появятся после запуска цикла'}
            </div>
          )}
        </div>
      </div>

      {/* Итоговая сводка завершённого цикла */}
      {completedCycle && (
        <div className="rounded-xl border border-[#E4E7EC] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)] overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#E4E7EC] px-5 py-4">
            <div className="flex flex-wrap items-center gap-4">
              <span className="font-vfd text-[14px] font-medium text-[#111827]">{completedCycle.cycle_code}</span>
              <span className="inline-flex items-center gap-2 text-[13px] font-medium text-[#111827]">
                <StatusDot verdict={completedCycle.overall_verdict} />
                {completedCycle.overall_verdict}
              </span>
              <span className="text-[13px] text-[#6B7280]">
                ГК: <span className="text-[#111827]">{completedCycle.gyro_status}</span>
              </span>
              <span className="font-vfd text-[12px] text-[#6B7280]">{completedCycle.avg_frame_ms} мс/кадр</span>
            </div>

            <div className="flex items-center gap-2">
              <a
                href={`/api/cycles/${completedCycle.cycle_code}/csv`}
                className="h-8 inline-flex items-center gap-1.5 rounded-lg bg-[#0B4399] hover:bg-[#08347A] px-3 text-[12px] font-medium text-white transition-colors"
              >
                <Download className="w-4 h-4" strokeWidth={1.5} />
                Скачать CSV
              </a>
              <a
                href={`/api/cycles/${completedCycle.cycle_code}/archive`}
                className="h-8 inline-flex items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[12px] font-medium text-[#111827] transition-colors"
              >
                <Download className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
                Архив ZIP
              </a>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead>
                <tr className="border-b border-[#E4E7EC] bg-[#FAFAFB] text-[12px] text-[#6B7280]">
                  <th className="px-5 py-2.5 font-medium">Шаг</th>
                  <th className="px-4 py-2.5 font-medium">Интервал</th>
                  <th className="px-4 py-2.5 font-medium">Показания</th>
                  <th className="px-4 py-2.5 font-medium">Вердикт</th>
                  <th className="px-5 py-2.5 font-medium text-right">Действия</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F1F3F6]">
                {completedCycle.steps.map((st) => (
                  <tr key={st.step_id} className={st.verdict === 'расхождение' ? 'bg-[#FEF2F2]/60' : 'hover:bg-[#FAFAFB]'}>
                    <td className="px-5 py-3 font-medium text-[#111827]">
                      {st.step_id}. {st.step_name}
                    </td>
                    <td className="px-4 py-3 font-vfd text-[12px] text-[#6B7280] whitespace-nowrap">
                      {(st.started_ms / 1000).toFixed(1)}–{(st.finished_ms / 1000).toFixed(1)} с
                    </td>
                    <td className="px-4 py-3 font-vfd text-[12px] text-[#111827]">
                      <div>{st.actual.state || '—'} · {st.actual.mnsto_mode || '—'}</div>
                      {st.actual.course && (
                        <div className="text-[#6B7280] mt-0.5">
                          B {st.actual.latitude} · L {st.actual.longitude} · Курс {st.actual.course} · H {st.actual.altitude}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="inline-flex items-center gap-2 font-medium text-[#111827]">
                        <StatusDot verdict={st.verdict} />
                        {st.verdict}
                      </div>
                      <div className="text-[12px] text-[#6B7280] mt-0.5">{st.verdict_details}</div>
                    </td>
                    <td className="px-5 py-3 text-right whitespace-nowrap space-x-2">
                      {(st.evidence_overlay_path || st.evidence_frame_path) && (
                        <button
                          onClick={() =>
                            setEvidenceView({
                              title: `Кадр-доказательство · Шаг ${st.step_id} (${st.verdict})`,
                              subtitle: `${completedCycle.cycle_code} · Кадр ${st.frame_idx} · ${st.verdict_details}`,
                              overlayUrl: st.evidence_overlay_path,
                              rawUrl: st.evidence_frame_path,
                            })
                          }
                          className="h-8 inline-flex items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[12px] font-medium text-[#111827] transition-colors"
                        >
                          <Eye className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
                          Кадр
                        </button>
                      )}
                      <button
                        onClick={() => runFastAnalysis(st.step_id)}
                        disabled={isRunningFast}
                        className="h-8 inline-flex items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-2.5 text-[12px] text-[#4B5563] transition-colors"
                        title="Повторить шаг без потери накопленных данных"
                      >
                        <RotateCcw className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
                        Повтор
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {completedCycle.anomalies.length > 0 && (
            <div className="border-t border-[#E4E7EC] bg-[#FAFAFB] p-5">
              <div className="text-[13px] font-medium text-[#111827] mb-3">
                Зафиксированные аномалии ({completedCycle.anomalies.length})
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {completedCycle.anomalies.map((an, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between gap-3 rounded-lg border border-[#E4E7EC] bg-white px-4 py-3 text-[12px]"
                  >
                    <div className="min-w-0">
                      <div className="font-vfd text-[#111827] flex items-center gap-2">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            an.severity === 'critical' ? 'bg-[#DC2626]' : 'bg-[#D97706]'
                          }`}
                        />
                        {an.anomaly_type} · кадр {an.frame_idx} · {an.field_id}
                      </div>
                      <div className="text-[#4B5563] mt-1">{an.description}</div>
                    </div>
                    {an.evidence_frame_path && (
                      <button
                        onClick={() =>
                          setEvidenceView({
                            title: `Аномалия ${an.anomaly_type} (${an.field_id})`,
                            subtitle: `Кадр ${an.frame_idx} · ${an.description}`,
                            overlayUrl: an.evidence_frame_path,
                            rawUrl: null,
                          })
                        }
                        className="h-8 shrink-0 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[12px] font-medium text-[#111827]"
                      >
                        Кадр
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {evidenceView && (
        <EvidenceModal
          title={evidenceView.title}
          subtitle={evidenceView.subtitle}
          overlayUrl={evidenceView.overlayUrl}
          rawUrl={evidenceView.rawUrl}
          onClose={() => setEvidenceView(null)}
        />
      )}
    </div>
  );
}
