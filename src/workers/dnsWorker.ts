import type {
  DnsLookup,
  DnsRecordType,
  DohResolver,
  DomainScanResult,
  DohResponse,
  DomainExpiry,
  DomainLookups,
  LookupKey,
  RejectedInput,
  ScanCounts,
  ScanTarget,
  StartScanCommand,
  WorkerCommand,
  WorkerMessage,
} from '../types/scanner';
import { registryUrl } from '../data/registries';

// The shared tsconfig includes the DOM library, which types `self` as a Window.
declare const self: DedicatedWorkerGlobalScope;

const MAX_CONCURRENT_REQUESTS = 2;
const MIN_REQUEST_GAP_MS = 350;
const MAX_REQUEST_GAP_MS = 450;
const REQUEST_TIMEOUT_MS = 6000;
const FALLBACK_BACKOFF_MS = 3000;

const RESOLVER_URLS: Record<DohResolver, string> = {
  cloudflare: 'https://cloudflare-dns.com/dns-query',
  google: 'https://dns.google/resolve',
};

const RESOLVER_NAMES: Record<DohResolver, string> = {
  cloudflare: 'Cloudflare DNS',
  google: 'Google DNS',
};

const RECORD_TYPE_NUMBERS: Record<DnsRecordType, number> = { A: 1, NS: 2, MX: 15, TXT: 16 };
const CNAME_TYPE_NUMBER = 5;

const DNS_NOERROR = 0;
const DNS_NXDOMAIN = 3;

const LOOKUPS: readonly { key: LookupKey; recordType: DnsRecordType; prefix: string }[] = [
  { key: 'mx', recordType: 'MX', prefix: '' },
  { key: 'ns', recordType: 'NS', prefix: '' },
  { key: 'txt', recordType: 'TXT', prefix: '' },
  { key: 'dmarc', recordType: 'TXT', prefix: '_dmarc.' },
  { key: 'web', recordType: 'A', prefix: 'www.' },
];

/* ------------------------------------------------------------------ */
/* Input: pasted text to a list of root domains                        */
/* ------------------------------------------------------------------ */

/** Under a two-letter country code these are registry suffixes, as in "co.uk" and "com.au". */
const COUNTRY_SECOND_LEVELS = new Set(['co', 'com', 'net', 'org', 'edu', 'gov', 'ac', 'mil']);

/**
 * Other two-part suffixes a small business is likely to use. This is a short list, not the full
 * Public Suffix List, so a rare suffix can resolve to the wrong root domain.
 */
const OTHER_TWO_PART_SUFFIXES = new Set([
  'ltd.uk', 'plc.uk', 'me.uk', 'nhs.uk', 'sch.uk',
  'id.au', 'asn.au',
  'geek.nz', 'gen.nz', 'kiwi.nz', 'maori.nz', 'iwi.nz', 'school.nz', 'govt.nz',
  'on.ca', 'bc.ca', 'ab.ca', 'qc.ca', 'mb.ca', 'sk.ca', 'ns.ca', 'nb.ca', 'nl.ca', 'pe.ca',
  'or.jp', 'ne.jp', 'go.jp', 'gr.jp',
  'or.kr', 're.kr', 'go.kr', 'pe.kr',
  'firm.in', 'gen.in', 'ind.in', 'res.in', 'nic.in',
  'adv.br', 'eco.br', 'eng.br', 'ind.br', 'med.br', 'art.br',
  'gob.mx', 'gob.ar', 'gob.es', 'nom.es',
  'web.za', 'law.za', 'nom.za',
  'or.at', 'gv.at', 'asso.fr', 'gouv.fr',
  'in.th', 'or.th', 'go.th',
  'or.id', 'web.id', 'my.id', 'biz.id', 'go.id',
  'gen.tr', 'bel.tr', 'idv.tw', 'idv.hk', 'per.sg',
]);

