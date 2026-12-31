import { useRef, useState } from 'react';
import type { ScanState } from '../hooks/useScanner';
import { clearSavedResults } from '../utils/scanCache';

const SECONDARY =
  'rounded border border-control bg-white px-3 py-1.5 font-semibold text-navy hover:bg-navy-pale';

/** The worker starts about 2.5 lookups a second. */
const SECONDS_PER_LOOKUP = 0.42;

function timeLeft({ totalQueries, completedQueries }: ScanState['counts']): string {
  const seconds = Math.ceil((totalQueries - completedQueries) * SECONDS_PER_LOOKUP);
  if (seconds < 60) return `About ${Math.max(seconds, 1)} seconds left`;
  const minutes = Math.round(seconds / 60);
  return `About ${minutes} ${minutes === 1 ? 'minute' : 'minutes'} left`;
}

function outcomeText({ status, counts, duplicatesRemoved }: ScanState): string {
  if (status === 'failed') {
    return 'The scan stopped because of a fault in this page. Reload the page and try again.';
  }
  const { completedDomains, totalDomains } = counts;
  if (totalDomains === 0) return 'Nothing to scan. Put one company per line, with its domain.';
  const domains = `${totalDomains} ${totalDomains === 1 ? 'domain' : 'domains'}`;
  const scanned =
    status === 'cancelled'
      ? `Scan stopped. ${completedDomains} of ${domains} scanned.`
      : `${domains} scanned.`;
  if (duplicatesRemoved === 0) return scanned;
  return `${scanned} ${duplicatesRemoved} ${duplicatesRemoved === 1 ? 'repeat' : 'repeats'} skipped.`;
}

interface ScanFormProps {
  state: ScanState;
  onStart: (input: string, ignoreSaved: boolean) => void;
  onCancel: () => void;
}

export function ScanForm({ state, onStart, onCancel }: ScanFormProps) {
  const [input, setInput] = useState('');
  const [cleared, setCleared] = useState('');
  const { status, counts, rejected } = state;
  /** One button that changes from Scan to Stop, so it keeps the keyboard focus. */
  const mainButton = useRef<HTMLButtonElement>(null);
  const isScanning = status === 'scanning';

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (isScanning) return;
        const { submitter } = event.nativeEvent as SubmitEvent;
        setCleared('');
        onStart(input, submitter?.getAttribute('value') === 'fresh');
        // "Scan again" goes away while scanning, and the focus must not go with it.
        mainButton.current?.focus();
      }}
    >
      <label htmlFor="companies" className="block text-lg font-bold">
        Companies and domains
      </label>
      <p id="companies-help" className="mt-1 leading-snug">
        One per line. Web and email addresses work too, and you can paste from a spreadsheet.
      </p>
      <textarea
        id="companies"
        aria-describedby="companies-help"
        required
        rows={6}
        spellCheck={false}
        value={input}
        onChange={(event) => setInput(event.target.value)}
        placeholder={'Example Dental, example.com\ninfo@example.org'}
        className="mt-3 block w-full resize-y rounded border border-control bg-white p-3 text-base leading-relaxed placeholder:text-muted"
      />

      {isScanning ? (
        <button
          ref={mainButton}
          type="button"
          onClick={(event) => {
            // The second click of a double-click on "Scan domains" lands here. It must not stop the scan.
            if (event.detail < 2) onCancel();
          }}
          className="mt-3 w-full rounded border border-control bg-white px-5 py-3 text-lg font-bold text-navy hover:bg-navy-pale"
        >
          Stop scan
        </button>
      ) : (
        <button
          ref={mainButton}
          type="submit"
          className="mt-3 w-full rounded border border-navy bg-navy px-5 py-3 text-lg font-bold text-white hover:bg-navy-dark"
        >
          Scan domains
        </button>
      )}

      <div className="mt-2 flex flex-wrap gap-2">
        {!isScanning && (
          <>
            <button type="submit" value="fresh" className={SECONDARY}>
              Scan again, ignoring saved results
            </button>
            <button
              type="button"
              onClick={() =>
                setCleared(
                  clearSavedResults()
                    ? 'Saved results cleared.'
                    : 'This browser would not let the page clear its storage.',
                )
              }
              className={SECONDARY}
            >
              Clear saved results
            </button>
          </>
        )}
      </div>
      <p role="status" className="mt-2 font-semibold empty:mt-0">
        {cleared}
      </p>

      {isScanning && (
        <div className="mt-4">
          <progress
            aria-label="Scan progress"
            max={counts.totalQueries || 1}
            value={counts.completedQueries}
            className="block h-3 w-full appearance-none border border-control bg-white [&::-moz-progress-bar]:bg-navy [&::-webkit-progress-bar]:bg-white [&::-webkit-progress-value]:bg-navy"
          />
          <p className="mt-2">
            {counts.completedDomains} of {counts.totalDomains} done. {timeLeft(counts)}.
          </p>
        </div>
      )}

      <p role="status" className="mt-4 font-semibold empty:mt-0">
        {status === 'idle' || isScanning ? '' : outcomeText(state)}
      </p>

      {rejected.length > 0 && (
        <div className="mt-3 rounded border border-line border-l-4 border-l-soon bg-white p-3">
          <h2 className="font-bold">
            {rejected.length} {rejected.length === 1 ? 'entry was' : 'entries were'} not scanned
          </h2>
          <ul
            tabIndex={0}
            aria-label="Entries not scanned"
            className="mt-2 max-h-60 space-y-2 overflow-y-auto leading-snug"
          >
            {rejected.map(({ input: entry, reason }, index) => (
              <li key={index}>
                <span className="break-words font-semibold">{entry}</span>
                <br />
                {reason}
              </li>
            ))}
          </ul>
        </div>
      )}
    </form>
  );
}
