import { Fragment, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import type {
  BriefStatus,
  ContinuityBrief,
  EvidenceStrength,
  OutageReference,
  OutageStep,
  RiskSeverity,
  VendorCategory,
} from '../types/scanner';
import type { Advisor } from '../utils/advisor';
import { EXPOSURE_LABELS } from '../utils/labels';

const SEVERITY_LABELS: Record<RiskSeverity, string> = {
  high: 'Urgent',
  medium: 'Soon',
  low: 'When you can',
  info: 'For information',
};

const SEVERITY_STYLES: Record<RiskSeverity, string> = {
  high: 'border-urgent bg-urgent text-white',
  medium: 'border-soon bg-soon-pale text-soon',
  low: 'border-control bg-white text-ink',
  info: 'border-control bg-white text-ink',
};

const DOMAIN_HOST = 'Domain host (DNS)';

const BACKBONE: readonly { title: string; categories: VendorCategory[] }[] = [
  {
    title: 'Email',
    categories: ['email_suite', 'email_hosting', 'email_security', 'email_forwarding'],
  },
  { title: 'Website', categories: ['web_hosting'] },
  { title: DOMAIN_HOST, categories: ['dns_hosting'] },
  { title: 'Connected apps', categories: ['email_delivery', 'business_app'] },
];

const EVIDENCE_HEADINGS: Record<EvidenceStrength, string> = {
  in_use: 'In use',
  reported: 'You told us you use',
  authorized: 'Approved to send email as you',
  linked: 'Set up at some point',
};

/** A failed lookup must not read as "you have none". */
const EMPTY_COLUMN: Partial<Record<BriefStatus, string>> = {
  complete: 'None seen in public records.',
  partial: 'None seen, but the check was not complete.',
  self_reported: 'None named.',
};

/** Per row. More would crowd the paper, and the row still names every vendor. */
const MAX_PAPER_STEPS = 2;

const BACKUP_SOURCE_URL =
  'https://learn.microsoft.com/en-us/azure/security/fundamentals/shared-responsibility';

/** Paper type sizes from most to least comfortable. Nothing on paper is smaller than 8pt. */
const PAPER_STYLES = [
  'text-[10pt] leading-[1.35]',
  'text-[9.4pt] leading-[1.32]',
  'text-[8.7pt] leading-[1.28]',
  'text-[8pt] leading-[1.22]',
] as const;

const SMALLEST = PAPER_STYLES.length - 1;

/** Letter height (11in) less the 0.5in margins set in index.css, and a little spare. */
const PAGE_HEIGHT_PX = 952;

function formatDate(isoDate: string, options: Intl.DateTimeFormatOptions = {}): string {
  return new Date(isoDate).toLocaleDateString('en-US', { dateStyle: 'long', ...options });
}

function dateLine({ status, scannedAt }: ContinuityBrief, isExample: boolean): string {
  if (isExample) return 'Example, not a real company';
  const verb = status === 'self_reported' ? 'Answered' : 'Checked';
  return `${verb} ${formatDate(scannedAt)}`;
}

function exposureNote({ status, exposureLevel }: ContinuityBrief): string {
  if (status === 'self_reported') return 'Based on your answers, not a scan.';
  if (status === 'not_found') return 'The domain was not found, so there was nothing to check.';
  if (exposureLevel === 'unknown') return 'The check of public records was not complete.';
  return 'Covers only what public records show, not backups, passwords or contracts.';
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-[0.8em]">
      <h3 className="border-b border-navy pb-[0.1em] text-[1.2em] font-extrabold leading-tight text-navy">
        {title}
      </h3>
      {children}
    </section>
  );
}

function TickItem({ children }: { children: ReactNode }) {
  return (
    <li className="flex items-baseline gap-[0.6em]">
      <span
        aria-hidden
        className="relative top-[0.1em] inline-block size-[0.9em] shrink-0 border border-ink"
      />
      <span>{children}</span>
    </li>
  );
}

/** A web address as people type it. */
function shortAddress(url: string): string {
  return url.replace(/^https:\/\/(?:www\.)?|\/$/g, '');
}

