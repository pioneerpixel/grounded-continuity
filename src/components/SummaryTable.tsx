import { Printer } from 'lucide-react';
import type { ContinuityBrief, ExposureLevel } from '../types/scanner';

const LEVELS: Record<ExposureLevel, string> = {
  high: 'High',
  moderate: 'Moderate',
  low: 'Low',
  unknown: 'Unknown',
};

function exposureText({ status, exposureLevel }: ContinuityBrief): string {
  if (status === 'not_found') return 'Unknown, domain not found';
  if (status === 'unavailable') return 'Unknown, could not check';
  if (status === 'partial') return 'Unknown, check incomplete';
  if (status === 'self_reported') return 'Unknown, not scanned';
  return LEVELS[exposureLevel];
}

function urgentText({ status, flags }: ContinuityBrief): string {
  const urgent = flags.filter((flag) => flag.severity === 'high').length;
  if (urgent > 0) return String(urgent);
  return status === 'complete' ? '0' : 'Not known';
}

/** Longer lists scroll inside their own box, so the brief stays close to the top. */
const MAX_ROWS_WITHOUT_SCROLLING = 8;

interface SummaryTableProps {
  briefs: ContinuityBrief[];
  selectedId: string;
  onSelect: (id: string) => void;
  onPrint: (id: string) => void;
}

/** Every result at a glance. Choosing a business shows its brief. */
export function SummaryTable({ briefs, selectedId, onSelect, onPrint }: SummaryTableProps) {
  // On phones each row becomes a small block with its own labels.
  const cell = 'px-3 py-1 sm:py-2 max-sm:block';
  const label = 'font-semibold sm:hidden';
  const isLong = briefs.length > MAX_ROWS_WITHOUT_SCROLLING;
  return (
    <>
      {isLong && (
        <p className="mb-2 font-semibold">
          {briefs.length} results. Scroll inside the list to see them all.
        </p>
      )}
      <div
        {...(isLong && { role: 'region', 'aria-label': 'All results', tabIndex: 0 })}
        className={`mb-4 rounded border border-line bg-white ${isLong ? 'max-h-96 overflow-y-auto' : ''}`}
      >
        <table className="w-full border-collapse text-left max-sm:block">
          <caption className="sr-only">All results. Choose a business to see its brief.</caption>
          <thead className="max-sm:sr-only">
            <tr className="border-b border-line">
              {['Business', 'Domain', 'Exposure', 'Urgent items', 'Print'].map((heading) => (
                <th key={heading} scope="col" className="px-3 py-2">
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="max-sm:block">
            {briefs.map((brief) => {
              const isSelected = brief.id === selectedId;
              const business = brief.companyName ?? brief.domain;
              return (
                <tr
                  key={brief.id}
                  className={`border-t border-line align-top max-sm:block max-sm:py-2 ${isSelected ? 'bg-navy-pale' : ''}`}
                >
                  <th scope="row" className={`break-words ${cell}`}>
                    <button
                      type="button"
                      aria-current={isSelected ? 'true' : undefined}
                      onClick={() => onSelect(brief.id)}
                      className="min-h-6 text-left font-bold text-navy underline [overflow-wrap:anywhere]"
                    >
                      {business}
                    </button>
                    {isSelected && <span className="block font-normal">Shown below</span>}
                  </th>
                  <td className={`[overflow-wrap:anywhere] ${cell}`}>
                    <span className={label}>Domain: </span>
                    {brief.domain || 'None, from answers'}
                  </td>
                  <td className={cell}>
                    <span className={label}>Exposure: </span>
                    {exposureText(brief)}
                  </td>
                  <td className={cell}>
                    <span className={label}>Urgent items: </span>
                    {urgentText(brief)}
                  </td>
                  <td className={cell}>
                    <button
                      type="button"
                      onClick={() => onPrint(brief.id)}
                      className="inline-flex items-center gap-1 rounded border border-control bg-white px-3 py-1 font-bold text-navy hover:bg-navy-pale"
                    >
                      <Printer aria-hidden size={16} /> Print
                      <span className="sr-only"> brief for {business}</span>
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
