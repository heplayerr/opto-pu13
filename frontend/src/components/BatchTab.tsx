import { useEffect, useState } from 'react';
import { FolderUp, Play, FileSpreadsheet, ExternalLink, AlertCircle } from 'lucide-react';
import { api } from '../api';
import type { BatchJob, CycleProgram, PanelConfig, SamplesResponse } from '../types';

interface BatchTabProps {
  panels: PanelConfig[];
  programs: CycleProgram[];
  samples: SamplesResponse | null;
  operatorId: string;
  shiftName: string;
  onOpenCycle: (cycleCode: string) => void;
  onBatchesChanged: () => void;
}

export function BatchTab({
  panels,
  programs,
  samples,
  operatorId,
  shiftName,
  onOpenCycle,
  onBatchesChanged,
}: BatchTabProps) {
  const [batches, setBatches] = useState<BatchJob[]>([]);
  const [programId, setProgramId] = useState<string>('gk_8min_nominal');
  const [panelId, setPanelId] = useState<string>('pu13_default');
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadBatches = async () => {
    try {
      setBatches(await api.batches());
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadBatches();
  }, []);

  const handleRunSamples = async () => {
    setRunning(true);
    setError(null);
    try {
      await api.runBatchSamples({
        program_id: programId,
        panel_config_id: panelId,
        operator_id: operatorId,
        shift_name: shiftName,
      });
      await loadBatches();
      onBatchesChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка пакетной обработки');
    } finally {
      setRunning(false);
    }
  };

  const handleUploadBatch = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0) return;
    if (e.target.files.length > 20) {
      setError('Допускается не более 20 видеозаписей за одну загрузку');
      return;
    }
    setRunning(true);
    setError(null);
    try {
      await api.uploadBatch(e.target.files, programId, panelId, operatorId, shiftName);
      await loadBatches();
      onBatchesChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка пакетной загрузки');
    } finally {
      setRunning(false);
      e.target.value = '';
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)] space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-[18px] font-medium text-[#111827]">Пакетная обработка видеозаписей</h1>
            <p className="text-[13px] text-[#6B7280] mt-0.5">
              До 20 циклов за одну загрузку; сбой отдельного файла изолируется и не останавливает очередь
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="cursor-pointer h-9 inline-flex items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-4 text-[13px] font-medium text-[#111827] transition-colors">
              <FolderUp className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
              Загрузить видео
              <input
                type="file"
                multiple
                accept=".mp4,.avi,.mov"
                disabled={running}
                className="hidden"
                onChange={handleUploadBatch}
              />
            </label>

            <button
              onClick={handleRunSamples}
              disabled={running}
              className="h-9 inline-flex items-center gap-2 rounded-lg bg-[#0B4399] hover:bg-[#08347A] disabled:opacity-50 px-4 text-[13px] font-medium text-white transition-colors"
            >
              <Play className="w-4 h-4" strokeWidth={1.5} />
              {running
                ? 'Обработка пакета...'
                : `Запустить тестовый пакет (${samples?.batch_sample_files.length || 6} файлов)`}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-end gap-4 pt-3 border-t border-[#E4E7EC]">
          <div>
            <label className="block text-[12px] text-[#6B7280] mb-1.5">Конфигурация пульта</label>
            <select
              value={panelId}
              onChange={(e) => setPanelId(e.target.value)}
              className="h-9 rounded-lg border border-[#E4E7EC] bg-white px-3 text-[13px] text-[#111827]"
            >
              {panels.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[12px] text-[#6B7280] mb-1.5">Программа цикла</label>
            <select
              value={programId}
              onChange={(e) => setProgramId(e.target.value)}
              className="h-9 rounded-lg border border-[#E4E7EC] bg-white px-3 text-[13px] text-[#111827]"
            >
              {programs.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-[13px] text-[#B91C1C]">
            <AlertCircle className="w-4 h-4 shrink-0" strokeWidth={1.5} />
            <span>{error}</span>
          </div>
        )}
      </div>

      <div className="space-y-4">
        {batches.length === 0 ? (
          <div className="rounded-xl border border-[#E4E7EC] bg-white p-12 text-center text-[13px] text-[#6B7280]">
            Загрузите видеозаписи или запустите тестовый пакет для формирования серии протоколов
          </div>
        ) : (
          batches.map((b) => (
            <div
              key={b.batch_id}
              className="rounded-xl border border-[#E4E7EC] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)] overflow-hidden"
            >
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#E4E7EC] bg-[#FAFAFB] px-5 py-3">
                <div className="flex flex-wrap items-center gap-4 text-[13px]">
                  <span className="font-vfd font-medium text-[#111827]">{b.batch_id}</span>
                  <span className="text-[#4B5563]">
                    Обработано: <span className="font-vfd font-medium text-[#111827]">{b.completed_files} / {b.total_files}</span>
                  </span>
                  {b.failed_files > 0 && (
                    <span className="text-[12px] font-medium text-[#B45309]">
                      Изолировано сбоев: {b.failed_files}
                    </span>
                  )}
                </div>
                <span className="font-vfd text-[12px] text-[#6B7280]">{new Date(b.created_at).toLocaleString()}</span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-[#E4E7EC] text-[12px] text-[#6B7280]">
                      <th className="px-5 py-2.5 font-medium">Файл</th>
                      <th className="px-4 py-2.5 font-medium">Статус</th>
                      <th className="px-4 py-2.5 font-medium">Вердикт цикла</th>
                      <th className="px-5 py-2.5 font-medium text-right">Протокол</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#F1F3F6]">
                    {b.items.map((it, idx) => (
                      <tr key={idx} className={it.status === 'failed' ? 'bg-[#FEF2F2]/60' : 'hover:bg-[#FAFAFB]'}>
                        <td className="px-5 py-3 font-vfd text-[12px] text-[#111827]">{it.filename}</td>
                        <td className="px-4 py-3">
                          <span className="inline-flex items-center gap-2 text-[#4B5563]">
                            <span
                              className={`h-2 w-2 rounded-full ${
                                it.status === 'completed' ? 'bg-[#16A34A]' : 'bg-[#DC2626]'
                              }`}
                            />
                            {it.status === 'completed' ? 'Обработан' : 'Сбой чтения'}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          {it.error_message ? (
                            <span className="text-[12px] text-[#DC2626]">{it.error_message}</span>
                          ) : (
                            <span
                              className={`text-[13px] font-medium ${
                                it.overall_verdict === 'соответствует' ? 'text-[#15803D]' : 'text-[#DC2626]'
                              }`}
                            >
                              {it.overall_verdict}
                            </span>
                          )}
                        </td>
                        <td className="px-5 py-3 text-right whitespace-nowrap space-x-2">
                          {it.cycle_code && (
                            <>
                              <button
                                onClick={() => onOpenCycle(it.cycle_code!)}
                                className="h-8 inline-flex items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[12px] font-medium text-[#111827]"
                              >
                                <ExternalLink className="w-3.5 h-3.5 text-[#6B7280]" strokeWidth={1.5} />
                                Открыть
                              </button>
                              <a
                                href={`/api/cycles/${it.cycle_code}/csv`}
                                className="h-8 inline-flex items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3 text-[12px] font-medium text-[#0B4399]"
                              >
                                <FileSpreadsheet className="w-3.5 h-3.5" strokeWidth={1.5} />
                                CSV
                              </a>
                            </>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
