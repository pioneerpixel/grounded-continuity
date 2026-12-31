import type { OutageReference, SaaSSignature, SignatureMatcher } from '../types/scanner';

/* ------------------------------------------------------------------ */
/* Real outages                                                        */
/* ------------------------------------------------------------------ */

// These sentences are printed for customers. Check the source before changing one.

const MICROSOFT_365_OUTAGES: OutageReference[] = [
  {
    date: '2026-01-22',
    summary:
      'A widespread Microsoft outage stopped some customers sending or receiving email through Exchange Online, and also affected Teams, SharePoint and OneDrive.',
    sourceName: 'Boston University service notice',
    sourceUrl: 'https://www.bu.edu/tech/2026/01/22/160781/',
  },
  {
    date: '2025-10-29',
    summary:
      'A fault in a Microsoft network service caused connection failures for more than 8 hours. Microsoft 365 was among the services affected.',
    sourceName: 'Microsoft post-incident review YKYN-BWZ',
    sourceUrl: 'https://azure.status.microsoft/en-us/status/history/?trackingId=YKYN-BWZ',
  },
];

const GOOGLE_WORKSPACE_OUTAGES: OutageReference[] = [
  {
    date: '2025-06-12',
    summary:
      'A worldwide Google outage affected Gmail, Calendar, Drive, Docs and Meet. Google first put it at about 3 hours, and some services took longer to recover.',
    sourceName: 'Google incident report',
    sourceUrl: 'https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW',
  },
];

/* ------------------------------------------------------------------ */
/* Vendor signatures                                                   */
/* ------------------------------------------------------------------ */

export const DNS_ROLE = 'holds the settings that send visitors and email to your domain';
const EMAIL_STOPS = 'You cannot send or receive email until the vendor recovers.';
export const DNS_STOPS =
  'Your website and email can become unreachable, even if the companies that run them are working.';
export const DNS_STOPS_WITHOUT_MAIL =
  'Your website can become unreachable, even if the company that runs it is working.';

function mx(...domains: string[]): SignatureMatcher[] {
  return domains.map((domain) => ({ source: 'mx', domain }));
}

function ns(...domains: string[]): SignatureMatcher[] {
  return domains.map((domain) => ({ source: 'ns', domain }));
}

function spf(...domains: string[]): SignatureMatcher[] {
  return domains.map((domain) => ({ source: 'spf', domain }));
}

function mailHost(
  id: string,
  name: string,
  company: string,
  matchers: SignatureMatcher[],
): SaaSSignature {
  return {
    id,
    name,
    company,
    category: 'email_hosting',
    whatItDoes: 'hosts your email',
    ifItStops: EMAIL_STOPS,
    matchers,
  };
}

function mailFilter(
  id: string,
  name: string,
  company: string,
  matchers: SignatureMatcher[],
): SaaSSignature {
  return {
    id,
    name,
    company,
    category: 'email_security',
    whatItDoes: 'checks incoming email for spam and threats before it reaches your mailboxes',
    ifItStops: 'Incoming email is delayed or lost, even if your mailbox provider is working.',
    matchers,
  };
}

function mailForwarder(
  id: string,
  name: string,
  company: string,
  matchers: SignatureMatcher[],
): SaaSSignature {
  return {
    id,
    name,
    company,
    category: 'email_forwarding',
    whatItDoes: 'forwards email sent to your domain on to another mailbox',
    ifItStops: 'Email sent to your domain does not reach the mailbox it is forwarded to.',
    matchers,
  };
}

function dnsHost(
  id: string,
  name: string,
  company: string,
  matchers: SignatureMatcher[],
): SaaSSignature {
  return {
    id,
    name,
    company,
    category: 'dns_hosting',
    whatItDoes: DNS_ROLE,
    ifItStops: DNS_STOPS,
    matchers,
  };
}

function mailSender(
  id: string,
  name: string,
  company: string,
  whatItDoes: string,
  ifItStops: string,
  spfDomains: string[],
): SaaSSignature {
  return {
    id,
    name,
    company,
    category: 'email_delivery',
    whatItDoes,
    ifItStops,
    matchers: spf(...spfDomains),
  };
}

function linkedApp(
  id: string,
  name: string,
  company: string,
  whatItDoes: string,
  ifItStops: string,
  prefixes: string[],
): SaaSSignature {
  return {
    id,
    name,
    company,
    category: 'business_app',
    whatItDoes,
    ifItStops,
    matchers: prefixes.map((prefix) => ({ source: 'txt', prefix })),
  };
}

const SENDS_NEWSLETTERS = 'sends newsletters and marketing email for you';
const NEWSLETTERS_STOP = 'Newsletters and campaigns do not go out.';
const SENDS_APP_EMAIL = 'sends automatic email, such as receipts and password resets, for you';
const APP_EMAIL_STOPS = 'Automatic email, such as receipts and password resets, does not go out.';
const SENDS_SUPPORT_EMAIL = 'handles customer support messages for you';
const SUPPORT_STOPS = 'Customer support messages cannot be read or answered.';