const SHARED_EMAIL_DOMAINS = new Set([
  'gmail.com', 'googlemail.com', 'outlook.com', 'hotmail.com', 'live.com', 'msn.com',
  'yahoo.com', 'ymail.com', 'rocketmail.com', 'aol.com', 'icloud.com', 'me.com', 'mac.com',
  'proton.me', 'protonmail.com', 'pm.me', 'gmx.com', 'gmx.net', 'mail.com',
  'comcast.net', 'att.net', 'sbcglobal.net', 'bellsouth.net', 'verizon.net', 'cox.net',
  'charter.net', 'earthlink.net', 'btinternet.com', 'hotmail.co.uk', 'yahoo.co.uk',
]);

/** Customers get a subdomain here, so scanning the root would describe the platform. */
const SHARED_WEBSITE_HOSTS = new Set([
  'myshopify.com', 'wixsite.com', 'squarespace.com', 'webflow.io', 'wordpress.com', 'weebly.com',
  'godaddysites.com', 'square.site', 'business.site', 'blogspot.com', 'github.io', 'pages.dev',
  'workers.dev', 'netlify.app', 'vercel.app', 'herokuapp.com', 'web.app', 'firebaseapp.com',
  'azurewebsites.net', 'onmicrosoft.com', 'sharepoint.com', 'google.com',
]);

/** Customers get a page here, so "facebook.com/acme" says nothing about Acme's own domain. */
const PROFILE_PAGE_HOSTS = new Set([
  'facebook.com', 'instagram.com', 'linkedin.com', 'x.com', 'twitter.com', 'tiktok.com',
  'youtube.com', 'yelp.com', 'etsy.com', 'linktr.ee', 'google.com', 'goo.gl', 'g.page', 'g.co',
  'fb.com', 'fb.me', 'youtu.be', 'threads.net', 'threads.com', 'pinterest.com', 'nextdoor.com',
  'bbb.org', 'calendly.com', 'apple.com', 'tripadvisor.com', 'angi.com', 'thumbtack.com',
  'zillow.com',
]);

interface ParsedHost {
  host: string;
  hasPath: boolean;
}

/** A shared address, such as a Gmail one, is never a company's own domain. */
type RootDomainResult = { domain: string } | { reason: string; isShared?: true };

interface ParsedInput {
  targets: ScanTarget[];
  rejected: RejectedInput[];
  duplicatesRemoved: number;
}

/** Splits on commas, semicolons and tabs, but not inside a "quoted" spreadsheet cell. */
function splitCells(line: string): string[] {
  const cells: string[] = [];
  for (const match of line.matchAll(/ *"((?:[^"]|"")*)" *(?=[,;\t]|$)|[^,;\t]+/g)) {
    const cell = (match[1]?.replaceAll('""', '"') ?? match[0]).trim();
    if (cell) cells.push(cell);
  }
  return cells;
}

