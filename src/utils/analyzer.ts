import type {
  BriefStatus,
  ContinuityBrief,
  ContinuityFlag,
  ExposureLevel,
  DnsLookup,
  DomainScanResult,
  EvidenceStrength,
  LookupKey,
  OutageStep,
  RecoveryTarget,
  RiskSeverity,
  SaaSSignature,
  SignatureMatcher,
  SinglePointOfFailure,
  VendorCategory,
  VendorDependency,
} from '../types/scanner';
import {
  DNS_ROLE,
  isCloudflareAddress,
  SAAS_SIGNATURES,
  WEBSITE_STOPS,
} from '../data/signatures';

/* ------------------------------------------------------------------ */
/* Reading the records                                                 */
/* ------------------------------------------------------------------ */

interface SpfFacts {
  recordCount: number;
  /** Domains the record names, e.g. the target of "include:". */
  domains: string[];
  /** Terms that make the receiving server do another DNS lookup. SPF allows 10. */
  directLookups: number;
  /** The rule for all other senders, or null if there is none. */
  allQualifier: '+' | '-' | '~' | '?' | null;
  hasRedirect: boolean;
}

interface DomainFacts {
  mxHosts: string[];
  /** The mail servers tried first. The rest are used only when these do not answer. */
  primaryMxHosts: string[];
  isNullMx: boolean;
  nsHosts: string[];
  txtRecords: string[];
  spf: SpfFacts;
  dmarcRecords: string[];
  /** The website's addresses, and the host names that led to them. */
  webHosts: string[];
}

function recordsOf(lookup: DnsLookup): string[] {
  return lookup.outcome === 'answered' ? lookup.records : [];
}

/** True if the lookup gave a definite answer, including "there is no such record". */
function isKnown(lookup: DnsLookup): boolean {
  return lookup.outcome !== 'failed';
}

function isAtOrUnder(host: string, domain: string): boolean {
  return host === domain || host.endsWith(`.${domain}`);
}

function readSpf(txtRecords: string[]): SpfFacts {
  const records = txtRecords.filter((record) => /^v=spf1(?:\s|$)/i.test(record));
  const facts: SpfFacts = {
    recordCount: records.length,
    domains: [],
    directLookups: 0,
    allQualifier: null,
    hasRedirect: false,
  };

  for (const record of records) {
    let directLookups = 0;
    const terms = record.toLowerCase().trim().split(/\s+/).slice(1);
    // Receivers ignore "redirect" when the record also has "all".
    const hasAll = terms.some((term) => /^[+\-~?]?all$/.test(term));
    for (const term of terms) {
      const all = /^([+\-~?]?)all$/.exec(term);
      if (all) {
        facts.allQualifier = (all[1] || '+') as SpfFacts['allQualifier'];
        // Receivers ignore everything after "all".
        break;
      }
      const match = /^[+\-~?]?(include|redirect|a|mx|ptr|exists)(?:[:=]([^/]+))?(?:\/.*)?$/.exec(term);
      if (!match || (match[1] === 'redirect' && hasAll)) continue;
      directLookups += 1;
      if (match[1] === 'redirect') facts.hasRedirect = true;
      // Terms starting "-", "~" or "?" name senders that are not approved.
      if (match[2] && !/^[-~?]/.test(term)) facts.domains.push(match[2].replace(/\.$/, ''));
    }
    facts.directLookups = Math.max(facts.directLookups, directLookups);
  }
  return facts;
}

function readFacts({ lookups }: DomainScanResult): DomainFacts {
  const mxRecords = recordsOf(lookups.mx)
    .map((record) => /^(\d+) (\S+)$/.exec(record))
    .filter((match) => match !== null)
    .map((match) => ({ priority: Number(match[1]), host: match[2] ?? '' }))
    .sort((a, b) => a.priority - b.priority);
  const realMx = mxRecords.filter(({ host }) => host !== '.');
  const txtRecords = recordsOf(lookups.txt);

  return {
    mxHosts: realMx.map(({ host }) => host),
    primaryMxHosts: realMx
      .filter(({ priority }) => priority === realMx[0]?.priority)
      .map(({ host }) => host),
    isNullMx: mxRecords.length > 0 && realMx.length === 0,
    nsHosts: recordsOf(lookups.ns),
    txtRecords,
    spf: readSpf(txtRecords),
    dmarcRecords: recordsOf(lookups.dmarc).filter((record) => /^v\s*=\s*DMARC1\s*(?:;|$)/i.test(record)),
    webHosts: recordsOf(lookups.web),
  };
}

/** Words for what runs on the domain. They name only what the records show. */
interface Services {
  /** For the start of a sentence, e.g. "Your website and email". */
  subject: string;
  isNone: boolean;
  isBoth: boolean;
}

function readServices({ mxHosts, webHosts }: DomainFacts): Services {
  const found = [...(webHosts.length > 0 ? ['website'] : []), ...(mxHosts.length > 0 ? ['email'] : [])];
  return {
    subject: found.length > 0 ? `Your ${found.join(' and ')}` : 'Any website or email on this domain',
    isNone: found.length === 0,
    isBoth: found.length === 2,
  };
}

function lowerFirst(text: string): string {
  return text.charAt(0).toLowerCase() + text.slice(1);
}