function OutageStepText({ step, isOnly }: { step: OutageStep; isOnly: boolean }) {
  const { name, isLikely, ifItStops, isRecognized, statusUrl } = step;
  const whoToAsk = isRecognized ? 'Check its support page.' : 'Ask whoever runs it.';
  // A name can be a phrase, such as "A web host we do not recognize".
  const subject = isOnly ? 'it' : name.replace(/^A /, 'a ');
  return (
    <p className="mt-[0.15em]">
      <strong>
        If {subject} is down{isLikely && ' (it appears to run your email)'}:
      </strong>{' '}
      {ifItStops}{' '}
      {statusUrl ? (
        <>
          Check{' '}
          <a href={statusUrl} target="_blank" rel="noreferrer" className="text-navy underline">
            {shortAddress(statusUrl)}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
          .
        </>
      ) : (
        whoToAsk
      )}
    </p>
  );
}

function ExpiryNote({ expiry }: Pick<ContinuityBrief, 'expiry'>) {
  if (!expiry) return null;
  return (
    <>
      <strong>{expiry.outcome === 'known' ? 'Registered until:' : 'Renewal date:'}</strong>{' '}
      {expiry.outcome === 'known' ? (
        `${formatDate(expiry.expiresAt, { timeZone: 'UTC' })}.`
      ) : (
        <span className="inline-block w-[8em] border-b border-control" />
      )}
    </>
  );
}

function OutageNote({ date, summary, sourceName, sourceUrl }: OutageReference) {
  return (
    <p className="mt-[0.25em] border-l-2 border-control pl-[0.6em]">
      <strong>It has happened: {formatDate(date, { timeZone: 'UTC' })}.</strong> {summary}{' '}
      <a href={sourceUrl} target="_blank" rel="noreferrer" className="text-navy underline">
        {sourceName}
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
    </p>
  );
}

function AdvisorLine({ name, title, phone, email, city }: Advisor) {
  const parts = [name, title, phone, email, city].map((part) => part.trim()).filter(Boolean);
  if (parts.length === 0) return null;
  return (
    <p className="mt-[0.5em] border-t border-navy pt-[0.4em] font-bold text-navy [overflow-wrap:anywhere]">
      Your advisor: {parts.join(', ')}
    </p>
  );
}

interface SheetProps {
  brief: ContinuityBrief;
  advisor: Advisor;
  isExample: boolean;
  /**
   * For the paper copy: 0 to SMALLEST picks the type size. Each step past SMALLEST leaves one more of
   * the least severe items off the paper. Leave out on screen.
   */
  fit?: number;
}

/** How many items can be left off the paper. */
function droppableCount({ flags, exposures }: ContinuityBrief): number {
  return flags.length + exposures.length;
}

/** Leaves items off, least severe first: minor flags, then exposures, then the other flags. */
function leaveOff({ flags, exposures }: ContinuityBrief, count: number) {
  const minorFlags = flags.filter(({ severity }) => severity === 'low' || severity === 'info');
  const minorOff = Math.min(count, minorFlags.length);
  const exposuresOff = Math.min(count - minorOff, exposures.length);
  const majorOff = count - minorOff - exposuresOff;
  return {
    // Flags are sorted with the most severe first.
    flags: flags.slice(0, flags.length - minorOff - majorOff),
    exposures: exposures.slice(0, exposures.length - exposuresOff),
    offLabel: majorOff > 0 ? 'more' : 'smaller',
  };
}