/** Reads a host name out of one domain, URL or email address. Returns null for anything else. */
function parseHost(word: string): ParsedHost | null {
  // Drop brackets, quotes and punctuation around the address, as in "(acme.com)".
  const text = word.replace(/^[(\[{<"']+|[)\]}>"'.,:;!|]+$/g, '').replace(/^mailto:/i, '');
  const hasScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(text);
  const email = hasScheme ? null : /^[^@]+@([^@?]+)/.exec(text);
  const address = email?.[1] ?? text;
  if (!address || /\s/.test(address)) return null;

  let url: URL;
  try {
    // URL also converts international names to the punycode form that DNS uses.
    url = new URL(hasScheme ? address.replace(/^[^:]+/, 'http') : `http://${address}`);
  } catch {
    return null;
  }

  const host = url.hostname.toLowerCase().replace(/\.+$/, '');
  const labels = host.split('.');
  const topLevel = labels.at(-1) ?? '';
  const isValid =
    host.length <= 253 &&
    labels.length >= 2 &&
    /^(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})$/.test(topLevel) &&
    labels.every((label) => /^[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?$/.test(label));

  return isValid ? { host, hasPath: url.pathname.length > 1 } : null;
}

function toRootDomain({ host, hasPath }: ParsedHost): RootDomainResult {
  const labels = host.split('.');
  const lastTwo = labels.slice(-2).join('.');
  const [secondLevel = '', topLevel = ''] = labels.slice(-2);
  const hasTwoPartSuffix =
    OTHER_TWO_PART_SUFFIXES.has(lastTwo) ||
    (topLevel.length === 2 && COUNTRY_SECOND_LEVELS.has(secondLevel));

  const labelsNeeded = hasTwoPartSuffix ? 3 : 2;
  if (labels.length < labelsNeeded) {
    return { reason: `${host} is a public suffix, not a company's domain.` };
  }

  const domain = labels.slice(-labelsNeeded).join('.');
  if (domain.includes('_')) {
    return { reason: `${domain} is not a valid domain name.` };
  }
  if (SHARED_EMAIL_DOMAINS.has(domain)) {
    return {
      reason: `${domain} is a shared email service. Enter the company's own domain.`,
      isShared: true,
    };
  }
  if (SHARED_WEBSITE_HOSTS.has(domain) && host !== domain && host !== `www.${domain}`) {
    return {
      reason: `${host} is an address on a shared platform. Enter the company's own domain.`,
      isShared: true,
    };
  }
  if (PROFILE_PAGE_HOSTS.has(domain) && hasPath) {
    return {
      reason: `This is a page on ${domain}. Enter the company's own domain.`,
      isShared: true,
    };
  }
  return { domain };
}

/** Labels that come before an address and are not a company name, as in "Website: acme.com". */
const FIELD_LABELS = /^(?:web ?site|web|site|url|domain|e-?mail)$/i;

/** Longer text is not a name, and would push the brief onto a second page. */
const MAX_NAME_LENGTH = 80;

/** Removes the separators left around a name once the address is taken out: "Acme -" to "Acme". */
function tidyName(name: string): string {
  const tidied = name.replace(/^[\s\-–—|:/•*·]+|[\s\-–—|:/•*·]+$/g, '');
  return FIELD_LABELS.test(tidied) ? '' : tidied;
}

function shorten(name: string): string {
  const letters = [...name];
  if (letters.length <= MAX_NAME_LENGTH) return name;
  return `${letters.slice(0, MAX_NAME_LENGTH - 1).join('').trimEnd()}…`;
}

/**
 * Turns one line into hosts and a company name. Anything written like an address (lower case, a URL
 * or an email) is a host. A capitalized one, such as "Booking.com", is a company name when the line
 * also has an address, and otherwise the last one is the host.
 */
function parseLine(line: string): { hosts: ParsedHost[]; companyName: string | null } {
  const text = line
    .replace(/^\s*(?:[-–—•*·]+|\d+[.)])\s+/, '') // List markers: "- " and "1. "
    .replace(/\[([^\]]*)\]\(([^)\s]+)\)/g, '$1 $2') // Markdown links: [Acme](https://example.com)
    .replace(/(?:"[^"]*"\s*|[^,;\t<>]*)<([^<>\s]+@[^<>\s]+)>/g, '$1'); // Jane Doe <jane@example.com>

  const cells = splitCells(text).map((cell) =>
    cell.split(/\s+/).map((word) => ({ word, host: parseHost(word) })),
  );
  const candidates = cells.flat().filter(({ host }) => host !== null);
  const addresses = candidates.filter(
    ({ word }) => word === word.toLowerCase() || /@|:\/\//.test(word),
  );
  const chosen = new Set(addresses.length > 0 ? addresses : candidates.slice(-1));

  const names = cells.map((words) =>
    tidyName(
      words
        .filter((word) => !chosen.has(word))
        .map(({ word }) => word)
        .join(' '),
    ),
  );
  const hosts = [...chosen].map(({ host }) => host).filter((host) => host !== null);
  // A cell with no letters is a phone number or a row number, unless the domain has it too: "1881, 1881.com".
  const hostNumbers = hosts.flatMap(({ host }) => host.replaceAll('-', '').split(/\D+/));
  const nameParts = names.filter((name) => {
    const digits = name.replace(/\D/g, '');
    return /\p{L}/u.test(name) || (digits !== '' && hostNumbers.includes(digits));
  });
  return { hosts, companyName: shorten(nameParts.join(', ')) || null };
}

/** Column titles, as in "Company, Domain". */
const COLUMN_TITLE =
  /^(?:(?:company|business|client|customer|contact|account)(?: name)?|name|domain(?: name)?|web ?site|web|site|url|e-?mail(?: address)?|phone(?: number)?|address|city)$/i;

function isHeaderRow(line: string): boolean {
  const cells = splitCells(line);
  return cells.length > 1 && cells.every((cell) => COLUMN_TITLE.test(cell));
}

function parseInput(input: string): ParsedInput {
  const targets = new Map<string, ScanTarget>();
  const rejected: RejectedInput[] = [];
  let duplicatesRemoved = 0;

  const lines = input
    .split(/\r\n|\r|\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  // A pasted spreadsheet often starts with its column titles.
  if (lines.length > 1 && isHeaderRow(lines[0] ?? '')) lines.shift();

  for (const line of lines) {
    const { hosts, companyName } = parseLine(line);
    if (hosts.length === 0) {
      rejected.push({ input: line, reason: 'No domain, web address or email address found.' });
      continue;
    }

    const roots = hosts.map(toRootDomain);
    const ownDomains = new Set(roots.flatMap((root) => ('domain' in root ? [root.domain] : [])));
    // Only a named line with one domain is surely one company. Otherwise the shared address may be another's.
    const isOneCompany = companyName !== null && ownDomains.size === 1;
    for (const root of roots) {
      if ('reason' in root) {
        // The company is scanned by its own domain, so its Gmail address or Facebook page is no loss.
        if (!(root.isShared && isOneCompany)) rejected.push({ input: line, reason: root.reason });
        continue;
      }
      const existing = targets.get(root.domain);
      if (existing) {
        duplicatesRemoved += 1;
        existing.companyName ??= companyName;
      } else {
        targets.set(root.domain, { domain: root.domain, companyName });
      }
    }
  }

  return { targets: [...targets.values()], rejected, duplicatesRemoved };
}

/* ------------------------------------------------------------------ */
/* Cancellation and pacing                                             */
/* ------------------------------------------------------------------ */

class ScanCancelledError extends Error {}

class ResolverError extends Error {
  readonly canFallBack: boolean;
  /** The HTTP status, if the server answered. */
  readonly status: number | null;

  constructor(message: string, canFallBack: boolean, status: number | null = null) {
    super(message);
    this.canFallBack = canFallBack;
    this.status = status;
  }
}

function throwIfCancelled(signal: AbortSignal): void {
  if (signal.aborted) throw new ScanCancelledError();
}

/** Waits, but rejects as soon as the scan is cancelled. */
function sleep(milliseconds: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new ScanCancelledError());
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(new ScanCancelledError());
    };
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, milliseconds);
    signal.addEventListener('abort', onAbort, { once: true });
  });
}

