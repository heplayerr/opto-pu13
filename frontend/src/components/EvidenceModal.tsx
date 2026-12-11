import { useState } from 'react';
import { X, Eye, Layers } from 'lucide-react';

interface EvidenceModalProps {
  title: string;
  subtitle?: string;
  overlayUrl: string | null;
  rawUrl: string | null;
  onClose: () => void;
}

export function EvidenceModal({ title, subtitle, overlayUrl, rawUrl, onClose }: EvidenceModalProps) {
  const [mode, setMode] = useState<'overlay' | 'raw'>(overlayUrl ? 'overlay' : 'raw');
  const activeUrl = mode === 'overlay' ? overlayUrl || rawUrl : rawUrl || overlayUrl;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#111827]/45 p-6"
      onClick={onClose}
    >
      <div
        className="w-full max-w-4xl rounded-2xl border border-[#E4E7EC] bg-white shadow-[0_12px_32px_rgba(17,24,39,0.14)] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-4 border-b border-[#E4E7EC] px-6 py-4">
          <div className="min-w-0">
            <h3 className="text-[15px] font-medium text-[#111827] truncate">{title}</h3>
            {subtitle && <p className="text-[13px] text-[#6B7280] mt-1 truncate">{subtitle}</p>}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {overlayUrl && rawUrl && (
              <div className="flex rounded-lg border border-[#E4E7EC] bg-[#F1F3F6] p-1 text-[13px]">
                <button
                  onClick={() => setMode('overlay')}
                  className={`flex items-center gap-2 rounded-md px-3 py-1 transition-colors ${
                    mode === 'overlay'
                      ? 'bg-white text-[#111827] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                      : 'text-[#6B7280] hover:text-[#111827]'
                  }`}
                >
                  <Layers className="w-4 h-4" strokeWidth={1.5} />
                  Растр и зоны
                </button>
                <button
                  onClick={() => setMode('raw')}
                  className={`flex items-center gap-2 rounded-md px-3 py-1 transition-colors ${
                    mode === 'raw'
                      ? 'bg-white text-[#111827] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                      : 'text-[#6B7280] hover:text-[#111827]'
                  }`}
                >
                  <Eye className="w-4 h-4" strokeWidth={1.5} />
                  Исходный кадр
                </button>
              </div>
            )}
            <button
              onClick={onClose}
              aria-label="Закрыть окно"
              className="rounded-lg p-2 text-[#6B7280] hover:bg-[#F1F3F6] hover:text-[#111827] transition-colors"
            >
              <X className="w-4 h-4" strokeWidth={1.5} />
            </button>
          </div>
        </div>

        <div className="bg-[#0D1117] flex items-center justify-center p-6 min-h-[280px]">
          {activeUrl ? (
            <img
              src={activeUrl}
              alt={title}
              className="max-h-[68vh] w-auto rounded-lg border border-white/10"
            />
          ) : (
            <div className="text-[13px] text-[#9CA3AF]">Изображение кадра-доказательства отсутствует</div>
          )}
        </div>
      </div>
    </div>
  );
}