function domainHostStops(facts: DomainFacts): string {
  const { subject, isNone, isBoth } = readServices(facts);
  if (isNone) return `${subject} can become unreachable.`;
  return `${subject} can become unreachable, even if the ${isBoth ? 'companies that run them are' : 'company that runs it is'} working.`;
}

function readDmarcTags(record: string): Map<string, string> {
  const tags = new Map<string, string>();
  for (const part of record.split(';')) {
    const separator = part.indexOf('=');
    if (separator === -1) continue;
    tags.set(part.slice(0, separator).trim().toLowerCase(), part.slice(separator + 1).trim());
  }
  return tags;
}

/* ------------------------------------------------------------------ */
/* Dependencies                                                        */
/* ------------------------------------------------------------------ */

const STRENGTH_ORDER: Record<EvidenceStrength, number> = {
  in_use: 0,
  reported: 0,
  authorized: 1,
  linked: 2,
};

const CATEGORY_ORDER: Record<VendorCategory, number> = {
  email_suite: 0,
  email_hosting: 1,
  email_security: 2,
  email_forwarding: 3,
  web_hosting: 4,
  dns_hosting: 5,
  email_delivery: 6,
  business_app: 7,
};

const STRENGTH_BY_SOURCE: Record<SignatureMatcher['source'], EvidenceStrength> = {
  mx: 'in_use',
  ns: 'in_use',
  web: 'in_use',
  spf: 'authorized',
  txt: 'linked',
};

const EVIDENCE_LABELS: Record<SignatureMatcher['source'], string> = {
  mx: 'Mail server (MX)',
  ns: 'Name server (NS)',
  web: 'Website address',
  spf: 'Approved sender (SPF)',
  txt: 'Verification record (TXT)',
};

function valuesFor(source: SignatureMatcher['source'], facts: DomainFacts): string[] {
  switch (source) {
    case 'mx':
      return facts.mxHosts;
    case 'ns':
      return facts.nsHosts;
    case 'web':
      return facts.webHosts;
    case 'spf':
      return facts.spf.domains;
    case 'txt':
      return facts.txtRecords;
  }
}

function matches(matcher: SignatureMatcher, value: string): boolean {
  if ('domain' in matcher) return isAtOrUnder(value, matcher.domain);
  if ('contains' in matcher) return value.includes(matcher.contains);
  if ('address' in matcher) {
    return matcher.address.endsWith('.')
      ? value.startsWith(matcher.address)
      : value === matcher.address;
  }
  return value.toLowerCase().startsWith(matcher.prefix.toLowerCase());
}

const INCOMING_MAIL_CATEGORIES: readonly VendorCategory[] = [
  'email_suite',
  'email_hosting',
  'email_security',
  'email_forwarding',
];

function isPrimaryMail(signature: SaaSSignature, facts: DomainFacts): boolean {
  return signature.matchers.some(
    (matcher) =>
      matcher.source === 'mx' && facts.primaryMxHosts.some((host) => matches(matcher, host)),
  );
}

/** Says only what the evidence supports. Only MX records show who handles incoming email. */
function describe(
  signature: SaaSSignature,
  strength: EvidenceStrength,
  facts: DomainFacts,
): Pick<VendorDependency, 'whatItDoes' | 'ifItStops'> {
  const { category, whatItDoes, ifItStops } = signature;
  if (category === 'dns_hosting') return { whatItDoes, ifItStops: domainHostStops(facts) };
  if (!INCOMING_MAIL_CATEGORIES.includes(category)) return { whatItDoes, ifItStops };
  if (strength === 'authorized') {
    return {
      whatItDoes: 'is approved to send email as you',
      ifItStops: 'If you still use it, email sent through it does not go out.',
    };
  }
  if (strength === 'linked') {
    return {
      whatItDoes: 'was set up for this domain at some point',
      ifItStops: 'If you still use it, whatever you use it for stops.',
    };
  }
  if (!isPrimaryMail(signature, facts)) {
    return {
      whatItDoes: 'is a backup route for incoming email',
      ifItStops: 'Little changes while your main mail servers are working.',
    };
  }
  return { whatItDoes, ifItStops };
}

function matchSignature(signature: SaaSSignature, facts: DomainFacts): VendorDependency | null {
  const evidence = new Set<string>();
  let strength: EvidenceStrength | null = null;

  for (const matcher of signature.matchers) {
    for (const value of valuesFor(matcher.source, facts)) {
      if (!matches(matcher, value)) continue;
      // A verification code means nothing to the reader, so show only what identifies the vendor.
      const shown = 'prefix' in matcher ? matcher.prefix : value;
      evidence.add(`${EVIDENCE_LABELS[matcher.source]}: ${shown}`);
      const found = STRENGTH_BY_SOURCE[matcher.source];
      if (!strength || STRENGTH_ORDER[found] < STRENGTH_ORDER[strength]) strength = found;
    }
  }
  if (!strength) return null;

  const { id, name, company, category } = signature;
  return {
    vendorId: id,
    name,
    company,
    category,
    strength,
    ...describe(signature, strength, facts),
    evidence: [...evidence],
  };
}