function Sheet({ brief, advisor, isExample, fit }: SheetProps) {
  const { dependencies, outageSteps, recoveryTargets, topActions } = brief;
  const isPaper = fit !== undefined;
  const isTight = isPaper && fit >= SMALLEST;
  const dropped = isPaper ? Math.max(0, fit - SMALLEST) : 0;
  const { flags, exposures, offLabel } = leaveOff(brief, dropped);
  const business = brief.companyName ?? brief.domain;
  const sizing = isPaper
    ? PAPER_STYLES[Math.min(fit, SMALLEST)]
    : 'rounded border border-line text-[0.9375rem] leading-snug';
  // Paper is measured on screen at any window width, so its layout cannot depend on that width.
  const columns = isPaper ? 'grid-cols-[6.5em_1fr_9.5em]' : 'sm:grid-cols-[6.5em_1fr_9.5em]';
  const maxSteps = !isPaper ? undefined : dropped > 0 ? 1 : MAX_PAPER_STEPS;
  const recoveryTimes = [...new Set(recoveryTargets.map(({ suggestedRto }) => suggestedRto))];
  const fixRow = isPaper
    ? 'flex items-baseline gap-[0.7em]'
    : 'flex flex-col items-start gap-[0.25em] sm:flex-row sm:items-baseline sm:gap-[0.7em]';
  const badgeWidth = isPaper ? 'w-[8.6em] px-[0.3em]' : 'px-[0.6em] sm:w-[8.6em] sm:px-[0.3em]';
  const hasBrief = brief.status !== 'not_found' && brief.status !== 'unavailable';

  return (
    <article
      aria-label={`Continuity brief for ${business}`}
      className={`brief-sheet bg-white [overflow-wrap:anywhere] ${sizing}`}
    >
      <header className="bg-navy px-[1.4em] pb-[0.7em] pt-[0.8em] text-white">
        <div className="flex flex-wrap items-baseline justify-between gap-x-[2em]">
          <h2 className={`font-extrabold leading-none ${isTight ? 'text-[1.6em]' : 'text-[2.1em]'}`}>
            {business}
          </h2>
          <p>{dateLine(brief, isExample)}</p>
        </div>
        {brief.companyName && brief.domain && <p className="mt-[0.2em]">{brief.domain}</p>}
        <p className="mt-[0.5em] text-[1.15em] font-semibold leading-snug">{brief.headline}</p>
        <p className="mt-[0.5em]">
          <strong className="mr-[0.6em] inline-block rounded-sm bg-white px-[0.6em] pt-[0.2em] text-navy-dark">
            Exposure: {EXPOSURE_LABELS[brief.exposureLevel]}
          </strong>
          {exposureNote(brief)}
        </p>
      </header>

      {topActions.length > 0 && (
        <div className="border-b border-line bg-navy-pale px-[1.4em] py-[0.6em]">
          <h3 className="text-[1.2em] font-extrabold leading-tight text-navy">Do these first</h3>
          <ol className="mt-[0.2em] list-decimal pl-[1.4em]">
            {topActions.map((action) => (
              <li key={action}>{action}</li>
            ))}
          </ol>
        </div>
      )}

      <div className={`px-[1.4em] ${isPaper ? '' : 'pb-[1.2em]'}`}>
        {dependencies.length > 0 && (
          <Section title="What you depend on, and what to do if it is down">
            {BACKBONE.map(({ title, categories }) => {
              const here = dependencies.filter(({ category }) => categories.includes(category));
              const steps = outageSteps.filter(({ category }) => categories.includes(category));
              return (
                <div
                  key={title}
                  className={`grid gap-x-[1em] gap-y-[0.15em] border-b border-line py-[0.35em] ${columns}`}
                >
                  <h4 className="font-extrabold">{title}</h4>
                  <div>
                    <p>
                      {here.length === 0 && `${EMPTY_COLUMN[brief.status] ?? ''} `}
                      {Object.entries(EVIDENCE_HEADINGS).map(([strength, heading]) => {
                        const group = here.filter((vendor) => vendor.strength === strength);
                        if (group.length === 0) return null;
                        return (
                          <Fragment key={strength}>
                            <strong>{heading}:</strong> {group.map(({ name }) => name).join(', ')}.{' '}
                          </Fragment>
                        );
                      })}
                      {title === DOMAIN_HOST && <ExpiryNote expiry={brief.expiry} />}
                    </p>
                    {steps.slice(0, maxSteps).map((step) => (
                      <OutageStepText
                        key={step.vendorId}
                        step={step}
                        isOnly={here.length === 1}
                      />
                    ))}
                  </div>
                  <p>
                    Who has the login?
                    <span className="block h-[1.4em] border-b border-control" />
                  </p>
                </div>
              );
            })}
            <p className="mt-[0.6em] flex items-end gap-[0.4em]">
              <strong>Who to call first</strong>
              <span className="min-w-[3em] flex-1 border-b border-control" />
              Phone
              <span className="min-w-[3em] flex-1 border-b border-control" />
            </p>
          </Section>
        )}

        {exposures.length > 0 && (
          <Section title="Where one failure stops several things">
            <ul className="mt-[0.3em] space-y-[0.35em]">
              {exposures.map(({ id, title, detail, workaround, outages }) => (
                <li key={id}>
                  <strong>{title}.</strong> {detail}
                  {!isTight && !topActions.includes(workaround) && <> {workaround}</>}
                  {outages.slice(0, isPaper ? 1 : undefined).map((outage) => (
                    <OutageNote key={outage.date} {...outage} />
                  ))}
                </li>
              ))}
            </ul>
          </Section>
        )}

        {flags.length > 0 && (
          <Section title="What to fix">
            <ul className="mt-[0.3em] space-y-[0.3em]">
              {flags.map(({ code, severity, title, detail, action }) => (
                <li key={code} className={fixRow}>
                  <span
                    className={`shrink-0 rounded-sm border pt-[0.2em] text-center font-bold leading-none ${badgeWidth} ${SEVERITY_STYLES[severity]}`}
                  >
                    {SEVERITY_LABELS[severity]}
                  </span>
                  <span>
                    <strong>{title}.</strong> {detail}
                    {!topActions.includes(action) && <> {action}</>}
                  </span>
                </li>
              ))}
            </ul>
          </Section>
        )}
        {dropped > 0 && (
          <p className="mt-[0.3em] font-bold">
            {dropped} {offLabel} {dropped === 1 ? 'item is' : 'items are'} on screen.
          </p>
        )}

        {hasBrief && (
          <Section title="Backups and readiness">
            <p className="mt-[0.3em]">
              Cloud vendors keep the service running, but looking after your data is largely your job,
              so keep your own backup. Microsoft: “For all cloud deployment types, you own your data and
              identities.”{' '}
              <a
                href={BACKUP_SOURCE_URL}
                target="_blank"
                rel="noreferrer"
                className="text-navy underline"
              >
                (Shared responsibility in the cloud, learn.microsoft.com)
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
              .
            </p>
            <ul
              className={`mt-[0.4em] ${isPaper ? 'flex flex-wrap gap-x-[1.5em] gap-y-[0.25em]' : 'space-y-[0.25em]'}`}
            >
              <TickItem>Emergency admin access that works without the normal sign-in.</TickItem>
              <TickItem>An independent backup of cloud data.</TickItem>
              <TickItem>
                A target recovery time: <span className="inline-block w-[5em] border-b border-ink" />{' '}
                hours.
              </TickItem>
            </ul>
            {recoveryTargets.length > 0 && (
              <p className="mt-[0.3em]">
                <strong>Recovery times to start from:</strong>{' '}
                {recoveryTimes
                  .map((time) => {
                    const areas = recoveryTargets.filter(({ suggestedRto }) => suggestedRto === time);
                    return `${areas.map(({ area }) => area).join('; ')}: within ${time}.`;
                  })
                  .join(' ')}
              </p>
            )}
          </Section>
        )}

        <footer className="mt-[0.7em] border-t border-line pt-[0.4em] text-muted">
          {brief.limitations.join(' ')}
          <AdvisorLine {...advisor} />
        </footer>
      </div>
    </article>
  );
}