// Shared by every scan, so cancelling and restarting cannot exceed the rate limit.
let lastRequestAt = Number.NEGATIVE_INFINITY;
let requestQueue: Promise<void> = Promise.resolve();

/** Resolves when the next request may start: one at a time, 350-450 ms after the last one. */
function waitForTurn(signal: AbortSignal): Promise<void> {
  const turn = requestQueue.then(async () => {
    throwIfCancelled(signal);
    const gap = MIN_REQUEST_GAP_MS + Math.random() * (MAX_REQUEST_GAP_MS - MIN_REQUEST_GAP_MS);
    const startAt = lastRequestAt + gap;
    // A timer can fire slightly early, so check the clock again after each wait.
    for (let wait = startAt - performance.now(); wait > 0; wait = startAt - performance.now()) {
      await sleep(Math.ceil(wait), signal);
    }
    lastRequestAt = performance.now();
  });
  requestQueue = turn.catch(() => undefined);
  return turn;
}

/* ------------------------------------------------------------------ */
/* Requests                                                            */
/* ------------------------------------------------------------------ */

function isDohResponse(value: unknown): value is DohResponse {
  if (typeof value !== 'object' || value === null) return false;
  const { Status, Answer } = value as Partial<Record<keyof DohResponse, unknown>>;
  return typeof Status === 'number' && (Answer === undefined || Array.isArray(Answer));
}