export const SAAS_SIGNATURES: readonly SaaSSignature[] = [
  // Email suites
  {
    id: 'microsoft-365',
    name: 'Microsoft 365',
    company: 'Microsoft',
    category: 'email_suite',
    whatItDoes: 'runs your email',
    ifItStops:
      'Email stops. Files, Teams or anything else you keep there can stop at the same time.',
    matchers: [
      ...mx('mail.protection.outlook.com', 'mx.microsoft', 'mail.protection.office365.us'),
      ...spf('spf.protection.outlook.com', 'spf.protection.office365.us'),
      { source: 'txt', prefix: 'MS=' },
    ],
    outages: MICROSOFT_365_OUTAGES,
  },
  {
    id: 'google-workspace',
    name: 'Google Workspace',
    company: 'Google',
    category: 'email_suite',
    whatItDoes: 'runs your email',
    ifItStops:
      'Email stops. Calendars, Drive or anything else you keep there can stop at the same time.',
    matchers: [
      ...mx('aspmx.l.google.com', 'googlemail.com', 'smtp.google.com'),
      ...spf('_spf.google.com', 'googlemail.com'),
    ],
    outages: GOOGLE_WORKSPACE_OUTAGES,
  },

  // Email hosting
  mailHost('zoho-mail', 'Zoho Mail', 'Zoho', [
    ...mx('zoho.com', 'zoho.eu', 'zoho.in', 'zoho.com.au', 'zohomail.com'),
    ...spf('zoho.com', 'zoho.eu', 'zoho.in', 'zohomail.com'),
  ]),
  mailHost('fastmail', 'Fastmail', 'Fastmail', [
    ...mx('messagingengine.com'),
    ...spf('messagingengine.com'),
  ]),
  mailHost('proton-mail', 'Proton Mail', 'Proton', [
    ...mx('protonmail.ch'),
    ...spf('_spf.protonmail.ch'),
    { source: 'txt', prefix: 'protonmail-verification=' },
  ]),
  mailHost('icloud-mail', 'iCloud Mail', 'Apple', [
    ...mx('mail.icloud.com'),
    ...spf('icloud.com'),
  ]),
  mailHost('rackspace-email', 'Rackspace Email', 'Rackspace', [
    ...mx('emailsrvr.com'),
    ...spf('emailsrvr.com'),
  ]),
  mailHost('godaddy-email', 'GoDaddy email', 'GoDaddy', [
    ...mx('secureserver.net'),
    ...spf('secureserver.net'),
  ]),
  mailHost('namecheap-email', 'Namecheap Private Email', 'Namecheap', [
    ...mx('privateemail.com'),
    ...spf('privateemail.com'),
  ]),
  mailHost('ionos-email', 'IONOS email', 'IONOS', [
    ...mx('ionos.com', 'ionos.co.uk', 'ionos.de', 'kundenserver.de', 'perfora.net'),
    ...spf('perfora.net', 'kundenserver.de'),
  ]),
  mailHost('titan-email', 'Titan Email', 'Titan', [...mx('titan.email'), ...spf('titan.email')]),

  // Free mailboxes leave no trace on a company's own domain, so only an answer can name them.
  mailHost('gmail-free', 'Gmail (free account)', 'Google', []),
  mailHost('outlook-free', 'Outlook.com or Hotmail (free account)', 'Microsoft', []),
  mailHost('yahoo-free', 'Yahoo Mail (free account)', 'Yahoo', []),

  // Email filtering
  mailFilter('proofpoint', 'Proofpoint', 'Proofpoint', [
    ...mx('pphosted.com', 'ppe-hosted.com'),
    ...spf('pphosted.com', 'ppe-hosted.com'),
  ]),
  mailFilter('mimecast', 'Mimecast', 'Mimecast', [
    ...mx('mimecast.com', 'mimecast.co.za'),
    ...spf('mimecast.com'),
  ]),
  mailFilter('barracuda', 'Barracuda Email Protection', 'Barracuda', [
    ...mx('barracudanetworks.com'),
    ...spf('barracudanetworks.com'),
  ]),
  mailFilter('cisco-secure-email', 'Cisco Secure Email', 'Cisco', [
    ...mx('iphmx.com'),
    ...spf('iphmx.com'),
  ]),

  // Email forwarding
  mailForwarder('cloudflare-email-routing', 'Cloudflare Email Routing', 'Cloudflare', [
    ...mx('mx.cloudflare.net'),
    ...spf('_spf.mx.cloudflare.net'),
  ]),
  mailForwarder('namecheap-forwarding', 'Namecheap email forwarding', 'Namecheap', [
    ...mx('registrar-servers.com'),
    ...spf('spf.efwd.registrar-servers.com'),
  ]),
  mailForwarder('improvmx', 'ImprovMX', 'ImprovMX', [
    ...mx('improvmx.com'),
    ...spf('improvmx.com'),
  ]),

  // DNS hosting
  dnsHost('cloudflare-dns', 'Cloudflare', 'Cloudflare', ns('ns.cloudflare.com')),
  dnsHost('godaddy-dns', 'GoDaddy', 'GoDaddy', ns('domaincontrol.com')),
  dnsHost('route-53', 'Amazon Route 53', 'Amazon', [{ source: 'ns', contains: '.awsdns-' }]),
  // Google Domains customers moved to Squarespace and can still have these name servers.
  dnsHost('google-dns', 'Google or Squarespace domains', 'Google or Squarespace', ns('googledomains.com')),
  dnsHost('azure-dns', 'Microsoft Azure', 'Microsoft', [{ source: 'ns', contains: '.azure-dns.' }]),
  dnsHost('namecheap-dns', 'Namecheap', 'Namecheap', ns('registrar-servers.com')),
  dnsHost('squarespace-dns', 'Squarespace', 'Squarespace', ns('squarespacedns.com')),
  dnsHost('wix-dns', 'Wix', 'Wix', ns('wixdns.net')),
  dnsHost('wordpress-dns', 'WordPress.com', 'WordPress.com', ns('wordpress.com')),
  dnsHost('network-solutions-dns', 'Network Solutions', 'Network Solutions', ns('worldnic.com')),
  dnsHost('bluehost-dns', 'Bluehost', 'Bluehost', ns('bluehost.com')),
  dnsHost('hostgator-dns', 'HostGator', 'HostGator', ns('hostgator.com')),
  dnsHost('dreamhost-dns', 'DreamHost', 'DreamHost', ns('dreamhost.com')),
  dnsHost('siteground-dns', 'SiteGround', 'SiteGround', ns('siteground.net')),
  dnsHost('hostinger-dns', 'Hostinger', 'Hostinger', ns('dns-parking.com')),
  dnsHost('ionos-dns', 'IONOS', 'IONOS', [{ source: 'ns', contains: '.ui-dns.' }]),
  dnsHost('digitalocean-dns', 'DigitalOcean', 'DigitalOcean', ns('digitalocean.com')),
  dnsHost('vercel-dns', 'Vercel', 'Vercel', ns('vercel-dns.com')),
  dnsHost('dnsimple-dns', 'DNSimple', 'DNSimple', ns('dnsimple.com')),
  dnsHost('ns1-dns', 'NS1 Connect', 'IBM', ns('nsone.net')),
  dnsHost('porkbun-dns', 'Porkbun', 'Porkbun', ns('porkbun.com')),
  dnsHost('name-com-dns', 'Name.com', 'Name.com', ns('name.com')),

  // Services that send email as the domain
  mailSender('mailchimp', 'Mailchimp', 'Intuit', SENDS_NEWSLETTERS, NEWSLETTERS_STOP, [
    'servers.mcsv.net',
  ]),
  mailSender('mandrill', 'Mailchimp Transactional', 'Intuit', SENDS_APP_EMAIL, APP_EMAIL_STOPS, [
    'spf.mandrillapp.com',
  ]),
  mailSender('constant-contact', 'Constant Contact', 'Constant Contact', SENDS_NEWSLETTERS, NEWSLETTERS_STOP, [
    'spf.constantcontact.com',
  ]),
  mailSender('campaign-monitor', 'Campaign Monitor', 'Campaign Monitor', SENDS_NEWSLETTERS, NEWSLETTERS_STOP, [
    'createsend.com',
  ]),
  mailSender('brevo', 'Brevo', 'Brevo', SENDS_NEWSLETTERS, NEWSLETTERS_STOP, [
    'spf.brevo.com',
    'spf.sendinblue.com',
  ]),
  mailSender('hubspot', 'HubSpot', 'HubSpot', SENDS_NEWSLETTERS, NEWSLETTERS_STOP, [
    'hubspotemail.net',
  ]),
  mailSender('sendgrid', 'Twilio SendGrid', 'Twilio', SENDS_APP_EMAIL, APP_EMAIL_STOPS, [
    'sendgrid.net',
  ]),
  mailSender('mailgun', 'Mailgun', 'Sinch', SENDS_APP_EMAIL, APP_EMAIL_STOPS, ['mailgun.org']),
  mailSender('postmark', 'Postmark', 'ActiveCampaign', SENDS_APP_EMAIL, APP_EMAIL_STOPS, [
    'spf.mtasv.net',
  ]),
  mailSender('amazon-ses', 'Amazon SES', 'Amazon', SENDS_APP_EMAIL, APP_EMAIL_STOPS, [
    'amazonses.com',
  ]),
  mailSender('zendesk', 'Zendesk', 'Zendesk', SENDS_SUPPORT_EMAIL, SUPPORT_STOPS, [
    'mail.zendesk.com',
  ]),
  mailSender('freshdesk', 'Freshdesk', 'Freshworks', SENDS_SUPPORT_EMAIL, SUPPORT_STOPS, [
    'email.freshdesk.com',
  ]),
  mailSender('help-scout', 'Help Scout', 'Help Scout', SENDS_SUPPORT_EMAIL, SUPPORT_STOPS, [
    'helpscoutemail.com',
  ]),
  mailSender(
    'salesforce',
    'Salesforce',
    'Salesforce',
    'keeps customer records and sends email to customers for you',
    'Staff cannot reach customer records, and email sent from Salesforce does not go out.',
    ['_spf.salesforce.com'],
  ),
  mailSender(
    'shopify',
    'Shopify',
    'Shopify',
    'runs your online store and sends order email',
    'Customers cannot place orders, and order email does not go out.',
    ['shops.shopify.com'],
  ),

  // Source: live SPF records at _spf1.intuit.com, which Intuit's own help page lists as a sender.
  mailSender(
    'intuit',
    'Intuit (QuickBooks and others)',
    'Intuit',
    'sends invoices or other email for you',
    'Invoices and other email sent through Intuit do not go out.',
    ['intuit.com'],
  ),
  // Source: emsd1.com publishes the same sending addresses as ActiveCampaign's own record.
  mailSender('activecampaign', 'ActiveCampaign', 'ActiveCampaign', SENDS_NEWSLETTERS, NEWSLETTERS_STOP, [
    'emsd1.com',
  ]),

  // Services that asked for proof of domain ownership
  // Source: the TXT record in Klaviyo's help article on branded sending domains, and a live SPF
  // record at klaviyomail.com.
  {
    ...mailSender('klaviyo', 'Klaviyo', 'Klaviyo', SENDS_NEWSLETTERS, NEWSLETTERS_STOP, [
      'klaviyomail.com',
    ]),
    matchers: [...spf('klaviyomail.com'), { source: 'txt', prefix: 'klaviyo-site-verification=' }],
  },
  // Source: a live SPF record at mail.intercom.io.
  mailSender('intercom', 'Intercom', 'Intercom', SENDS_SUPPORT_EMAIL, SUPPORT_STOPS, [
    'mail.intercom.io',
  ]),
  // PandaDoc publishes no record that identifies it, so only an answer can name it.
  linkedApp(
    'pandadoc',
    'PandaDoc',
    'PandaDoc',
    'handles proposals and signed documents',
    'New documents cannot be sent or signed.',
    [],
  ),
  linkedApp(
    'docusign',
    'Docusign',
    'Docusign',
    'handles signed agreements',
    'New agreements cannot be sent or signed.',
    ['docusign='],
  ),
  linkedApp(
    'adobe',
    'Adobe',
    'Adobe',
    'provides Adobe apps',
    'Staff may lose access to Adobe apps and to files stored with Adobe.',
    ['adobe-idp-site-verification=', 'adobe-sign-verification='],
  ),
  linkedApp(
    'dropbox',
    'Dropbox',
    'Dropbox',
    'stores and shares files',
    'Files that are only in Dropbox cannot be opened.',
    ['dropbox-domain-verification='],
  ),
  linkedApp(
    'slack',
    'Slack',
    'Salesforce',
    'provides team chat',
    'Staff lose team chat and its message history.',
    ['slack-domain-verification='],
  ),
  linkedApp(
    'zoom',
    'Zoom',
    'Zoom',
    'provides video meetings',
    'Scheduled video meetings cannot take place there.',
    ['zoom-domain-verification=', 'ZOOM_verify_'],
  ),
  linkedApp(
    'atlassian',
    'Atlassian (Jira, Confluence)',
    'Atlassian',
    'holds project tasks and internal documents',
    'Staff cannot reach project tasks and internal documents.',
    ['atlassian-domain-verification='],
  ),
  linkedApp(
    'notion',
    'Notion',
    'Notion',
    'holds internal notes and documents',
    'Staff cannot reach notes and documents kept there.',
    ['notion-domain-verification='],
  ),
  linkedApp(
    'stripe',
    'Stripe',
    'Stripe',
    'processes card payments',
    'Card payments taken through Stripe fail.',
    ['stripe-verification='],
  ),
  linkedApp(
    'canva',
    'Canva',
    'Canva',
    'provides design tools',
    'Staff cannot open designs kept there.',
    ['canva-site-verification='],
  ),
  linkedApp(
    '1password',
    '1Password',
    '1Password',
    'stores staff passwords',
    'Staff may be unable to reach some shared passwords.',
    ['1password-site-verification='],
  ),
];