/** Lists mail or name servers that no signature explains, so the brief never hides one. */
function unrecognizedDependency(
  source: 'mx' | 'ns',
  domain: string,
  facts: DomainFacts,
  signatures: readonly SaaSSignature[],
): VendorDependency | null {
  const hosts = source === 'mx' ? facts.mxHosts : facts.nsHosts;
  const matchers = signatures.flatMap((signature) =>
    signature.matchers.filter((matcher) => matcher.source === source),
  );
  const unknownHosts = hosts.filter((host) => !matchers.some((matcher) => matches(matcher, host)));
  if (unknownHosts.length === 0) return null;

  const isMail = source === 'mx';
  const role = isMail ? 'mail server' : 'domain host';
  const isOwnName = unknownHosts.every((host) => isAtOrUnder(host, domain));
  return {
    vendorId: `unrecognized-${source}`,
    name: isOwnName ? `A ${role} under your own domain name` : `A ${role} we do not recognize`,
    company: null,
    category: isMail ? 'email_hosting' : 'dns_hosting',
    strength: 'in_use',
    whatItDoes: isMail
      ? 'receives your email'
      : DNS_ROLE,
    ifItStops: isMail ? 'Incoming email is delayed or lost until it recovers.' : domainHostStops(facts),
    evidence: unknownHosts.map((host) => `${EVIDENCE_LABELS[source]}: ${host}`),
  };
}

const WEB_PROXY_ID = 'web-proxy';
const UNRECOGNIZED_MAIL_ID = 'unrecognized-mx';

/** For a website that no signature explains. Cloudflare in front of it hides the real host. */
function unrecognizedWebsite({ webHosts }: DomainFacts): VendorDependency | null {
  if (webHosts.length === 0) return null;
  const isHidden = webHosts.some(isCloudflareAddress);
  return {
    vendorId: isHidden ? WEB_PROXY_ID : 'unrecognized-web',
    name: isHidden ? 'Cloudflare, which may be hiding another web host' : 'A web host we do not recognize',
    company: null,
    category: 'web_hosting',
    strength: 'in_use',
    whatItDoes: isHidden ? 'passes visitors on to your website' : 'runs your website',
    ifItStops: WEBSITE_STOPS,
    evidence: webHosts.map((host) => `${EVIDENCE_LABELS.web}: ${host}`),
  };
}

function findDependencies(
  domain: string,
  facts: DomainFacts,
  signatures: readonly SaaSSignature[],
): VendorDependency[] {
  const recognized = signatures.map((signature) => matchSignature(signature, facts));
  return [
    ...recognized,
    recognized.some((match) => match?.category === 'web_hosting') ? null : unrecognizedWebsite(facts),
    unrecognizedDependency('mx', domain, facts, signatures),
    unrecognizedDependency('ns', domain, facts, signatures),
  ]
    .filter((dependency) => dependency !== null)
    .sort(
      (a, b) =>
        STRENGTH_ORDER[a.strength] - STRENGTH_ORDER[b.strength] ||
        CATEGORY_ORDER[a.category] - CATEGORY_ORDER[b.category] ||
        a.name.localeCompare(b.name, 'en'),
    );
}

/* ------------------------------------------------------------------ */
/* Single points of failure                                            */
/* ------------------------------------------------------------------ */

