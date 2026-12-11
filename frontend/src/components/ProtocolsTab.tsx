import { useEffect, useState } from 'react';
import { Download, Eye, Archive } from 'lucide-react';
import { api } from '../api';
import type { CycleDetail, CycleSummary } from '../types';
import { EvidenceModal } from './EvidenceModal';

interface ProtocolsTabProps {
  cycles: CycleSummary[];
  initialCycleCode: string | null;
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

export function ProtocolsTab({ cycles, initialCycleCode }: ProtocolsTabProps) {
  const [selectedCode, setSelectedCode] = useState<string | null>(initialCycleCode || cycles[0]?.cycle_code || null);
  const [detail, setDetail] = useState<CycleDetail | null>(null);
  const [subTab, setSubTab] = useState<'protocol' | 'anomalies' | 'events'>('protocol');
  const [filter, setFilter] = useState<'all' | 'issues' | 'passed'>('all');
  const [evidence, setEvidence] = useState<{
    title: string;
    subtitle?: string;
    overlayUrl: string | null;
    rawUrl: string | null;
  } | null>(null);

  useEffect(() => {
    if (initialCycleCode) {
      setSelectedCode(initialCycleCode);
    } else if (!selectedCode && cycles.length > 0) {
      setSelectedCode(cycles[0].cycle_code);
    }
  }, [initialCycleCode, cycles, selectedCode]);

  useEffect(() => {
    if (!selectedCode) {
      setDetail(null);
      return;
    }
    api.cycleDetail(selectedCode).then(setDetail).catch(() => setDetail(null));
  }, [selectedCode]);

  const filteredCycles = cycles.filter((c) => {
    if (filter === 'issues') return c.overall_verdict !== 'соответствует';
    if (filter === 'passed') return c.overall_verdict === 'соответствует';
    return true;
  });

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
      {/* Левая колонка: Журнал циклов */}
      <div className="xl:col-span-4 rounded-xl border border-[#E4E7EC] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)] flex flex-col max-h-[80vh] overflow-hidden">
        <div className="border-b border-[#E4E7EC] px-4 py-3 flex items-center justify-between gap-2">
          <h2 className="text-[14px] font-medium text-[#111827]">
            Циклы <span className="font-vfd text-[12px] text-[#6B7280] ml-1">{filteredCycles.length}</span>
          </h2>
          <div className="flex rounded-lg border border-[#E4E7EC] bg-[#F1F3F6] p-0.5 text-[12px]">
            {[
              { id: 'all' as const, label: 'Все' },
              { id: 'issues' as const, label: 'Расхождения' },
              { id: 'passed' as const, label: 'Норма' },
            ].map((f) => (
              <button
                key={f.id}
                onClick={() => setFilter(f.id)}
                className={`rounded-md px-2 py-0.5 transition-colors ${
                  filter === f.id
                    ? 'bg-white text-[#111827] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.05)]'
                    : 'text-[#6B7280] hover:text-[#111827]'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-y-auto divide-y divide-[#F1F3F6] flex-1">
          {filteredCycles.length === 0 ? (
            <div className="p-8 text-center text-[13px] text-[#6B7280]">Нет циклов по выбранному фильтру</div>
          ) : (
            filteredCycles.map((c) => {
              const active = c.cycle_code === selectedCode;
              return (
                <button
                  key={c.cycle_code}
                  onClick={() => setSelectedCode(c.cycle_code)}
                  className={`w-full text-left px-4 py-3 transition-colors border-l-2 ${
                    active
                      ? 'bg-[#EEF4FF]/70 border-l-[#0B4399]'
                      : 'border-l-transparent hover:bg-[#FAFAFB]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-vfd text-[12px] font-medium text-[#111827] truncate">{c.cycle_code}</span>
                    <span className="inline-flex items-center gap-1.5 text-[12px] text-[#4B5563] shrink-0">
                      <StatusDot verdict={c.overall_verdict} />
                      {c.overall_verdict}
                    </span>
                  </div>
                  <div className="text-[12px] text-[#4B5563] truncate mt-1">{c.program_name}</div>
                  <div className="flex items-center justify-between text-[11px] text-[#6B7280] mt-1.5">
                    <span>{c.shift_name} · {c.operator_id}</span>
                    <span className="font-vfd">{c.avg_frame_ms} мс/к</span>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* Правая колонка: Протокол шагов и кадр-доказательство в 2 клика */}
      <div className="xl:col-span-8 rounded-xl border border-[#E4E7EC] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)] overflow-hidden">
        {!detail ? (
          <div className="py-16 text-center text-[13px] text-[#6B7280]">Выберите цикл из списка слева</div>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#E4E7EC] p-5">
              <div>
                <div className="flex flex-wrap items-center gap-3">
                  <h1 className="font-vfd text-[16px] font-medium text-[#111827]">{detail.cycle_code}</h1>
                  <span className="inline-flex items-center gap-2 text-[13px] font-medium text-[#111827]">
                    <StatusDot verdict={detail.overall_verdict} />
                    {detail.overall_verdict}
                  </span>
                </div>
                <div className="text-[13px] text-[#4B5563] mt-1">
                  {detail.program_name} · ГК: <span className="text-[#111827] font-medium">{detail.gyro_status}</span>
                </div>
                <div className="text-[12px] text-[#6B7280] mt-1 font-vfd">
                  {detail.shift_name} · {detail.operator_id} · {detail.algorithm_version} · {detail.source_type}
                </div>
              </div>

              <div className="flex items-center gap-2">
                <a
                  href={`/api/cycles/${detail.cycle_code}/csv`}
                  className="h-9 inline-flex items-center gap-2 rounded-lg bg-[#0B4399] hover:bg-[#08347A] px-3.5 text-[13px] font-medium text-white transition-colors"
                >
                  <Download className="w-4 h-4" strokeWidth={1.5} />
                  Скачать CSV
                </a>
                <a
                  href={`/api/cycles/${detail.cycle_code}/archive`}
                  className="h-9 inline-flex items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3.5 text-[13px] font-medium text-[#111827] transition-colors"
                >
                  <Archive className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
                  Архив ZIP
                </a>
              </div>
            </div>

            <div className="flex items-center gap-1 border-b border-[#E4E7EC] px-5 bg-[#FAFAFB]">
              {[
                { id: 'protocol' as const, label: `Протокол шагов`, count: detail.steps.length },
                { id: 'anomalies' as const, label: `Аномалии`, count: detail.anomalies.length },
                { id: 'events' as const, label: `Журнал событий`, count: detail.events.length },
              ].map((t) => (
                <button
                  key={t.id}
                  onClick={() => setSubTab(t.id)}
                  className={`py-3 px-3 text-[13px] border-b-2 transition-colors ${
                    subTab === t.id
                      ? 'border-[#0B4399] text-[#0B4399] font-medium'
                      : 'border-transparent text-[#6B7280] hover:text-[#111827]'
                  }`}
                >
                  {t.label}{' '}
                  <span className="font-vfd text-[12px] text-[#6B7280] ml-1">{t.count}</span>
                </button>
              ))}
            </div>

            <div className="p-5">
              {subTab === 'protocol' && (
                <div className="space-y-4">
                  {detail.steps.map((st) => {
                    const fieldsList = Array.from(new Set([...Object.keys(st.expected || {}), ...Object.keys(st.actual || {})]));
                    const isMismatch = st.verdict === 'расхождение';
                    return (
                      <div
                        key={st.step_id}
                        className={`rounded-lg border overflow-hidden ${
                          isMismatch ? 'border-[#FECACA]' : 'border-[#E4E7EC]'
                        }`}
                      >
                        <div
                          className={`flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b ${
                            isMismatch
                              ? 'bg-[#FEF2F2]/70 border-[#FECACA]'
                              : 'bg-[#FAFAFB] border-[#E4E7EC]'
                          }`}
                        >
                          <div>
                            <div className="text-[13px] font-medium text-[#111827]">
                              Шаг {st.step_id}. {st.step_name}
                            </div>
                            <div className="text-[12px] text-[#6B7280] mt-0.5">
                              <span className="font-vfd">
                                {(st.started_ms / 1000).toFixed(2)}–{(st.finished_ms / 1000).toFixed(2)} с · кадр {st.frame_idx}
                              </span>
                              {' · '}
                              {st.verdict_details}
                            </div>
                          </div>

                          <div className="flex items-center gap-3">
                            <span className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[#111827]">
                              <StatusDot verdict={st.verdict} />
                              {st.verdict}
                            </span>
                            {(st.evidence_overlay_path || st.evidence_frame_path) && (
                              <button
                                onClick={() =>
                                  setEvidence({
                                    title: `Кадр-доказательство · Шаг ${st.step_id} (${st.verdict})`,
                                    subtitle: `${detail.cycle_code} · Кадр ${st.frame_idx} · ${st.verdict_details}`,
                                    overlayUrl: st.evidence_overlay_path,
                                    rawUrl: st.evidence_frame_path,
                                  })
                                }
                                className="h-8 inline-flex items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white hover:border-[#0B4399] hover:text-[#0B4399] px-3 text-[12px] font-medium text-[#111827] transition-colors"
                              >
                                <Eye className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
                                Кадр-доказательство
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="overflow-x-auto bg-white">
                          <table className="w-full text-left text-[12px]">
                            <thead>
                              <tr className="border-b border-[#F1F3F6] text-[#6B7280]">
                                <th className="px-4 py-2 font-medium">Поле</th>
                                <th className="px-3 py-2 font-medium">Задано</th>
                                <th className="px-3 py-2 font-medium">Факт</th>
                                <th className="px-3 py-2 font-medium">Отклонение и допуск</th>
                                <th className="px-4 py-2 font-medium text-right">Уверенность</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[#F1F3F6] font-vfd">
                              {fieldsList.map((fid) => {
                                const exp = st.expected?.[fid];
                                const dev = st.deviations?.[fid];
                                const isBad =
                                  dev &&
                                  (dev.deviation === 'несовпадение' ||
                                    (typeof dev.deviation === 'number' &&
                                      typeof dev.tolerance === 'number' &&
                                      dev.deviation > dev.tolerance));
                                return (
                                  <tr key={fid} className={isBad ? 'bg-[#FEF2F2] text-[#B91C1C]' : 'text-[#111827]'}>
                                    <td className="px-4 py-2 text-[#6B7280]">{fid}</td>
                                    <td className="px-3 py-2">{exp ? String(exp.expected ?? '') : '—'}</td>
                                    <td className="px-3 py-2 font-medium">{st.actual?.[fid] ?? '—'}</td>
                                    <td className="px-3 py-2">
                                      {dev
                                        ? `${dev.deviation}${dev.unit || ''} (допуск ±${dev.tolerance}${dev.unit || ''})`
                                        : '—'}
                                    </td>
                                    <td className="px-4 py-2 text-right">
                                      {st.confidences?.[fid] !== undefined
                                        ? `${Math.round(st.confidences[fid] * 100)}%`
                                        : '—'}
                                    </td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {subTab === 'anomalies' && (
                <div className="space-y-2">
                  {detail.anomalies.length === 0 ? (
                    <div className="py-10 text-center text-[13px] text-[#6B7280]">
                      Аномалий вне программы цикла не зафиксировано
                    </div>
                  ) : (
                    detail.anomalies.map((an, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between gap-4 rounded-lg border border-[#E4E7EC] bg-[#FAFAFB] px-4 py-3 text-[13px]"
                      >
                        <div className="min-w-0">
                          <div className="font-vfd text-[12px] text-[#111827] flex items-center gap-2">
                            <span
                              className={`h-2 w-2 rounded-full ${
                                an.severity === 'critical' ? 'bg-[#DC2626]' : 'bg-[#D97706]'
                              }`}
                            />
                            {an.anomaly_type} · {an.field_id} · кадр {an.frame_idx} ({(an.timestamp_ms / 1000).toFixed(2)} с)
                          </div>
                          <div className="text-[#4B5563] mt-1">{an.description}</div>
                        </div>
                        {an.evidence_frame_path && (
                          <button
                            onClick={() =>
                              setEvidence({
                                title: `Кадр аномалии · ${an.anomaly_type}`,
                                subtitle: `Поле ${an.field_id} · Кадр ${an.frame_idx} · ${an.description}`,
                                overlayUrl: an.evidence_frame_path,
                                rawUrl: null,
                              })
                            }
                            className="h-8 shrink-0 inline-flex items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white hover:border-[#0B4399] px-3 text-[12px] font-medium text-[#111827]"
                          >
                            <Eye className="w-4 h-4 text-[#6B7280]" strokeWidth={1.5} />
                            Кадр
                          </button>
                        )}
                      </div>
                    ))
                  )}
                </div>
              )}

              {subTab === 'events' && (
                <div className="max-h-96 overflow-y-auto divide-y divide-[#F1F3F6] font-vfd text-[12px]">
                  {detail.events.map((ev, idx) => (
                    <div
                      key={idx}
                      className={`py-2 flex items-baseline gap-3 ${
                        ev.level === 'error'
                          ? 'text-[#DC2626]'
                          : ev.level === 'warning'
                          ? 'text-[#B45309]'
                          : 'text-[#4B5563]'
                      }`}
                    >
                      <span className="text-[#9CA3AF] shrink-0">{(ev.timestamp_ms / 1000).toFixed(2)} с</span>
                      <span>{ev.message}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>

      {evidence && (
        <EvidenceModal
          title={evidence.title}
          subtitle={evidence.subtitle}
          overlayUrl={evidence.overlayUrl}
          rawUrl={evidence.rawUrl}
          onClose={() => setEvidence(null)}
        />
      )}
    </div>
  );
}
