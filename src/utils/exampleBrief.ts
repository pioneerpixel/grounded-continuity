import type { DnsRecordType, LookupAnswered, LookupKey } from '../types/scanner';
import { analyzeDomain } from './analyzer';

const DOMAIN = 'example.com';

function answer(key: LookupKey, recordType: DnsRecordType, records: string[]): LookupAnswered {
  const queryName = key === 'dmarc' ? `_dmarc.${DOMAIN}` : DOMAIN;
  return { key, recordType, queryName, outcome: 'answered', resolver: 'cloudflare', records };
}

/** Shown before the first scan. The company and its records are made up. */
export const EXAMPLE_BRIEF = analyzeDomain({
  domain: DOMAIN,
  companyName: 'Example Dental',
  scannedAt: '2026-12-31T15:00:00.000Z',
  lookups: {
    mx: answer('mx', 'MX', ['0 example-com.mail.protection.outlook.com']),
    ns: answer('ns', 'NS', ['ns01.domaincontrol.com', 'ns02.domaincontrol.com']),
    txt: answer('txt', 'TXT', [
      'v=spf1 include:spf.protection.outlook.com include:servers.mcsv.net ~all',
      'docusign=example',
    ]),
    dmarc: answer('dmarc', 'TXT', ['v=DMARC1; p=none; rua=mailto:reports@example.com']),
    web: answer('web', 'A', ['ext-cust.squarespace.com', '198.185.159.144']),
  },
  expiry: { outcome: 'known', expiresAt: '2027-09-14T04:00:00.000Z' },
});