/** Sends one paced request for JSON. The timeout covers both the headers and the body. */
async function requestJson(
  url: string,
  serverName: string,
  accept: string,
  signal: AbortSignal,
): Promise<unknown> {
  await waitForTurn(signal);
  throwIfCancelled(signal);

  const controller = new AbortController();
  const onCancel = () => controller.abort();
  signal.addEventListener('abort', onCancel, { once: true });
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, REQUEST_TIMEOUT_MS);

  try {
    const request = fetch(url, {
      headers: { Accept: accept },
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
      signal: controller.signal,
    });
    // The browser can stall just before the request, so measure the next gap from here.
    lastRequestAt = performance.now();
    const response = await request;
    if (!response.ok) {
      const canFallBack = response.status === 429 || response.status >= 500;
      throw new ResolverError(
        `${serverName} returned HTTP ${response.status}`,
        canFallBack,
        response.status,
      );
    }
    return await response.json();
  } catch (error) {
    throwIfCancelled(signal);
    if (error instanceof ResolverError) throw error;
    if (timedOut) throw new ResolverError(`${serverName} did not answer in time`, true);
    // A network failure or a body that is not JSON, e.g. from a firewall or Wi-Fi login page.
    throw new ResolverError(`${serverName} could not be reached`, true);
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', onCancel);
  }
}

async function requestDns(
  resolver: DohResolver,
  name: string,
  recordType: DnsRecordType,
  signal: AbortSignal,
): Promise<DohResponse> {
  const resolverName = RESOLVER_NAMES[resolver];
  const query = new URLSearchParams({ name, type: recordType });
  const url = `${RESOLVER_URLS[resolver]}?${query}`;
  const body = await requestJson(url, resolverName, 'application/dns-json', signal);
  if (!isDohResponse(body)) {
    throw new ResolverError(`${resolverName} sent an unreadable answer`, true);
  }
  return body;
}

/**
 * Cloudflare sends TXT data as one or more quoted strings, and Google sends it unquoted.
 * Quoted strings are joined with nothing between them, as the DNS standards require.
 */
function decodeTxt(data: string): string {
  if (!/^".*"$/s.test(data)) return data;
  const joined = [...data.matchAll(/"((?:[^"\\]|\\.)*)"/gs)].map((match) => match[1]).join('');
  return joined.replace(/\\(\d{3}|.)/gs, (_, escaped: string) =>
    escaped.length === 3 ? String.fromCharCode(Number(escaped)) : escaped,
  );
}

function normalizeRecord(recordType: DnsRecordType, data: string): string {
  if (recordType === 'TXT') return decodeTxt(data);
  const record = data.trim().toLowerCase().replace(/\s+/g, ' ');
  // Keep the null MX "0 ." as it is: it means "this domain accepts no email".
  return record.endsWith(' .') ? record : record.replace(/\.$/, '');
}

