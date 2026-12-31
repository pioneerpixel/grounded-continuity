/* ------------------------------------------------------------------ */
/* DNS over HTTPS                                                      */
/* ------------------------------------------------------------------ */

export type DnsRecordType = 'MX' | 'NS' | 'TXT';

export type DohResolver = 'cloudflare' | 'google';

export interface DohQuestion {
  name: string;
  type: number;
}

export interface DohAnswer {
  name: string;
  /** Numeric DNS record type, e.g. 15 for MX. */
  type: number;
  TTL: number;
  data: string;
}

/** The JSON body returned by both cloudflare-dns.com and dns.google. */
export interface DohResponse {
  /** DNS response code: 0 is NOERROR, 2 is SERVFAIL, 3 is NXDOMAIN. */
  Status: number;
  TC?: boolean;
  RD?: boolean;
  RA?: boolean;
  AD?: boolean;
  CD?: boolean;
  Question?: DohQuestion[];
  /** Missing, rather than empty, when there are no records. */
  Answer?: DohAnswer[];
  Authority?: DohAnswer[];
  Comment?: string | string[];
}

/* ------------------------------------------------------------------ */
/* Lookup results                                                      */
/* ------------------------------------------------------------------ */

/** The four lookups made for every domain. `dmarc` is the TXT record on _dmarc.DOMAIN. */
export type LookupKey = 'mx' | 'ns' | 'txt' | 'dmarc';

interface LookupBase {
  key: LookupKey;
  queryName: string;
  recordType: DnsRecordType;
}

/** At least one record came back. */
export interface LookupAnswered extends LookupBase {
  outcome: 'answered';
  resolver: DohResolver;
  /**
   * MX: "10 mail.example.com". NS: "ns1.example.com". Host names are lower case with no
   * trailing dot, except the null MX "0 .". TXT: the joined text without DNS quoting.
   */
  records: string[];
}

/** The name exists but has no record of this type. */
export interface LookupEmpty extends LookupBase {
  outcome: 'empty';
  resolver: DohResolver;
}

/** The name does not exist in DNS. */
export interface LookupNxdomain extends LookupBase {
  outcome: 'nxdomain';
  resolver: DohResolver;
}

/** No usable answer. This must never be reported as "the record is missing". */
export interface LookupFailed extends LookupBase {
  outcome: 'failed';
  reason: string;
}

export type DnsLookup = LookupAnswered | LookupEmpty | LookupNxdomain | LookupFailed;

export type DomainLookups = Record<LookupKey, DnsLookup>;

/* ------------------------------------------------------------------ */
/* Scan input and output                                               */
/* ------------------------------------------------------------------ */

export interface ScanTarget {
  domain: string;
  companyName: string | null;
}

/** A pasted line, or part of one, that could not be scanned. */
export interface RejectedInput {
  input: string;
  reason: string;
}

export interface DomainScanResult extends ScanTarget {
  /** ISO 8601 time at which the last lookup finished. */
  scannedAt: string;
  lookups: DomainLookups;
}

export interface ScanCounts {
  completedDomains: number;
  totalDomains: number;
  completedQueries: number;
  totalQueries: number;
}

/* ------------------------------------------------------------------ */
/* Worker messages                                                     */
/* ------------------------------------------------------------------ */

export interface StartScanCommand {
  type: 'START_SCAN';
  /** Chosen by the page. Every message about this scan carries it. */
  scanId: string;
  /** Raw pasted text, one company or domain per line. */
  input: string;
  /** Results saved by the page. The worker posts those it needs and makes no request for them. */
  cachedResults?: DomainScanResult[];
}

export interface CancelScanCommand {
  type: 'CANCEL_SCAN';
  scanId: string;
}

/** Page to worker. */
export type WorkerCommand = StartScanCommand | CancelScanCommand;

export interface ScanProgressMessage extends ScanCounts {
  type: 'SCAN_PROGRESS';
  scanId: string;
  /** The domain whose lookup just finished, or null in the first message of a scan. */
  currentDomain: string | null;
}

export interface DomainCompleteMessage {
  type: 'DOMAIN_COMPLETE';
  scanId: string;
  result: DomainScanResult;
  /** True when the page sent this result in `cachedResults`, so it need not save it again. */
  isSaved: boolean;
}

export interface ScanFinishedMessage extends ScanCounts {
  type: 'SCAN_FINISHED';
  scanId: string;
  duplicatesRemoved: number;
  rejected: RejectedInput[];
}

export interface ScanCancelledMessage extends ScanCounts {
  type: 'SCAN_CANCELLED';
  scanId: string;
  duplicatesRemoved: number;
  rejected: RejectedInput[];
}