function joinNames(names: string[]): string {
  if (names.length <= 2) return names.join(' and ');
  return `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
}

interface MailRoute {
  /** Vendors that receive email first. The others listed are backups. */
  primaryIds: Set<string>;
  filters: VendorDependency[];
  /** The suites that run the mailboxes, or the one that seems to if `isInferred`. */
  suites: VendorDependency[];
  isInferred: boolean;
}

function findMailRoute(
  dependencies: VendorDependency[],
  facts: DomainFacts,
  signatures: readonly SaaSSignature[],
): MailRoute {
  const primaryIds = new Set(
    signatures.filter((signature) => isPrimaryMail(signature, facts)).map(({ id }) => id),
  );
  const mailMatchers = signatures.flatMap(({ matchers }) =>
    matchers.filter(({ source }) => source === 'mx'),
  );
  const isUnknown = (host: string) => !mailMatchers.some((matcher) => matches(matcher, host));
  if (facts.primaryMxHosts.some(isUnknown)) primaryIds.add(UNRECOGNIZED_MAIL_ID);
  const filters = dependencies.filter(
    ({ category, strength, vendorId }) =>
      category === 'email_security' && strength === 'in_use' && primaryIds.has(vendorId),
  );

  // Behind a filter, MX records show the filter, and SPF is the only sign of the mailbox provider.
  // Two approved suites could each be the one, so then the brief names neither.
  const allSuites = dependencies.filter((dependency) => dependency.category === 'email_suite');
  const activeSuites = allSuites.filter((suite) => suite.strength === 'in_use');
  const approvedSuites = allSuites.filter((suite) => suite.strength === 'authorized');
  const isInferred =
    activeSuites.length === 0 && approvedSuites.length === 1 && filters.length > 0;
  return { primaryIds, filters, suites: isInferred ? approvedSuites : activeSuites, isInferred };
}

function findExposures(
  dependencies: VendorDependency[],
  facts: DomainFacts,
  { primaryIds, filters, suites }: MailRoute,
  signatures: readonly SaaSSignature[],
): SinglePointOfFailure[] {
  const exposures: SinglePointOfFailure[] = [];
  const inUse = dependencies.filter((dependency) => dependency.strength === 'in_use');
  const mailVendors = inUse.filter(({ category }) => INCOMING_MAIL_CATEGORIES.includes(category));
  const webVendors = inUse.filter(({ category }) => category === 'web_hosting');
  const dnsVendors = inUse.filter(({ category }) => category === 'dns_hosting');

  for (const suite of suites) {
    let certainty = 'Your email appears to run';
    if (suite.strength === 'in_use') {
      certainty = primaryIds.has(suite.vendorId) ? 'Your email runs' : 'Your email may also run';
    }
    exposures.push({
      id: `suite-${suite.vendorId}`,
      title: `One ${suite.name} outage can stop several things at once`,
      detail: `${certainty} on ${suite.name}. If you also keep files or calendars there, or use it to sign in to other things, one outage or one locked account can stop all of them together.`,
      workaround: `Keep key phone numbers, customer contacts and this week's schedule somewhere outside ${suite.name}, and agree how staff will reach each other without it.`,
      outages: signatures.find((signature) => signature.id === suite.vendorId)?.outages ?? [],
    });
  }

  if (filters.length > 0) {
    const names = joinNames(filters.map((filter) => filter.name));
    exposures.push({
      id: 'mail-filter',
      title: 'Incoming email depends on two services in a row',
      detail: `Email passes through ${names} before it reaches your mailboxes. If either the filter or the mailbox provider stops, new email does not arrive.`,
      workaround: `Write down how to reach ${names} support, and who is allowed to change your mail routing.`,
      outages: [],
    });
  }

  const [onlyMailVendor] = mailVendors;
  if (
    mailVendors.length === 1 &&
    onlyMailVendor?.vendorId === UNRECOGNIZED_MAIL_ID &&
    facts.mxHosts.length === 1
  ) {
    exposures.push({
      id: 'single-mail-server',
      title: 'All incoming email goes to one server name',
      detail: `Only one server name is listed to receive your email (${facts.mxHosts[0]}). If it is a single machine with no standby, email stops when it does.`,
      workaround: 'Ask whoever runs your email whether there is a standby, and how long a rebuild takes.',
      outages: [],
    });
  }

  // Unrecognized name servers count as one provider only if they share a parent domain.
  const [onlyDnsVendor] = dnsVendors;
  const nsParents = new Set(facts.nsHosts.map((host) => host.slice(host.indexOf('.') + 1)));
  if (dnsVendors.length === 1 && onlyDnsVendor && (onlyDnsVendor.company || nsParents.size === 1)) {
    const provider = onlyDnsVendor.company ? onlyDnsVendor.name : 'one provider';
    const { subject, isNone, isBoth } = readServices(facts);
    exposures.push({
      id: 'single-dns-provider',
      title: isBoth
        ? `${subject} share one domain host`
        : `${isNone ? 'This domain' : subject} depends on one domain host`,
      detail: `All your domain settings are held by ${provider}. This is normal for a small business, but an outage or a lost login there can take ${lowerFirst(subject)} offline${isBoth ? ' together' : ''}.`,
      workaround: 'Ask your IT provider to save a copy of your domain settings (DNS records), turn on two-step sign-in, and make sure two people can get into that account.',
      outages: [],
    });
  }

  const has = (vendors: VendorDependency[], company: string) =>
    vendors.some((vendor) => vendor.company === company);
  const sharedCompany = dnsVendors
    .map(({ company }) => company)
    .find((company) => company && (has(mailVendors, company) || has(webVendors, company)));
  if (sharedCompany) {
    const services = [
      ...(has(mailVendors, sharedCompany) ? ['email'] : []),
      ...(has(webVendors, sharedCompany) ? ['website'] : []),
    ];
    const lost = services.join(' and ');
    exposures.push({
      id: 'shared-company',
      title: `${sharedCompany} handles your domain settings and your ${lost}`,
      detail: `If these are under one ${sharedCompany} account and it is locked, unpaid or broken into, you could lose your ${lost} and the means to redirect ${services.length > 1 ? 'them' : 'it'} at the same time.`,
      workaround: `Check that the recovery email for your ${sharedCompany} account is not an address on this domain.`,
      outages: [],
    });
  }

  return exposures;
}

/* ------------------------------------------------------------------ */
/* Hygiene flags                                                       */
/* ------------------------------------------------------------------ */

const SEVERITY_ORDER: Record<RiskSeverity, number> = { high: 0, medium: 1, low: 2, info: 3 };

const LOOKUP_LABELS: Record<LookupKey, string> = {
  mx: 'email delivery settings',
  ns: 'domain host',
  txt: 'sender and app settings',
  dmarc: 'impostor protection setting',
  web: 'website address',
};

const DAY_MS = 24 * 60 * 60 * 1000;
/** Most domains renew by themselves near the end, so an earlier warning would mostly be noise. */
const EXPIRES_SOON_DAYS = 30;
const EXPIRES_NOW_DAYS = 7;

function longDate(isoDate: string): string {
  return new Date(isoDate).toLocaleDateString('en-US', { dateStyle: 'long', timeZone: 'UTC' });
}