async function lookUpName(
  queryName: string,
  { key, recordType }: (typeof LOOKUPS)[number],
  signal: AbortSignal,
): Promise<DnsLookup> {
  const base = { key, recordType, queryName };

  let resolver: DohResolver = 'cloudflare';
  let response: DohResponse;
  try {
    try {
      response = await requestDns(resolver, base.queryName, recordType, signal);
    } catch (error) {
      if (!(error instanceof ResolverError) || !error.canFallBack) throw error;
      await sleep(FALLBACK_BACKOFF_MS, signal);
      resolver = 'google';
      response = await requestDns(resolver, base.queryName, recordType, signal);
    }
  } catch (error) {
    if (!(error instanceof ResolverError)) throw error;
    return { ...base, outcome: 'failed', reason: `${error.message}.` };
  }

  if (response.Status === DNS_NXDOMAIN) return { ...base, outcome: 'nxdomain', resolver };
  if (response.Status !== DNS_NOERROR) {
    const reason = `The domain's DNS servers gave an error (DNS code ${response.Status}).`;
    return { ...base, outcome: 'failed', reason };
  }

  // Answers can also hold the CNAME records that led to the result. Only a website's are of use:
  // they often name its host.
  const wanted = [RECORD_TYPE_NUMBERS[recordType], ...(key === 'web' ? [CNAME_TYPE_NUMBER] : [])];
  const answers = response.Answer ?? [];
  // A CNAME that leads to no address is not a website.
  const hasResult = answers.some((answer) => answer.type === RECORD_TYPE_NUMBERS[recordType]);
  const records = (hasResult ? answers : [])
    .filter((answer) => wanted.includes(answer.type))
    .map((answer) => normalizeRecord(recordType, answer.data));

  return records.length > 0
    ? { ...base, outcome: 'answered', resolver, records }
    : { ...base, outcome: 'empty', resolver };
}

async function lookUp(
  domain: string,
  lookup: (typeof LOOKUPS)[number],
  signal: AbortSignal,
): Promise<DnsLookup> {
  const result = await lookUpName(`${lookup.prefix}${domain}`, lookup, signal);
  const hasNone = result.outcome === 'empty' || result.outcome === 'nxdomain';
  // Some websites have no "www" address.
  return lookup.key === 'web' && hasNone ? lookUpName(domain, lookup, signal) : result;
}

/**
 * In these states the date says nothing about the owner. When a .com is not renewed, the registry
 * moves its date on a year by itself, and takes the name back later if nobody pays.
 */
const UNSETTLED_STATES = ['auto renew period', 'redemption period', 'pending delete'];

function readExpiry(body: unknown): string | null {
  const { events, status } = (body ?? {}) as { events?: unknown; status?: unknown };
  if (!Array.isArray(events)) return null;
  if (Array.isArray(status) && UNSETTLED_STATES.some((state) => status.includes(state))) return null;
  for (const event of events as ({ eventAction?: unknown; eventDate?: unknown } | null)[]) {
    if (event?.eventAction !== 'expiration' || typeof event.eventDate !== 'string') continue;
    const time = Date.parse(event.eventDate);
    if (!Number.isNaN(time)) return new Date(time).toISOString();
  }
  return null;
}

async function lookUpExpiry(url: string, signal: AbortSignal): Promise<DomainExpiry> {
  try {
    const body = await requestJson(url, 'The registry', 'application/rdap+json', signal);
    const expiresAt = readExpiry(body);
    return expiresAt ? { outcome: 'known', expiresAt } : { outcome: 'not_published' };
  } catch (error) {
    if (!(error instanceof ResolverError)) throw error;
    // The registry answered that it does not list this name, as for some school and health domains.
    return { outcome: error.status === 404 ? 'not_published' : 'failed' };
  }
}

/* ------------------------------------------------------------------ */
/* Scan                                                                */
/* ------------------------------------------------------------------ */

/** One request to make, or two if the first has to be repeated elsewhere. */
type Job = { target: ScanTarget; lookup: (typeof LOOKUPS)[number] | { key: 'expiry'; url: string } };

function jobsFor(target: ScanTarget): Job[] {
  const url = registryUrl(target.domain);
  return [
    ...LOOKUPS.map((lookup) => ({ target, lookup })),
    ...(url ? [{ target, lookup: { key: 'expiry' as const, url } }] : []),
  ];
}

interface ActiveScan {
  scanId: string;
  controller: AbortController;
  counts: ScanCounts;
  parsed: ParsedInput;
  /** The requests for targets that have no saved result. */
  jobs: Job[];
  saved: DomainScanResult[];
}

let activeScan: ActiveScan | null = null;

