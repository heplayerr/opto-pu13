import { useEffect, useRef, useState } from 'react';
import { Save, Copy, Download, Upload, RefreshCw, Plus, Trash2, Check } from 'lucide-react';
import { api } from '../api';
import type { FrameAnalysis, PanelConfig, PanelFieldConfig, SamplesResponse } from '../types';

interface RoiEditorTabProps {
  panels: PanelConfig[];
  samples: SamplesResponse | null;
  onPanelsUpdated: () => void;
}

const FIELD_TYPES = [
  { id: 'state', label: 'Состояние МНСТО' },
  { id: 'time', label: 'Время (чч:мм)' },
  { id: 'dms_lat', label: 'Широта (DMS)' },
  { id: 'dms_lon', label: 'Долгота (DMS)' },
  { id: 'dms_course', label: 'Курс (DMS)' },
  { id: 'altitude', label: 'Высота (float)' },
  { id: 'flag', label: 'Флаг (БВК)' },
  { id: 'warning', label: 'Предупреждение' },
  { id: 'mnsto_mode', label: 'Режим МНСТО' },
  { id: 'text_dict', label: 'Текст по словарю' },
  { id: 'number', label: 'Произвольное число' },
];

export function RoiEditorTab({ panels, samples, onPanelsUpdated }: RoiEditorTabProps) {
  const [selectedPanelId, setSelectedPanelId] = useState<string>(panels[0]?.id || 'pu13_default');
  const [draft, setDraft] = useState<PanelConfig | null>(null);
  const [selectedFieldId, setSelectedFieldId] = useState<string>('latitude');
  const [previewImg, setPreviewImg] = useState<string>('');
  const [previewAnalysis, setPreviewAnalysis] = useState<FrameAnalysis | null>(null);
  const [frameIndex, setFrameIndex] = useState<number>(130);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const canvasRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    fieldId: string;
    mode: 'move' | 'resize';
    startX: number;
    startY: number;
    origQuad: number[][];
  } | null>(null);

  useEffect(() => {
    const found = panels.find((p) => p.id === selectedPanelId) || panels[0];
    if (found) {
      setDraft(structuredClone(found));
      if (!found.fields.some((f) => f.id === selectedFieldId) && found.fields.length > 0) {
        setSelectedFieldId(found.fields[0].id);
      }
    }
  }, [panels, selectedPanelId]);

  const runPreview = async (cfgToUse?: PanelConfig) => {
    const cfg = cfgToUse || draft;
    if (!cfg) return;
    setBusy(true);
    try {
      const preferredVideo =
        samples?.videos.find((v) => v.path.includes('cycle_nominal_8m'))?.path ||
        samples?.videos[0]?.path ||
        'data/samples/cycle_nominal_8m.mp4';
      const res = await api.preview({
        source_type: 'video',
        source_target: preferredVideo,
        panel_config_id: cfg.id,
        panel_config_override: cfg,
        frame_index: frameIndex,
      });
      setPreviewImg(res.warped_image);
      setPreviewAnalysis(res.analysis);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Ошибка предпросмотра');
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    const found = panels.find((p) => p.id === selectedPanelId) || panels[0];
    if (found) {
      runPreview(found);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedPanelId, frameIndex, panels]);

  const getBounds = (quad: number[][]) => {
    const xs = quad.map((p) => p[0]);
    const ys = quad.map((p) => p[1]);
    return {
      x1: Math.min(...xs),
      y1: Math.min(...ys),
      x2: Math.max(...xs),
      y2: Math.max(...ys),
    };
  };

  const makeRectQuad = (x1: number, y1: number, x2: number, y2: number) => [
    [Number(x1.toFixed(4)), Number(y1.toFixed(4))],
    [Number(x2.toFixed(4)), Number(y1.toFixed(4))],
    [Number(x2.toFixed(4)), Number(y2.toFixed(4))],
    [Number(x1.toFixed(4)), Number(y2.toFixed(4))],
  ];

  const handlePointerDown = (e: React.MouseEvent, fieldId: string, mode: 'move' | 'resize') => {
    e.stopPropagation();
    if (!draft) return;
    const f = draft.fields.find((x) => x.id === fieldId);
    if (!f) return;
    setSelectedFieldId(fieldId);
    dragRef.current = {
      fieldId,
      mode,
      startX: e.clientX,
      startY: e.clientY,
      origQuad: structuredClone(f.quad),
    };
  };

  const handlePointerMove = (e: React.MouseEvent) => {
    const dr = dragRef.current;
    if (!dr || !canvasRef.current || !draft) return;
    const rect = canvasRef.current.getBoundingClientRect();
    const dx = (e.clientX - dr.startX) / rect.width;
    const dy = (e.clientY - dr.startY) / rect.height;
    const b = getBounds(dr.origQuad);

    let nx1 = b.x1;
    let ny1 = b.y1;
    let nx2 = b.x2;
    let ny2 = b.y2;

    if (dr.mode === 'move') {
      const w = b.x2 - b.x1;
      const h = b.y2 - b.y1;
      nx1 = Math.max(0, Math.min(1 - w, b.x1 + dx));
      ny1 = Math.max(0, Math.min(1 - h, b.y1 + dy));
      nx2 = nx1 + w;
      ny2 = ny1 + h;
    } else {
      nx2 = Math.max(b.x1 + 0.03, Math.min(1, b.x2 + dx));
      ny2 = Math.max(b.y1 + 0.05, Math.min(1, b.y2 + dy));
    }

    setDraft({
      ...draft,
      fields: draft.fields.map((f) =>
        f.id === dr.fieldId ? { ...f, quad: makeRectQuad(nx1, ny1, nx2, ny2) } : f
      ),
    });
  };

  const handlePointerUp = () => {
    if (dragRef.current && draft) {
      dragRef.current = null;
      runPreview(draft);
    }
  };

  const updateSelectedField = (patch: Partial<PanelFieldConfig>) => {
    if (!draft) return;
    setDraft({
      ...draft,
      fields: draft.fields.map((f) => (f.id === selectedFieldId ? { ...f, ...patch } : f)),
    });
  };

  const handleSave = async () => {
    if (!draft) return;
    setBusy(true);
    try {
      await api.savePanel(draft);
      onPanelsUpdated();
      setStatusMsg(`Конфигурация «${draft.id}» сохранена в JSON — распознавание обновлено без правки кода`);
      await runPreview(draft);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Ошибка сохранения');
    } finally {
      setBusy(false);
    }
  };

  const handleDuplicate = async () => {
    if (!draft) return;
    const newId = `${draft.id}_copy_${Math.floor(Math.random() * 900 + 100)}`;
    const created = await api.duplicatePanel(draft.id, newId, `${draft.name} (копия)`);
    onPanelsUpdated();
    setSelectedPanelId(created.id);
    setStatusMsg(`Создана копия конфигурации «${created.id}»`);
  };

  const handleExportJson = () => {
    if (!draft) return;
    const blob = new Blob([JSON.stringify(draft, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${draft.id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImportJson = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text()) as PanelConfig;
      const saved = await api.createPanel(parsed);
      onPanelsUpdated();
      setSelectedPanelId(saved.id);
      setStatusMsg(`Импортирована конфигурация «${saved.id}»`);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Некорректный JSON конфигурации');
    } finally {
      e.target.value = '';
    }
  };

  const handleAddField = () => {
    if (!draft) return;
    const newId = `field_${draft.fields.length + 1}`;
    const newField: PanelFieldConfig = {
      id: newId,
      label: `Новое поле ${draft.fields.length + 1}`,
      field_type: 'number',
      font_scale: 'large',
      format_regex: '^.*$',
      required: false,
      tolerance: 1.0,
      quad: makeRectQuad(0.35, 0.35, 0.55, 0.55),
    };
    setDraft({ ...draft, fields: [...draft.fields, newField] });
    setSelectedFieldId(newId);
  };

  const handleDeleteField = (fid: string) => {
    if (!draft) return;
    const rest = draft.fields.filter((f) => f.id !== fid);
    setDraft({ ...draft, fields: rest });
    if (rest.length > 0) setSelectedFieldId(rest[0].id);
  };

  const selectedField = draft?.fields.find((f) => f.id === selectedFieldId) || null;

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)] flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <label className="block text-[12px] text-[#6B7280] mb-1.5">Конфигурация пульта</label>
            <select
              value={selectedPanelId}
              onChange={(e) => setSelectedPanelId(e.target.value)}
              className="h-9 rounded-lg border border-[#E4E7EC] bg-white px-3 text-[13px] text-[#111827]"
            >
              {panels.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.id})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[12px] text-[#6B7280] mb-1.5">Контрольный кадр</label>
            <select
              value={frameIndex}
              onChange={(e) => setFrameIndex(Number(e.target.value))}
              className="h-9 rounded-lg border border-[#E4E7EC] bg-white px-3 text-[13px] text-[#111827]"
            >
              <option value={10}>ОЖИДАНИЕ (кадр 10)</option>
              <option value={40}>ВЫСТАВКА 08м (кадр 40)</option>
              <option value={75}>ВЫСТАВКА 05м (кадр 75)</option>
              <option value={130}>НАВИГАЦИЯ (кадр 130)</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => runPreview()}
            disabled={busy}
            className="h-9 inline-flex items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[13px] text-[#111827] transition-colors"
          >
            <RefreshCw className={`w-4 h-4 text-[#6B7280] ${busy ? 'animate-spin' : ''}`} strokeWidth={1.5} />
            Проверить
          </button>
          <button
            onClick={handleDuplicate}
            className="h-9 inline-flex items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[13px] text-[#111827] transition-colors"
          >
            <Copy className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
            Копия
          </button>
          <button
            onClick={handleExportJson}
            className="h-9 inline-flex items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[13px] text-[#111827] transition-colors"
          >
            <Download className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
            Экспорт JSON
          </button>
          <label className="cursor-pointer h-9 inline-flex items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[13px] text-[#111827] transition-colors">
            <Upload className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
            Импорт JSON
            <input type="file" accept=".json" className="hidden" onChange={handleImportJson} />
          </label>
          <button
            onClick={handleSave}
            disabled={busy}
            className="h-9 inline-flex items-center gap-2 rounded-lg bg-[#0B4399] hover:bg-[#08347A] px-4 text-[13px] font-medium text-white transition-colors"
          >
            <Save className="w-4 h-4" strokeWidth={1.5} />
            Сохранить
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-[#BBF7D0] bg-[#F0FDF4] px-4 py-2.5 text-[13px] text-[#15803D]">
          <Check className="w-4 h-4 shrink-0" strokeWidth={1.5} />
          <span>{statusMsg}</span>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div className="xl:col-span-8 rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)] space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-[14px] font-medium text-[#111827]">Разметка зон показания на растре</h2>
              <p className="text-[12px] text-[#6B7280] mt-0.5">
                Перетаскивайте рамку для смещения и правый нижний маркер для изменения размера
              </p>
            </div>
            <button
              onClick={handleAddField}
              className="h-8 inline-flex items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[12px] font-medium text-[#111827] transition-colors"
            >
              <Plus className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
              Добавить зону
            </button>
          </div>

          <div
            ref={canvasRef}
            onMouseMove={handlePointerMove}
            onMouseUp={handlePointerUp}
            onMouseLeave={handlePointerUp}
            className="relative w-full aspect-[880/228] bg-[#0C1014] rounded-lg border border-[#E4E7EC] overflow-hidden select-none"
          >
            {previewImg && (
              <img
                src={previewImg}
                alt="Выпрямленный растр ПУ-13"
                draggable={false}
                className="w-full h-full object-fill pointer-events-none"
              />
            )}

            {draft?.fields.map((f) => {
              const b = getBounds(f.quad);
              const isSelected = f.id === selectedFieldId;
              const reading = previewAnalysis?.fields[f.id];
              return (
                <div
                  key={f.id}
                  onMouseDown={(e) => handlePointerDown(e, f.id, 'move')}
                  style={{
                    left: `${b.x1 * 100}%`,
                    top: `${b.y1 * 100}%`,
                    width: `${(b.x2 - b.x1) * 100}%`,
                    height: `${(b.y2 - b.y1) * 100}%`,
                  }}
                  className={`absolute cursor-move border transition-colors ${
                    isSelected
                      ? 'border-2 border-[#3B82F6] bg-[#3B82F6]/20 z-20'
                      : 'border-white/55 bg-white/5 hover:bg-white/15 z-10'
                  }`}
                >
                  <div className="absolute -top-4 left-0 bg-[#111827]/90 px-1.5 py-0.5 text-[10px] font-vfd text-white whitespace-nowrap rounded-sm">
                    {f.id} {reading ? `· ${reading.value || '—'} (${Math.round(reading.confidence * 100)}%)` : ''}
                  </div>
                  <div
                    onMouseDown={(e) => handlePointerDown(e, f.id, 'resize')}
                    className="absolute -bottom-1.5 -right-1.5 w-3 h-3 bg-white border-2 border-[#0B4399] rounded-sm cursor-nwse-resize"
                  />
                </div>
              );
            })}
          </div>

          {previewAnalysis && (
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
              {Object.values(previewAnalysis.fields).map((r) => {
                const active = r.field_id === selectedFieldId;
                return (
                  <button
                    key={r.field_id}
                    onClick={() => setSelectedFieldId(r.field_id)}
                    className={`text-left rounded-lg border p-2.5 transition-colors ${
                      active
                        ? 'border-[#0B4399] bg-[#EEF4FF]'
                        : 'border-[#E4E7EC] bg-[#FAFAFB] hover:bg-[#F1F3F6]'
                    }`}
                  >
                    <div className="text-[11px] text-[#6B7280] truncate">{r.field_id}</div>
                    <div className="font-vfd text-[12px] font-medium text-[#111827] truncate mt-0.5">
                      {r.value || '—'}
                    </div>
                    <div className="font-vfd text-[11px] text-[#6B7280] mt-0.5">
                      {Math.round(r.confidence * 100)}%
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Параметры выбранной зоны */}
        <div className="xl:col-span-4 rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)] space-y-4">
          <div className="flex items-center justify-between border-b border-[#E4E7EC] pb-3">
            <h2 className="text-[14px] font-medium text-[#111827]">Свойства выбранной зоны</h2>
            {selectedField && (
              <button
                onClick={() => handleDeleteField(selectedField.id)}
                aria-label="Удалить зону"
                className="rounded-lg p-1.5 text-[#6B7280] hover:bg-[#FEF2F2] hover:text-[#DC2626] transition-colors"
              >
                <Trash2 className="w-4 h-4" strokeWidth={1.5} />
              </button>
            )}
          </div>

          {selectedField && draft ? (
            <div className="space-y-4 text-[13px]">
              <div>
                <label className="block text-[12px] text-[#6B7280] mb-1.5">Идентификатор поля</label>
                <input
                  value={selectedField.id}
                  disabled
                  className="h-9 w-full rounded-lg border border-[#E4E7EC] bg-[#F6F7F9] px-3 font-vfd text-[#6B7280]"
                />
              </div>
              <div>
                <label className="block text-[12px] text-[#6B7280] mb-1.5">Наименование</label>
                <input
                  value={selectedField.label}
                  onChange={(e) => updateSelectedField({ label: e.target.value })}
                  className="h-9 w-full rounded-lg border border-[#E4E7EC] bg-white px-3 text-[#111827]"
                />
              </div>
              <div>
                <label className="block text-[12px] text-[#6B7280] mb-1.5">Тип поля</label>
                <select
                  value={selectedField.field_type}
                  onChange={(e) => updateSelectedField({ field_type: e.target.value })}
                  className="h-9 w-full rounded-lg border border-[#E4E7EC] bg-white px-3 text-[#111827]"
                >
                  {FIELD_TYPES.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[12px] text-[#6B7280] mb-1.5">Формат значения (регулярное выражение)</label>
                <input
                  value={selectedField.format_regex || ''}
                  onChange={(e) => updateSelectedField({ format_regex: e.target.value })}
                  className="h-9 w-full rounded-lg border border-[#E4E7EC] bg-white px-3 font-vfd text-[12px] text-[#111827]"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[12px] text-[#6B7280] mb-1.5">Допуск</label>
                  <input
                    type="number"
                    step="0.01"
                    value={selectedField.tolerance ?? ''}
                    onChange={(e) =>
                      updateSelectedField({ tolerance: e.target.value === '' ? null : Number(e.target.value) })
                    }
                    className="h-9 w-full rounded-lg border border-[#E4E7EC] bg-white px-3 font-vfd text-[#111827]"
                  />
                </div>
                <div>
                  <label className="block text-[12px] text-[#6B7280] mb-1.5">Порог уверенности</label>
                  <input
                    type="number"
                    step="0.05"
                    min="0.1"
                    max="0.99"
                    value={draft.min_confidence}
                    onChange={(e) => setDraft({ ...draft, min_confidence: Number(e.target.value) })}
                    className="h-9 w-full rounded-lg border border-[#E4E7EC] bg-white px-3 font-vfd text-[#111827]"
                  />
                </div>
              </div>
              <div className="rounded-lg border border-[#E4E7EC] bg-[#FAFAFB] p-3 font-vfd text-[11px] text-[#6B7280]">
                <div>Координаты четырёхугольника (0..1)</div>
                <div className="text-[#111827] mt-1 break-all">{JSON.stringify(selectedField.quad)}</div>
              </div>
            </div>
          ) : (
            <div className="text-[13px] text-[#6B7280]">Выберите зону показания на растре</div>
          )}
        </div>
      </div>
    </div>
  );
}