function expiryFlags(
  { expiry, scannedAt }: DomainScanResult,
  services: Services,
): ContinuityFlag[] {
  if (expiry.outcome !== 'known') return [];
  const days = Math.floor((Date.parse(expiry.expiresAt) - Date.parse(scannedAt)) / DAY_MS);
  if (days > EXPIRES_SOON_DAYS) return [];
  const date = longDate(expiry.expiresAt);
  const lost = `${lowerFirst(services.subject)} ${services.isBoth ? 'stop' : 'stops'}`;
  const action =
    'Sign in where you bought the domain. Check that it is set to renew by itself, and that the payment card there still works.';
  if (days < 0) {
    return [
      {
        code: 'domain_expired',
        severity: 'high',
        title: 'Your domain is past its renewal date',
        detail: `The registry lists it as registered until ${date}. If it is not renewed, ${lost}, and someone else could later buy the name.`,
        action,
      },
    ];
  }
  const when = days === 0 ? 'within a day' : `in ${days} ${days === 1 ? 'day' : 'days'}`;
  return [
    {
      code: 'domain_expiring',
      severity: days <= EXPIRES_NOW_DAYS ? 'high' : 'medium',
      title: `Your domain is due for renewal ${when}`,
      detail: `It is registered until ${date}. If it is not renewed, ${lost}.`,
      action,
    },
  ];
}

function mailFlags(result: DomainScanResult, facts: DomainFacts): ContinuityFlag[] {
  if (!isKnown(result.lookups.mx)) return [];
  if (facts.isNullMx) {
    return [
      {
        code: 'mx_null',
        severity: 'info',
        title: 'This domain is set to refuse all email',
        detail: 'Its public settings say it does not accept email. That is right only if you never use it for email.',
        action: 'If you expect email at this domain, ask your email provider to set up mail delivery (MX records).',
      },
    ];
  }
  if (facts.mxHosts.length === 0) {
    return [
      {
        code: 'mx_missing',
        severity: 'medium',
        title: 'No mail server is listed',
        detail: 'Email sent to this domain will probably not arrive.',
        action: 'If you expect email at this domain, ask your email provider to set up mail delivery (MX records).',
      },
    ];
  }
  return [];
}

function suiteFlags(dependencies: VendorDependency[]): ContinuityFlag[] {
  const suites = dependencies.filter((dependency) => dependency.category === 'email_suite');
  const active = suites.filter((suite) => suite.strength === 'in_use');
  const authorized = suites.filter((suite) => suite.strength === 'authorized');
  const [current] = active;

  if (active.length > 1) {
    return [
      {
        code: 'mx_mixed_suites',
        severity: 'medium',
        title: 'Email is routed to two different providers',
        detail: `Mail servers for ${joinNames(active.map((suite) => suite.name))} are both listed. Unless this was planned, some email may land in mailboxes nobody checks.`,
        action: `Ask your IT provider whether email should go to both ${joinNames(active.map((suite) => suite.name))}, and to turn off the old one if not.`,
      },
    ];
  }
  if (current && authorized.length > 0) {
    const others = joinNames(authorized.map((suite) => suite.name));
    return [
      {
        code: 'spf_other_suite',
        severity: 'low',
        title: `${others} can still send email as you`,
        detail: `Your email arrives at ${current.name}, but ${others} is also approved to send as your domain. It may be left over from an earlier setup.`,
        action: `If you no longer use ${others} for email, ask your IT provider to remove it from your approved senders (SPF).`,
      },
    ];
  }
  return [];
}

function nameServerFlags(facts: DomainFacts): ContinuityFlag[] {
  if (facts.nsHosts.length !== 1) return [];
  return [
    {
      code: 'ns_single',
      severity: 'high',
      title: 'Your domain host lists only one server',
      detail: 'If that one server stops, everything on this domain becomes unreachable. At least two is the standard.',
      action: 'Ask your domain host to add a second server (name server).',
    },
  ];
}

function spfFlags(result: DomainScanResult, facts: DomainFacts): ContinuityFlag[] {
  if (!isKnown(result.lookups.txt)) return [];
  const { spf: record, mxHosts } = facts;

  if (record.recordCount === 0) {
    return [
      {
        code: 'spf_missing',
        severity: mxHosts.length > 0 ? 'medium' : 'low',
        title: 'No list of approved email senders',
        detail: 'Other mail systems cannot check which services may send email as you, so your real email is more likely to be marked as spam.',
        action: 'Ask your IT provider to publish a list of every service that may send email for you (SPF).',
      },
    ];
  }
  if (record.recordCount > 1) {
    return [
      {
        code: 'spf_multiple',
        severity: 'high',
        title: `There are ${record.recordCount} lists of approved senders, and only one is allowed`,
        detail: 'Mail systems treat this as an error, so the check fails for your real email too.',
        action: 'Ask your IT provider to combine your approved sender lists into one (SPF).',
      },
    ];
  }

  const flags: ContinuityFlag[] = [];
  if (record.allQualifier === '+') {
    flags.push({
      code: 'spf_allows_anyone',
      severity: 'high',
      title: 'Anyone is approved to send email as you',
      detail: 'Your list of approved senders accepts everyone, so it does not stop impostors.',
      action: 'Ask your IT provider to change your approved sender list so it no longer accepts everyone (SPF).',
    });
  } else if (record.allQualifier === '?' || (!record.allQualifier && !record.hasRedirect)) {
    flags.push({
      code: 'spf_no_policy',
      severity: 'low',
      title: 'Your approved sender list says nothing about other senders',
      detail: 'It lists who may send as you, but gives no instruction about anyone else.',
      action: 'Ask your IT provider to set your approved sender list to flag or refuse everyone not on it (SPF).',
    });
  }
  if (record.directLookups > 10) {
    flags.push({
      code: 'spf_too_many_lookups',
      severity: 'high',
      title: 'Your approved sender list is too long to be checked',
      detail: `Checking it takes at least ${record.directLookups} extra lookups and the limit is 10. Past the limit, the check fails for your real email too.`,
      action: 'Ask your IT provider to remove services you no longer use from your approved senders (SPF).',
    });
  }
  return flags;
}