interface PrintableBriefProps {
  brief: ContinuityBrief;
  advisor: Advisor;
  isExample?: boolean;
  /** The printed copy measures itself and tightens until it fits one page. */
  isPaper?: boolean;
}

function PaperCopy(props: Omit<SheetProps, 'fit'>) {
  const ref = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState(0);
  const [fontLoads, setFontLoads] = useState(0);
  const limit = SMALLEST + droppableCount(props.brief);

  // Text measured before its font arrives has the wrong height, so start again after each load.
  // Letters outside basic Latin come in font files of their own, which can arrive much later.
  useLayoutEffect(() => {
    const measureAgain = () => {
      setFit(0);
      setFontLoads((count) => count + 1);
    };
    document.fonts.addEventListener('loadingdone', measureAgain);
    return () => document.fonts.removeEventListener('loadingdone', measureAgain);
  }, []);

  // Runs before the browser paints, and again after each step until the brief fits.
  useLayoutEffect(() => {
    const height = ref.current?.offsetHeight ?? 0;
    if (height > PAGE_HEIGHT_PX && fit < limit) setFit(fit + 1);
  }, [fit, limit, fontLoads]);

  return (
    <div ref={ref} className="paper-page">
      <Sheet {...props} fit={fit} />
    </div>
  );
}

/** One company's brief, on screen or on paper. */
export function PrintableBrief({ isExample = false, isPaper = false, ...props }: PrintableBriefProps) {
  if (!isPaper) return <Sheet {...props} isExample={isExample} />;
  // A changed brief or footer is measured again from the most comfortable size.
  const measureKey = JSON.stringify([props.brief, props.advisor]);
  return <PaperCopy key={measureKey} {...props} isExample={isExample} />;
}
