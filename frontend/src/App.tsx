import { useEffect, useState } from 'react';
import {
  Monitor,
  Sliders,
  Layers,
  FileSpreadsheet,
  BarChart3,
  UserCheck,
  ShieldCheck,
  LogOut,
  ArrowRight,
} from 'lucide-react';
import { api } from './api';
import type { CycleProgram, CycleSummary, PanelConfig, SamplesResponse, UserRole } from './types';
import { PnppkLogo } from './components/PnppkLogo';
import { LiveMonitorTab } from './components/LiveMonitorTab';
import { RoiEditorTab } from './components/RoiEditorTab';
import { BatchTab } from './components/BatchTab';
import { ProtocolsTab } from './components/ProtocolsTab';
import { AnalyticsTab } from './components/AnalyticsTab';

type TabId = 'live' | 'roi' | 'batch' | 'protocols' | 'analytics';

export default function App() {
  const [role, setRole] = useState<UserRole | null>(null);
  const [operatorId, setOperatorId] = useState<string>('engineer_01');
  const [shiftName, setShiftName] = useState<string>('Смена 1');
  const [tab, setTab] = useState<TabId>('live');

  const [panels, setPanels] = useState<PanelConfig[]>([]);
  const [programs, setPrograms] = useState<CycleProgram[]>([]);
  const [samples, setSamples] = useState<SamplesResponse | null>(null);
  const [cycles, setCycles] = useState<CycleSummary[]>([]);
  const [focusCycleCode, setFocusCycleCode] = useState<string | null>(null);
  const [sysInfo, setSysInfo] = useState<{ algorithm_version: string; cpu_percent: number } | null>(null);

  const loadAll = async () => {
    try {
      const [p, pr, sm, cy, hl] = await Promise.all([
        api.panels(),
        api.programs(),
        api.samples(),
        api.cycles(),
        api.health(),
      ]);
      setPanels(p);
      setPrograms(pr);
      setSamples(sm);
      setCycles(cy);
      setSysInfo(hl);
    } catch {
      // сервер запускается
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleLogin = (selectedRole: UserRole) => {
    setRole(selectedRole);
    if (selectedRole === 'engineer') {
      setOperatorId('engineer_01');
      setTab('live');
    } else {
      setOperatorId('supervisor_01');
      setTab('protocols');
    }
  };

  const openCycleInProtocols = (cycleCode: string) => {
    setFocusCycleCode(cycleCode);
    setTab('protocols');
  };

  // Экран выбора роли — спокойный светлый рабочий лист ПАО ПНППК
  if (!role) {
    return (
      <div className="min-h-screen bg-[#F6F7F9] flex flex-col">
        <header className="h-16 bg-white border-b border-[#E4E7EC]">
          <div className="max-w-[1200px] h-full mx-auto px-6 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <PnppkLogo className="h-7 w-auto text-[#0B4399]" />
              <div className="h-5 w-px bg-[#E4E7EC]" />
              <span className="text-[15px] font-medium text-[#111827]">ОптикПУ-13</span>
            </div>
            <span className="font-vfd text-[12px] text-[#6B7280]">ПАО «ПНППК» · Стенд ПУ-13.001</span>
          </div>
        </header>

        <main className="flex-1 flex items-center justify-center p-6">
          <div className="w-full max-w-[780px] space-y-8">
            <div className="space-y-3">
              <h1 className="text-[32px] leading-[1.15] font-medium text-[#111827]">
                Оптический контроль испытаний навигационной системы по пульту ПУ-13
              </h1>
              <p className="text-[15px] leading-[1.5] text-[#4B5563] max-w-[600px]">
                Фиксация гирокомпасирования, чтение показаний монохромного индикатора, поиск расхождений с кадром-доказательством и автоматический протокол.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <button
                onClick={() => handleLogin('engineer')}
                className="group text-left rounded-xl border border-[#E4E7EC] bg-white hover:border-[#0B4399] p-6 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-colors flex flex-col justify-between gap-6"
              >
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <UserCheck className="w-4 h-4 text-[#0B4399]" strokeWidth={1.5} />
                    <span className="font-vfd text-[12px] text-[#6B7280]">Рабочее место стенда</span>
                  </div>
                  <div className="text-[16px] font-medium text-[#111827]">Инженер-испытатель</div>
                  <p className="text-[13px] leading-[1.5] text-[#4B5563]">
                    Подключение видео, PNG или камеры, запуск цикла ГК, контроль полей и уверенности, настройка зон ROI и пакетный прогон.
                  </p>
                </div>
                <div className="inline-flex items-center gap-2 text-[13px] font-medium text-[#0B4399]">
                  Открыть пульт стенда
                  <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" strokeWidth={1.5} />
                </div>
              </button>

              <button
                onClick={() => handleLogin('supervisor')}
                className="group text-left rounded-xl border border-[#E4E7EC] bg-white hover:border-[#0B4399] p-6 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-colors flex flex-col justify-between gap-6"
              >
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <ShieldCheck className="w-4 h-4 text-[#0B4399]" strokeWidth={1.5} />
                    <span className="font-vfd text-[12px] text-[#6B7280]">Приёмка и контроль</span>
                  </div>
                  <div className="text-[16px] font-medium text-[#111827]">Руководитель испытаний</div>
                  <p className="text-[13px] leading-[1.5] text-[#4B5563]">
                    Лента циклов смены, разбор расхождений по кадрам-доказательствам, выгрузка CSV и ZIP-архивов, аналитика повторяемости азимута.
                  </p>
                </div>
                <div className="inline-flex items-center gap-2 text-[13px] font-medium text-[#0B4399]">
                  Перейти к протоколам
                  <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" strokeWidth={1.5} />
                </div>
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 pt-4 border-t border-[#E4E7EC] text-[12px] text-[#6B7280]">
              <span className="font-vfd">Алгоритм: {sysInfo?.algorithm_version || 'pu13-hybrid-template-v1.0'}</span>
              <span>Локальная обработка на CPU · без внешних облачных сервисов</span>
            </div>
          </div>
        </main>
      </div>
    );
  }

  const navItems: Array<{ id: TabId; label: string; icon: typeof Monitor; roles: UserRole[] }> = [
    { id: 'live', label: 'Пульт и цикл', icon: Monitor, roles: ['engineer', 'supervisor'] },
    { id: 'roi', label: 'Редактор ROI', icon: Sliders, roles: ['engineer'] },
    { id: 'batch', label: 'Пакетная обработка', icon: Layers, roles: ['engineer', 'supervisor'] },
    { id: 'protocols', label: 'Протоколы', icon: FileSpreadsheet, roles: ['engineer', 'supervisor'] },
    { id: 'analytics', label: 'Аналитика', icon: BarChart3, roles: ['supervisor', 'engineer'] },
  ];

  const visibleNav = navItems.filter((n) => n.roles.includes(role));

  return (
    <div className="min-h-screen bg-[#F6F7F9] text-[#111827] flex flex-col">
      {/* Верхняя панель: 60px, чистый белый фон, фирменный знак ПНППК */}
      <header className="sticky top-0 z-30 h-15 bg-white border-b border-[#E4E7EC]">
        <div className="max-w-[1520px] h-full mx-auto px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-6 min-w-0">
            <button
              onClick={() => setRole(null)}
              className="flex items-center gap-3 shrink-0 text-left"
              title="На экран выбора роли"
            >
              <PnppkLogo className="h-7 w-auto text-[#0B4399]" />
              <div className="leading-none">
                <div className="text-[15px] font-semibold text-[#111827]">ОптикПУ-13</div>
                <div className="text-[11px] text-[#6B7280] mt-1">ПАО «ПНППК»</div>
              </div>
            </button>

            <div className="h-5 w-px bg-[#E4E7EC] hidden md:block" />

            <nav className="flex items-center gap-1 overflow-x-auto">
              {visibleNav.map((item) => {
                const Icon = item.icon;
                const active = tab === item.id;
                return (
                  <button
                    key={item.id}
                    onClick={() => setTab(item.id)}
                    className={`h-9 inline-flex items-center gap-2 rounded-lg px-3 text-[13px] whitespace-nowrap transition-colors ${
                      active
                        ? 'bg-[#EEF4FF] text-[#0B4399] font-medium'
                        : 'text-[#4B5563] hover:text-[#111827] hover:bg-[#F1F3F6]'
                    }`}
                  >
                    <Icon className="w-4 h-4 shrink-0" strokeWidth={1.5} />
                    {item.label}
                  </button>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <select
              value={shiftName}
              onChange={(e) => setShiftName(e.target.value)}
              aria-label="Смена"
              className="h-8 rounded-lg border border-[#E4E7EC] bg-white px-2.5 text-[12px] text-[#4B5563] hover:border-[#CBD5E1]"
            >
              <option value="Смена 1">Смена 1</option>
              <option value="Смена 2">Смена 2</option>
              <option value="Смена 3">Смена 3</option>
            </select>

            <div className="flex rounded-lg border border-[#E4E7EC] bg-[#F1F3F6] p-0.5 text-[12px]">
              <button
                onClick={() => handleLogin('engineer')}
                className={`h-7 rounded-md px-2.5 transition-colors ${
                  role === 'engineer'
                    ? 'bg-white text-[#111827] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                    : 'text-[#6B7280] hover:text-[#111827]'
                }`}
              >
                Инженер
              </button>
              <button
                onClick={() => handleLogin('supervisor')}
                className={`h-7 rounded-md px-2.5 transition-colors ${
                  role === 'supervisor'
                    ? 'bg-white text-[#111827] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                    : 'text-[#6B7280] hover:text-[#111827]'
                }`}
              >
                Руководитель
              </button>
            </div>

            {sysInfo && (
              <span className="hidden xl:inline-block font-vfd text-[12px] text-[#6B7280]">
                CPU {sysInfo.cpu_percent}%
              </span>
            )}

            <button
              onClick={() => setRole(null)}
              aria-label="Сменить роль"
              className="h-8 w-8 inline-flex items-center justify-center rounded-lg text-[#6B7280] hover:bg-[#F1F3F6] hover:text-[#111827] transition-colors"
            >
              <LogOut className="w-4 h-4" strokeWidth={1.5} />
            </button>
          </div>
        </div>
      </header>

      {/* Рабочая область */}
      <main className="flex-1 max-w-[1520px] w-full mx-auto px-6 py-6">
        {tab === 'live' && (
          <LiveMonitorTab
            panels={panels}
            programs={programs}
            samples={samples}
            operatorId={operatorId}
            shiftName={shiftName}
            onRefreshSamples={() => api.samples().then(setSamples)}
            onCycleFinished={() => api.cycles().then(setCycles)}
          />
        )}

        {tab === 'roi' && (
          <RoiEditorTab
            panels={panels}
            samples={samples}
            onPanelsUpdated={() => api.panels().then(setPanels)}
          />
        )}

        {tab === 'batch' && (
          <BatchTab
            panels={panels}
            programs={programs}
            samples={samples}
            operatorId={operatorId}
            shiftName={shiftName}
            onOpenCycle={openCycleInProtocols}
            onBatchesChanged={() => api.cycles().then(setCycles)}
          />
        )}

        {tab === 'protocols' && (
          <ProtocolsTab cycles={cycles} initialCycleCode={focusCycleCode} />
        )}

        {tab === 'analytics' && <AnalyticsTab />}
      </main>
    </div>
  );
}