function dmarcFlags(result: DomainScanResult, facts: DomainFacts): ContinuityFlag[] {
  if (!isKnown(result.lookups.dmarc)) return [];
  const [record] = facts.dmarcRecords;

  if (!record) {
    return [
      {
        code: 'dmarc_missing',
        severity: facts.mxHosts.length > 0 ? 'high' : 'medium',
        title: 'Impostor protection for email is not set up',
        detail: 'Nothing tells other mail systems what to do with email that shows your address as the sender but did not come from you, such as a fake invoice.',
        action: 'Ask your IT provider to set up impostor protection, starting with reports only and tightening it once your real email passes (DMARC).',
      },
    ];
  }
  if (facts.dmarcRecords.length > 1) {
    return [
      {
        code: 'dmarc_multiple',
        severity: 'high',
        title: `There are ${facts.dmarcRecords.length} impostor protection settings, and only one is allowed`,
        detail: 'Mail systems ignore all of them, so none of them takes effect.',
        action: 'Ask your IT provider to keep one impostor protection setting and delete the rest (DMARC).',
      },
    ];
  }

  const flags: ContinuityFlag[] = [];
  const tags = readDmarcTags(record);
  const policy = tags.get('p')?.toLowerCase();
  if (policy !== 'quarantine' && policy !== 'reject') {
    flags.push({
      code: 'dmarc_monitor_only',
      severity: 'medium',
      title: 'Your impostor protection does not block anything',
      detail: 'Your settings do not ask other mail systems to stop email that falsely claims to come from you.',
      action: 'Ask your IT provider to block impostors once your real email passes the checks: hold suspect messages first, then refuse them (DMARC).',
    });
  }
  if (!tags.get('rua')) {
    flags.push({
      code: 'dmarc_no_reports',
      severity: 'low',
      title: 'Nobody receives the impostor reports',
      detail: 'Without reports, you will not know if your own email starts failing or someone is posing as you.',
      action: 'Ask your IT provider to add an address that receives reports of email sent in your name (DMARC).',
    });
  }
  return flags;
}

function incompleteFlags(result: DomainScanResult): ContinuityFlag[] {
  const failed = Object.values(result.lookups).filter((lookup) => lookup.outcome === 'failed');
  if (failed.length === 0) return [];
  const labels = joinNames(failed.map((lookup) => LOOKUP_LABELS[lookup.key]));
  return [
    {
      code: 'lookup_incomplete',
      severity: 'medium',
      title: 'Part of this check could not be completed',
      detail: `We could not read the ${labels}. This does not mean that anything is missing.`,
      action: 'Run the scan again before relying on this brief.',
    },
  ];
}

/* ------------------------------------------------------------------ */
/* Recovery targets                                                    */
/* ------------------------------------------------------------------ */

type RecoveryPlan = Omit<RecoveryTarget, 'vendors'> & { categories: VendorCategory[] };

/**
 * Starting points, not measurements. No official standard sets these numbers: NIST SP 800-34 leaves
 * them to each business. They follow published tiers: 2-4 hours to recover what is critical, which
 * includes email, and 24-48 hours for the rest.
 * https://www.avepoint.com/blog/backup/rto-rpo-recovery-time-and-recovery-point-objectives-explained
 */
const RECOVERY_PLANS: readonly RecoveryPlan[] = [
  {
    area: 'Email and shared files',
    categories: ['email_suite', 'email_hosting', 'email_security', 'email_forwarding'],
    suggestedRto: '4 hours',
  },
  {
    area: 'Website and domain',
    categories: ['web_hosting', 'dns_hosting'],
    suggestedRto: '4 hours',
  },
  {
    area: 'Services that send email for you',
    categories: ['email_delivery'],
    suggestedRto: '1 day',
  },
  {
    area: 'Other apps you still use',
    categories: ['business_app'],
    suggestedRto: '1 day',
  },
];

function buildRecoveryTargets(dependencies: VendorDependency[]): RecoveryTarget[] {
  return RECOVERY_PLANS.flatMap(({ categories, ...plan }) => {
    const vendors = dependencies
      .filter(
        ({ category, strength }) =>
          categories.includes(category) &&
          (strength === 'in_use' ||
            strength === 'reported' ||
            !INCOMING_MAIL_CATEGORIES.includes(category)),
      )
      .map((dependency) => dependency.name);
    return vendors.length > 0 ? [{ ...plan, vendors }] : [];
  });
}

/* ------------------------------------------------------------------ */
/* What to do while a vendor is down                                   */
/* ------------------------------------------------------------------ */

/** Services the business stops without. The others can wait, and their status pages are many. */
const ESSENTIAL_CATEGORIES: readonly VendorCategory[] = [
  ...INCOMING_MAIL_CATEGORIES,
  'web_hosting',
  'dns_hosting',
];

function toOutageStep(
  { vendorId, name, category, ifItStops }: VendorDependency,
  signatures: readonly SaaSSignature[],
  isLikely = false,
): OutageStep {
  const sourceId = vendorId === WEB_PROXY_ID ? 'cloudflare-dns' : vendorId;
  const vendor = signatures.find(({ id }) => id === sourceId);
  return {
    vendorId,
    category,
    name,
    isLikely,
    ifItStops,
    isRecognized: vendor !== undefined,
    statusUrl: vendor?.statusUrl ?? null,
  };
}

