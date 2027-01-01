import { Printer } from 'lucide-react';
import type { ContinuityBrief } from '../types/scanner';
import { EXPOSURE_LABELS } from '../utils/labels';
import { buttonClass } from './styles';

function exposureText({ status, exposureLevel }: ContinuityBrief): string {
  if (status === 'not_found') return 'Unknown, domain not found';
  if (status === 'unavailable') return 'Unknown, could not check';
  if (status === 'partial') return 'Unknown, check incomplete';
  if (status === 'self_reported') return 'Unknown, not scanned';
  return EXPOSURE_LABELS[exposureLevel];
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
  // On phones each row becomes a small block with its own labels: the name and Print button, then
  // the domain, then the two findings side by side where they fit.
  const cell = 'px-3 py-2 max-sm:p-0';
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
                  className={`border-t border-line align-top max-sm:flex max-sm:flex-wrap max-sm:gap-x-2 max-sm:gap-y-1 max-sm:px-2 max-sm:py-2 ${isSelected ? 'bg-navy-pale' : ''}`}
                >
                  <th
                    scope="row"
                    className={`break-words max-sm:order-1 max-sm:min-w-0 max-sm:flex-1 ${cell}`}
                  >
                    <button
                      type="button"
                      aria-current={isSelected ? 'true' : undefined}
                      onClick={() => onSelect(brief.id)}
                      className="min-h-6 text-left font-bold text-navy underline [overflow-wrap:anywhere]"
                    >
                      {business}
                    </button>
                    {isSelected && (
                      <span className="font-normal max-sm:ml-2 sm:block">Shown below</span>
                    )}
                  </th>
                  <td className={`[overflow-wrap:anywhere] max-sm:order-3 max-sm:w-full ${cell}`}>
                    <span className={label}>Domain: </span>
                    {brief.domain || 'None, from answers'}
                  </td>
                  <td className={`max-sm:order-4 ${cell}`}>
                    <span className={label}>Exposure: </span>
                    {exposureText(brief)}
                  </td>
                  <td className={`max-sm:order-5 ${cell}`}>
                    <span className={label}>Urgent items: </span>
                    {urgentText(brief)}
                  </td>
                  <td className={`max-sm:order-2 ${cell}`}>
                    <button
                      type="button"
                      onClick={() => onPrint(brief.id)}
                      className={buttonClass('secondary', 'small')}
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
