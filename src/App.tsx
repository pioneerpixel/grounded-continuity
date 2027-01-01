import { Printer } from 'lucide-react';
import { useEffect, useState } from 'react';
import { flushSync } from 'react-dom';
import { AdvisorForm } from './components/AdvisorForm';
import { AnswersForm } from './components/AnswersForm';
import { PrintableBrief } from './components/PrintableBrief';
import { ScanForm } from './components/ScanForm';
import { SummaryTable } from './components/SummaryTable';
import { buttonClass } from './components/styles';
import { useScanner } from './hooks/useScanner';
import type { ContinuityBrief } from './types/scanner';
import { readAdvisor, saveAdvisor, type Advisor } from './utils/advisor';
import { briefFromAnswers } from './utils/analyzer';
import { EXAMPLE_BRIEF } from './utils/exampleBrief';

export function App() {
  const { state, start, cancel } = useScanner();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  /** What the print command was asked for. Null means the brief on screen. */
  const [printing, setPrinting] = useState<{ id: string } | 'all' | null>(null);
  const [answered, setAnswered] = useState<ContinuityBrief[]>([]);
  const [advisor, setAdvisor] = useState(readAdvisor);
  const [isAdvisorSaved, setIsAdvisorSaved] = useState(true);

  const briefs = [...answered, ...state.briefs];
  const selected = briefs.find(({ id }) => id === selectedId) ?? state.briefs[0] ?? answered[0];
  // Until the first result arrives, the example must not pass for one.
  const isWaiting = !selected && state.status === 'scanning';
  const printed =
    printing === 'all'
      ? briefs
      : isWaiting
        ? []
        : [briefs.find(({ id }) => id === printing?.id) ?? selected ?? EXAMPLE_BRIEF];

  const changeAdvisor = (next: Advisor) => {
    setAdvisor(next);
    setIsAdvisorSaved(saveAdvisor(next));
  };

  // A new scan shows its own first result, not the brief that was open before.
  const startScan = (input: string, ignoreSaved: boolean) => {
    setSelectedId(null);
    start(input, ignoreSaved);
  };

  const makeFromAnswers = (businessName: string, vendorIds: string[]) => {
    const brief = briefFromAnswers(businessName, vendorIds, new Date().toISOString());
    setAnswered((earlier) => [brief, ...earlier.filter(({ id }) => id !== brief.id)]);
    setSelectedId(brief.id);
  };

  // Afterwards, the browser's own print command goes back to printing the brief on screen.
  useEffect(() => {
    const reset = () => setPrinting(null);
    window.addEventListener('afterprint', reset);
    return () => window.removeEventListener('afterprint', reset);
  }, []);

  const print = (what: { id: string } | 'all' | null) => {
    flushSync(() => setPrinting(what));
    window.print();
  };

  return (
    <>
      <main className="mx-auto grid max-w-7xl gap-8 px-4 py-6 sm:px-8 lg:grid-cols-[23rem_minmax(0,1fr)] lg:grid-rows-[auto_1fr] lg:gap-x-10 lg:py-10 print:hidden">
        <div>
          <header>
            <p className="font-extrabold text-navy">Grounded Continuity</p>
            <h1 className="mt-3 text-3xl font-extrabold leading-[1.1] text-navy-dark sm:text-4xl">
              One page to reach for when a vendor goes down
            </h1>
            <p className="mt-4 text-pretty text-lg leading-snug">
              Scan a company's public DNS records to see who its email and website depend on. Print
              the result and keep it where people can find it.
            </p>
          </header>

          <div className="mt-8">
            <ScanForm state={state} onStart={startScan} onCancel={cancel} />
          </div>
          <div className="mt-6">
            <AnswersForm onMake={makeFromAnswers} />
          </div>
          <div className="mt-4">
            <AdvisorForm advisor={advisor} isSaved={isAdvisorSaved} onChange={changeAdvisor} />
          </div>
        </div>

        <section
          id="results"
          aria-label="Continuity brief"
          tabIndex={-1}
          className="min-w-0 scroll-mt-4 lg:col-start-2 lg:row-span-2 lg:row-start-1"
        >
          {selected && (
            <>
              <SummaryTable
                briefs={briefs}
                selectedId={selected.id}
                onSelect={setSelectedId}
                onPrint={(id) => print({ id })}
              />
              <div className="mb-4 flex flex-wrap gap-3">
                <button
                  type="button"
                  onClick={() => print(null)}
                  className={`${buttonClass('primary', 'large')} w-full sm:w-auto`}
                >
                  <Printer aria-hidden size={20} /> Print this brief
                </button>
                {briefs.length > 1 && (
                  <button
                    type="button"
                    onClick={() => print('all')}
                    className={`${buttonClass('secondary', 'large')} w-full sm:w-auto`}
                  >
                    <Printer aria-hidden size={20} /> Print all {briefs.length}
                  </button>
                )}
              </div>
              <PrintableBrief brief={selected} advisor={advisor} />
            </>
          )}
          {isWaiting && (
            <p className="rounded border border-dashed border-control bg-white p-6 font-semibold">
              Scanning. Your first brief will appear here.
            </p>
          )}
          {!selected && !isWaiting && (
            <>
              <div className="mb-3">
                <h2 className="text-lg font-bold">Example, not your results</h2>
                <p className="leading-snug">
                  Example Dental is a made-up company. Your own briefs will appear here.
                </p>
              </div>
              <PrintableBrief brief={EXAMPLE_BRIEF} advisor={advisor} isExample />
            </>
          )}
        </section>

        <footer
          id="privacy"
          tabIndex={-1}
          className="scroll-mt-4 border-t border-line pt-6 leading-snug text-muted lg:col-start-1 lg:row-start-2 lg:border-t-0 lg:pt-0"
        >
          Your list stays in this browser. A scan sends only the domain names found in it, to
          Cloudflare's public DNS service, or to Google's when Cloudflare does not answer. To find a
          renewal date, it also sends the domain name to the registry that runs its ending, such as
          Verisign for .com. Scan results are saved in this browser for 24 hours. Your details stay
          saved until you erase them. Cloudflare Web Analytics counts visits to this page without
          cookies. It is not given your list, answers or details.
        </footer>
      </main>

      {/* The paper copies wait off screen, where they can be measured. */}
      <div
        aria-hidden
        inert
        className="fixed left-[-9999px] top-0 w-[7.5in] print:static print:w-auto"
      >
        {printed.map((brief) => (
          <PrintableBrief
            key={brief.id}
            brief={brief}
            advisor={advisor}
            isExample={brief === EXAMPLE_BRIEF}
            isPaper
          />
        ))}
      </div>
    </>
  );
}
