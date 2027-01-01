/**
 * Registries that tell a browser when a domain's registration ends (RDAP). Keyed by the domain's
 * ending. Source: https://data.iana.org/rdap/dns.json. Each ending was tried with
 * a registered domain, and gave a date to a request from another site. Endings left out, such as .us
 * and .io, have no lookup or publish no date.
 */
const IDENTITY_DIGITAL = 'https://rdap.identitydigital.services/rdap/';
const GOOGLE_REGISTRY = 'https://pubapi.registry.google/rdap/';

const REGISTRIES: Readonly<Record<string, string>> = {
  com: 'https://rdap.verisign.com/com/v1/',
  net: 'https://rdap.verisign.com/net/v1/',
  org: 'https://rdap.publicinterestregistry.org/rdap/',
  biz: 'https://rdap.nic.biz/',
  uk: 'https://rdap.nominet.uk/uk/',
  ca: 'https://rdap.ca.fury.ca/rdap/',
  fr: 'https://rdap.nic.fr/',
  tv: 'https://rdap.nic.tv/',
  cc: 'https://tld-rdap.verisign.com/cc/v1/',
  xyz: 'https://rdap.centralnic.com/xyz/',
  app: GOOGLE_REGISTRY,
  dev: GOOGLE_REGISTRY,
  ai: IDENTITY_DIGITAL,
  church: IDENTITY_DIGITAL,
  info: IDENTITY_DIGITAL,
  agency: IDENTITY_DIGITAL,
  care: IDENTITY_DIGITAL,
  dental: IDENTITY_DIGITAL,
  pro: IDENTITY_DIGITAL,
};

/** The address that describes this domain's registration, or null if its registry has none. */
export function registryUrl(domain: string): string | null {
  const ending = domain.slice(domain.lastIndexOf('.') + 1);
  const registry = Object.hasOwn(REGISTRIES, ending) ? REGISTRIES[ending] : undefined;
  return registry ? `${registry}domain/${domain}` : null;
}