function post(message: WorkerMessage): void {
  self.postMessage(message);
}

async function runScan(scan: ActiveScan): Promise<void> {
  const { scanId, counts, jobs, parsed } = scan;
  const { signal } = scan.controller;
  const finished = new Map<string, Partial<DomainLookups> & { expiry?: DomainExpiry }>();
  let nextJob = 0;

  for (const result of scan.saved) {
    post({ type: 'DOMAIN_COMPLETE', scanId, result, isSaved: true });
  }
  post({ type: 'SCAN_PROGRESS', scanId, ...counts, currentDomain: null });

  // Each runner has at most one request open, so the number of runners is the concurrency cap.
  const runner = async () => {
    for (let job = jobs[nextJob++]; job; job = jobs[nextJob++]) {
      const { target, lookup } = job;
      const result =
        lookup.key === 'expiry'
          ? await lookUpExpiry(lookup.url, signal)
          : await lookUp(target.domain, lookup, signal);
      throwIfCancelled(signal);

      const answers = { ...finished.get(target.domain), [lookup.key]: result };
      finished.set(target.domain, answers);
      counts.completedQueries += 1;

      const { mx, ns, txt, dmarc, web } = answers;
      const expiry: DomainExpiry | undefined =
        answers.expiry ?? (registryUrl(target.domain) ? undefined : { outcome: 'not_published' });
      if (mx && ns && txt && dmarc && web && expiry) {
        counts.completedDomains += 1;
        finished.delete(target.domain);
        post({
          type: 'DOMAIN_COMPLETE',
          scanId,
          result: {
            ...target,
            scannedAt: new Date().toISOString(),
            lookups: { mx, ns, txt, dmarc, web },
            expiry,
          },
          isSaved: false,
        });
      }
      post({ type: 'SCAN_PROGRESS', scanId, ...counts, currentDomain: target.domain });
    }
  };

  await Promise.all(Array.from({ length: MAX_CONCURRENT_REQUESTS }, runner));

  activeScan = null;
  const { duplicatesRemoved, rejected } = parsed;
  post({ type: 'SCAN_FINISHED', scanId, ...counts, duplicatesRemoved, rejected });
}

function cancelActiveScan(): void {
  if (!activeScan) return;
  const { scanId, controller, counts, parsed } = activeScan;
  activeScan = null;
  controller.abort();
  const { duplicatesRemoved, rejected } = parsed;
  post({ type: 'SCAN_CANCELLED', scanId, ...counts, duplicatesRemoved, rejected });
}

function startScan({ scanId, input, cachedResults = [] }: StartScanCommand): void {
  cancelActiveScan();
  const parsed = parseInput(input);
  const byDomain = new Map(cachedResults.map((result) => [result.domain, result]));
  const saved: DomainScanResult[] = [];
  const jobs: Job[] = [];
  for (const target of parsed.targets) {
    const result = byDomain.get(target.domain);
    // The name comes from this list, not from the scan that was saved.
    if (result) saved.push({ ...result, ...target });
    else jobs.push(...jobsFor(target));
  }
  const scan: ActiveScan = {
    scanId,
    controller: new AbortController(),
    parsed,
    jobs,
    saved,
    counts: {
      completedDomains: saved.length,
      totalDomains: parsed.targets.length,
      completedQueries: 0,
      totalQueries: jobs.length,
    },
  };
  activeScan = scan;
  runScan(scan).catch((error: unknown) => {
    if (error instanceof ScanCancelledError) return;
    // Only a bug gets here. Stop the scan and raise it as the Worker's `error` event.
    scan.controller.abort();
    if (activeScan === scan) activeScan = null;
    self.reportError(error);
  });
}

self.addEventListener('message', (event: MessageEvent<WorkerCommand>) => {
  const command = event.data;
  switch (command.type) {
    case 'START_SCAN':
      startScan(command);
      break;
    case 'CANCEL_SCAN':
      if (activeScan?.scanId === command.scanId) cancelActiveScan();
      break;
  }
});