function buildOutageSteps(
  dependencies: VendorDependency[],
  facts: DomainFacts,
  { primaryIds, suites, isInferred }: MailRoute,
  signatures: readonly SaaSSignature[],
): OutageStep[] {
  // Behind a filter, the mailbox provider is only a good guess, and the brief must say so.
  const likely = (isInferred ? suites : []).map((suite) => ({
    ...suite,
    ifItStops: signatures.find(({ id }) => id === suite.vendorId)?.ifItStops ?? suite.ifItStops,
  }));
  const active = dependencies.filter(
    ({ strength, category, vendorId }) =>
      strength === 'in_use' &&
      ESSENTIAL_CATEGORIES.includes(category) &&
      // A backup mail route can fail unnoticed.
      (!INCOMING_MAIL_CATEGORIES.includes(category) || primaryIds.has(vendorId)),
  );
  const hasSpareDomainHost = active.filter(({ category }) => category === 'dns_hosting').length > 1;
  const spareNote = `${readServices(facts).subject} should stay reachable through your other domain host.`;
  return [
    ...likely.map((suite) => toOutageStep(suite, signatures, true)),
    ...active.map((vendor) => {
      const isSpared = hasSpareDomainHost && vendor.category === 'dns_hosting';
      return toOutageStep(isSpared ? { ...vendor, ifItStops: spareNote } : vendor, signatures);
    }),
  ];
}

/* ------------------------------------------------------------------ */
/* Brief                                                               */
/* ------------------------------------------------------------------ */

const MAX_TOP_ACTIONS = 3;

const LINKED_NOTE =
  '"Set up at some point" means the service was connected once. It may no longer be in use.';

const LIMITATIONS: readonly string[] = [
  'This brief uses only public records: internet settings (DNS) and, where published, the domain renewal date. It cannot see your backups, contracts, logins or any service that leaves no trace there.',
  LINKED_NOTE,
  'The recovery times are starting points, not measurements, vendor promises or an official standard. Replace them with your own.',
];

function exposureLevel(
  status: BriefStatus,
  flags: ContinuityFlag[],
  exposures: SinglePointOfFailure[],
): ExposureLevel {
  if (status !== 'complete') return 'unknown';
  if (flags.some((flag) => flag.severity === 'high')) return 'high';
  const isModerate = flags.some((flag) => flag.severity === 'medium') || exposures.length > 0;
  return isModerate ? 'moderate' : 'low';
}

function getStatus({ lookups }: DomainScanResult): BriefStatus {
  const outcomes = Object.values(lookups).map((lookup) => lookup.outcome);
  // The DMARC name often does not exist, so only the domain's own lookups count here. Some faulty
  // servers say "no such name" for a missing record type, so any answer proves the domain exists.
  const own = [lookups.mx.outcome, lookups.ns.outcome, lookups.txt.outcome];
  if (own.includes('nxdomain') && !own.includes('answered')) return 'not_found';
  if (outcomes.every((outcome) => outcome === 'failed')) return 'unavailable';
  return outcomes.includes('failed') ? 'partial' : 'complete';
}

function buildHeadline(
  subject: string,
  dependencies: VendorDependency[],
  flags: ContinuityFlag[],
  couldCheckVendors: boolean,
): string {
  const inUse = dependencies.filter((dependency) => dependency.strength === 'in_use');
  const names = [...new Set(inUse.filter(({ company }) => company).map(({ name }) => name))];
  const unnamed = couldCheckVendors ? 'We did not recognize' : 'We could not check';
  const reliance =
    names.length > 0
      ? `${subject} relies on ${joinNames(names)} to stay reachable.`
      : `${unnamed} the companies that keep ${subject} reachable.`;

  const urgent = flags.filter((flag) => flag.severity === 'high').length;
  if (urgent === 0) return reliance;
  return `${reliance} There ${urgent === 1 ? 'is 1 urgent thing' : `are ${urgent} urgent things`} to fix.`;
}

/**
 * Turns one domain's DNS answers into the data for its printable brief.
 * Pure: the same input always gives the same brief.
 */
