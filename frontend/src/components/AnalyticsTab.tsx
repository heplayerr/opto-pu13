import { useEffect, useState } from 'react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  LineChart,
  Line,
} from 'recharts';
import { RefreshCw } from 'lucide-react';
import { api } from '../api';
import type { AnalyticsData } from '../types';

export function AnalyticsTab() {
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      setData(await api.analytics());
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (!data) {
    return <div className="py-16 text-center text-[13px] text-[#6B7280]">Загрузка аналитики испытаний</div>;
  }

  const k = data.kpis;
  const az = data.azimuth_repeatability;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[18px] font-medium text-[#111827]">Аналитика испытаний и качества распознавания</h1>
          <p className="text-[13px] text-[#6B7280] mt-0.5">
            Сводные показатели по всем сменам, циклам и полям пульта ПУ-13
          </p>
        </div>
        <button
          onClick={load}
          disabled={loading}
          className="h-9 inline-flex items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white hover:bg-[#F6F7F9] px-3.5 text-[13px] font-medium text-[#111827] transition-colors"
        >
          <RefreshCw className={`w-4 h-4 text-[#6B7280] ${loading ? 'animate-spin' : ''}`} strokeWidth={1.5} />
          Обновить
        </button>
      </div>

      {/* 4 чистые KPI-карточки без декоративных иконок */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          {
            label: 'Закрыто без участия человека',
            value: `${k.auto_closed_pct}%`,
            note: `В норме: ${k.passed_cycles} из ${k.total_cycles} циклов`,
          },
          {
            label: 'Средняя уверенность OCR',
            value: `${k.avg_confidence_pct}%`,
            note: `Аномалий выявлено: ${k.total_anomalies}`,
          },
          {
            label: 'Время обработки кадра',
            value: `${k.avg_frame_ms} мс`,
            note: 'Допуск по ТЗ: не более 300 мс',
          },
          {
            label: 'СКО азимута между циклами',
            value: `${az.std_deg}°`,
            note: `Среднее ${az.mean_deg}° · разброс ${az.spread_deg}°`,
          },
        ].map((card) => (
          <div
            key={card.label}
            className="rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
          >
            <div className="text-[12px] text-[#6B7280]">{card.label}</div>
            <div className="font-vfd text-[28px] leading-none font-medium text-[#111827] mt-3">
              {card.value}
            </div>
            <div className="text-[12px] text-[#6B7280] mt-2">{card.note}</div>
          </div>
        ))}
      </div>

      {/* Асимметричный главный блок: 8 колонок ведущий график + 4 колонки ранжированный список точности полей */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div className="xl:col-span-8 rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)]">
          <div className="flex flex-wrap items-baseline justify-between gap-2 mb-4">
            <div>
              <h2 className="text-[15px] font-medium text-[#111827]">Повторяемость азимута от цикла к циклу</h2>
              <p className="text-[12px] text-[#6B7280] mt-0.5">Измеренный курс в режиме «Навигация», градусы</p>
            </div>
            <span className="font-vfd text-[12px] text-[#4B5563]">
              Среднее {az.mean_deg}° · СКО {az.std_deg}°
            </span>
          </div>
          <div className="h-[300px]">
            {az.series.length === 0 ? (
              <div className="h-full flex items-center justify-center text-[13px] text-[#6B7280]">
                Нет завершённых измерений азимута
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={az.series} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" vertical={false} />
                  <XAxis
                    dataKey="cycle_code"
                    tickFormatter={(v: string) => `#${String(v).slice(-4)}`}
                    interval="preserveStartEnd"
                    minTickGap={24}
                    tick={{ fill: '#6B7280', fontSize: 11, fontFamily: 'IBM Plex Mono' }}
                    axisLine={{ stroke: '#E5E7EB' }}
                    tickLine={false}
                  />
                  <YAxis domain={['auto', 'auto']} tick={{ fill: '#6B7280', fontSize: 11, fontFamily: 'IBM Plex Mono' }} axisLine={false} tickLine={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#FFFFFF',
                      borderColor: '#E4E7EC',
                      borderRadius: 8,
                      fontSize: 12,
                      boxShadow: '0 4px 12px rgba(0,0,0,0.06)',
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="azimuth_deg"
                    name="Азимут (°)"
                    stroke="#0B4399"
                    strokeWidth={2}
                    dot={{ r: 3.5, fill: '#0B4399', strokeWidth: 0 }}
                    activeDot={{ r: 5, fill: '#0B4399' }}
                  />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        {/* Ранжированный список точности и полноты по полям (вместо второго равновеликого графика) */}
        <div className="xl:col-span-4 rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)] flex flex-col">
          <div className="mb-4">
            <h2 className="text-[15px] font-medium text-[#111827]">Точность и полнота по полям</h2>
            <p className="text-[12px] text-[#6B7280] mt-0.5">Средняя уверенность OCR и доля прочитанных полей</p>
          </div>
          <div className="space-y-3 flex-1">
            {data.fields_metrics.map((m) => (
              <div key={m.field_id} className="space-y-1">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="font-vfd text-[#111827]">{m.field_id}</span>
                  <span className="font-vfd text-[#4B5563]">
                    {m.precision_pct}% · полнота {m.recall_pct}%
                  </span>
                </div>
                <div className="h-1.5 w-full rounded-full bg-[#ECEFF4] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[#0B4399]"
                    style={{ width: `${Math.min(100, m.precision_pct)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Нижний асимметричный ряд: 7 колонок смены + 5 колонок таблица длительностей шагов */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div className="xl:col-span-7 rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)]">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-[15px] font-medium text-[#111827]">Расхождения и аномалии по сменам</h2>
            <div className="flex items-center gap-4 text-[12px] text-[#6B7280]">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[#0B4399]" /> Норма
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[#DC2626]" /> Расхождения
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-[#9CA3AF]" /> Аномалии
              </span>
            </div>
          </div>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.shifts} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" vertical={false} />
                <XAxis dataKey="shift" tick={{ fill: '#6B7280', fontSize: 12 }} axisLine={{ stroke: '#E5E7EB' }} tickLine={false} />
                <YAxis tick={{ fill: '#6B7280', fontSize: 11, fontFamily: 'IBM Plex Mono' }} axisLine={false} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#FFFFFF',
                    borderColor: '#E4E7EC',
                    borderRadius: 8,
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="passed" name="Соответствует" fill="#0B4399" radius={[4, 4, 0, 0]} maxBarSize={28} />
                <Bar dataKey="mismatches" name="Расхождения" fill="#DC2626" radius={[4, 4, 0, 0]} maxBarSize={28} />
                <Bar dataKey="anomalies" name="Аномалии" fill="#9CA3AF" radius={[4, 4, 0, 0]} maxBarSize={28} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="xl:col-span-5 rounded-xl border border-[#E4E7EC] bg-white p-5 shadow-[0_1px_2px_rgba(0,0,0,0.03)]">
          <h2 className="text-[15px] font-medium text-[#111827] mb-4">Длительность шагов цикла</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[12px]">
              <thead>
                <tr className="border-b border-[#E4E7EC] text-[#6B7280]">
                  <th className="py-2 pr-3 font-medium">Шаг</th>
                  <th className="py-2 px-2 font-medium text-right">Среднее</th>
                  <th className="py-2 pl-2 font-medium text-right">Макс</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F1F3F6]">
                {data.step_durations.map((s) => (
                  <tr key={s.step}>
                    <td className="py-2.5 pr-3 text-[#111827] max-w-[260px] truncate" title={s.step}>{s.step}</td>
                    <td className="py-2.5 px-2 text-right font-vfd text-[#4B5563]">{s.avg_ms} мс</td>
                    <td className="py-2.5 pl-2 text-right font-vfd text-[#6B7280]">{s.max_ms} мс</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