/** Worker to page. */
export type WorkerMessage =
  | ScanProgressMessage
  | DomainCompleteMessage
  | ScanFinishedMessage
  | ScanCancelledMessage;

/* ------------------------------------------------------------------ */
/* SaaS vendor signatures                                              */
/* ------------------------------------------------------------------ */

export type VendorCategory =
  | 'email_suite'
  | 'email_hosting'
  | 'email_security'
  | 'email_forwarding'
  | 'dns_hosting'
  | 'email_delivery'
  | 'business_app';

export type SignatureMatcher =
  /** The record's host is this domain or sits under it. */
  | { source: 'mx' | 'ns' | 'spf'; domain: string }
  /** The name server's host contains this text. For vendors that use many domains. */
  | { source: 'ns'; contains: string }
  /** The TXT record starts with this text, ignoring case. */
  | { source: 'txt'; prefix: string };

/** A real, sourced outage. Shown to customers, so every field must match the source. */
export interface OutageReference {
  /** ISO 8601 date, e.g. "2025-06-12". */
  date: string;
  summary: string;
  sourceName: string;
  sourceUrl: string;
}

export interface SaaSSignature {
  id: string;
  /** Product name, e.g. "Microsoft 365". */
  name: string;
  /** Who the account is with. Two signatures can share one company. */
  company: string;
  category: VendorCategory;
  /** Finishes the sentence "This vendor ...". */
  whatItDoes: string;
  ifItStops: string;
  matchers: SignatureMatcher[];
  outages?: OutageReference[];
}

/* ------------------------------------------------------------------ */
/* Printable brief                                                     */
/* ------------------------------------------------------------------ */

/**
 * How sure the DNS evidence makes us:
 * - in_use: mail or DNS is routed there now (MX, NS)
 * - authorized: allowed to send email as this domain (SPF)
 * - linked: the domain was verified with the vendor at some point and may no longer be used (TXT)
 * - reported: named by the business owner, not seen in DNS
 */
export type EvidenceStrength = 'in_use' | 'authorized' | 'linked' | 'reported';

export interface VendorDependency {
  /** The signature's id, or "unrecognized-mx" / "unrecognized-ns". */
  vendorId: string;
  name: string;
  company: string | null;
  category: VendorCategory;
  strength: EvidenceStrength;
  whatItDoes: string;
  ifItStops: string;
  /** The DNS records that led to this entry. */
  evidence: string[];
}

export type RiskSeverity = 'high' | 'medium' | 'low' | 'info';

export interface SinglePointOfFailure {
  id: string;
  title: string;
  detail: string;
  workaround: string;
  outages: OutageReference[];
}

export type ContinuityFlagCode =
  | 'lookup_incomplete'
  | 'mx_missing'
  | 'mx_null'
  | 'mx_mixed_suites'
  | 'ns_single'
  | 'spf_missing'
  | 'spf_multiple'
  | 'spf_allows_anyone'
  | 'spf_no_policy'
  | 'spf_too_many_lookups'
  | 'spf_other_suite'
  | 'dmarc_missing'
  | 'dmarc_multiple'
  | 'dmarc_monitor_only'
  | 'dmarc_no_reports';

export interface ContinuityFlag {
  code: ContinuityFlagCode;
  severity: RiskSeverity;
  title: string;
  detail: string;
  action: string;
}

/** A starting point for the owner to change. DNS cannot reveal real recovery times. */
export interface RecoveryTarget {
  area: string;
  vendors: string[];
  /** RTO: how long the business can manage without it. */
  suggestedRto: string;
  /** RPO: how much recent data the business can afford to lose. */
  suggestedRpo: string;
}

/**
 * - complete: all four lookups were answered
 * - partial: at least one lookup failed
 * - not_found: the domain does not exist in DNS
 * - unavailable: every lookup failed
 * - self_reported: made from the owner's answers, with no scan
 */
export type BriefStatus = 'complete' | 'partial' | 'not_found' | 'unavailable' | 'self_reported';

/** How exposed the public records show a business to be. Not a rating of the whole business. */
export type ExposureLevel = 'high' | 'moderate' | 'low' | 'unknown';

/** Everything the printable one-page brief shows. */
export interface ContinuityBrief {
  /** Unique among the briefs on the page. */
  id: string;
  /** Empty for a brief made from answers. */
  domain: string;
  companyName: string | null;
  scannedAt: string;
  status: BriefStatus;
  exposureLevel: ExposureLevel;
  headline: string;
  dependencies: VendorDependency[];
  exposures: SinglePointOfFailure[];
  flags: ContinuityFlag[];
  recoveryTargets: RecoveryTarget[];
  /** The most useful next steps, at most three. */
  topActions: string[];
  /** What this kind of scan cannot see. Must be printed with the brief. */
  limitations: string[];
}