export function analyzeDomain(
  result: DomainScanResult,
  signatures: readonly SaaSSignature[] = SAAS_SIGNATURES,
): ContinuityBrief {
  const { domain, companyName, scannedAt } = result;
  const status = getStatus(result);
  const base = {
    id: domain,
    domain,
    companyName,
    scannedAt,
    status,
    expiry: result.expiry,
    limitations: [...LIMITATIONS],
  };

  if (status === 'not_found' || status === 'unavailable') {
    const isMissing = status === 'not_found';
    const retry = 'Run the scan again in a few minutes.';
    const expiryWarnings = expiryFlags(result, readServices(readFacts(result)));
    const { expiry } = result;
    let check = 'Check the spelling. If it is right, check that the domain has not expired.';
    if (expiry.outcome === 'known') {
      const isPast = expiryWarnings.some(({ code }) => code === 'domain_expired');
      check = isPast
        ? 'Check the spelling.'
        : `Check the spelling. If it is right, the domain is registered until ${longDate(expiry.expiresAt)}, so ask whoever runs its domain host to check the settings.`;
    }
    const reassurance = expiryWarnings.length > 0 ? '' : ' This does not mean that anything is wrong with it.';
    return {
      ...base,
      headline: isMissing
        ? `${domain} was not found in public internet records.`
        : `We could not check the public records of ${domain}.${reassurance}`,
      exposureLevel: 'unknown',
      dependencies: [],
      exposures: [],
      flags: [...expiryWarnings, ...incompleteFlags(result)],
      recoveryTargets: [],
      outageSteps: [],
      topActions: [...expiryWarnings.map(({ action }) => action), isMissing ? check : retry],
      // The other notes explain parts that this brief does not have.
      limitations: LIMITATIONS.slice(0, 1),
    };
  }

  const facts = readFacts(result);
  const dependencies = findDependencies(domain, facts, signatures);
  const mailRoute = findMailRoute(dependencies, facts, signatures);
  const exposures = findExposures(dependencies, facts, mailRoute, signatures);
  const flags = [
    ...expiryFlags(result, readServices(facts)),
    ...incompleteFlags(result),
    ...mailFlags(result, facts),
    ...suiteFlags(dependencies),
    ...nameServerFlags(facts),
    ...spfFlags(result, facts),
    ...dmarcFlags(result, facts),
  ].sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]);

  const hasLinked = dependencies.some(({ strength }) => strength === 'linked');
  const actionsFor = (...severities: RiskSeverity[]) =>
    flags.filter((flag) => severities.includes(flag.severity)).map((flag) => flag.action);
  const topActions = [
    ...actionsFor('high', 'medium'),
    ...exposures.map((exposure) => exposure.workaround),
    ...actionsFor('low'),
  ].slice(0, MAX_TOP_ACTIONS);

  return {
    ...base,
    headline: buildHeadline(
      companyName ?? domain,
      dependencies,
      flags,
      isKnown(result.lookups.mx) && isKnown(result.lookups.ns),
    ),
    exposureLevel: exposureLevel(status, flags, exposures),
    dependencies,
    exposures,
    flags,
    recoveryTargets: buildRecoveryTargets(dependencies),
    outageSteps: buildOutageSteps(dependencies, facts, mailRoute, signatures),
    topActions,
    // The note is only for a brief that uses the phrase.
    limitations: LIMITATIONS.filter((note) => hasLinked || note !== LINKED_NOTE),
  };
}

const ANSWER_LIMITATIONS: readonly string[] = [
  'This brief is based on your answers, not a scan. Nothing was checked, and it lists only what you named.',
  LIMITATIONS.at(-1) ?? '',
];

/** The headline names a few services. The brief below it lists them all. */
const MAX_HEADLINE_NAMES = 6;

const FREE_MAILBOXES: readonly string[] = ['gmail-free', 'outlook-free', 'yahoo-free'];

/** A brief for a business with no domain of its own, from the services its owner named. */
export function briefFromAnswers(
  businessName: string,
  vendorIds: readonly string[],
  answeredAt: string,
  signatures: readonly SaaSSignature[] = SAAS_SIGNATURES,
): ContinuityBrief {
  const chosen = signatures.filter(({ id }) => vendorIds.includes(id));
  const dependencies: VendorDependency[] = chosen
    .map(({ id, name, company, category, whatItDoes, ifItStops }) => ({
      vendorId: id,
      name,
      company,
      category,
      strength: 'reported' as const,
      whatItDoes,
      ifItStops,
      evidence: [],
    }))
    .sort((a, b) => CATEGORY_ORDER[a.category] - CATEGORY_ORDER[b.category]);

  const exposures: SinglePointOfFailure[] = chosen
    .filter(({ id, category }) => category === 'email_suite' || FREE_MAILBOXES.includes(id))
    .map(({ id, name, outages }) => ({
      id: `account-${id}`,
      title: `One ${name} problem can stop several things at once`,
      detail: `You told us you use ${name}. Whatever you keep in that account, such as email, contacts or files, can become unreachable together if it is locked or the service is down.`,
      workaround: `Keep key phone numbers, customer contacts and this week's schedule somewhere outside ${name}, and check that you can still recover the account.`,
      outages: outages ?? [],
    }));

  // One vendor can be named for two roles, such as Squarespace for the website and the domain.
  const allNames = [...new Set(dependencies.map(({ name }) => name))];
  const names = joinNames(
    allNames.length > MAX_HEADLINE_NAMES
      ? [
          ...allNames.slice(0, MAX_HEADLINE_NAMES - 1),
          `${allNames.length - MAX_HEADLINE_NAMES + 1} other services`,
        ]
      : allNames,
  );
  return {
    id: `answers:${businessName.toLowerCase()}`,
    domain: '',
    companyName: businessName,
    scannedAt: answeredAt,
    status: 'self_reported',
    exposureLevel: 'unknown',
    headline: names
      ? `From your answers, ${businessName} relies on ${names}.`
      : `${businessName} has not named any services yet.`,
    dependencies,
    exposures,
    flags: [],
    recoveryTargets: buildRecoveryTargets(dependencies),
    outageSteps: dependencies
      .filter(({ category }) => ESSENTIAL_CATEGORIES.includes(category))
      .map((dependency) => toOutageStep(dependency, signatures)),
    expiry: null,
    topActions: exposures.map(({ workaround }) => workaround).slice(0, MAX_TOP_ACTIONS),
    limitations: [...ANSWER_LIMITATIONS],
  };
}
