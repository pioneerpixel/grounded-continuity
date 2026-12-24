---
title: TODO
description: TODO
for: TODO
topic: vendor-changes
reviewed:
entries: exchange-online-smtp-auth-basic-auth
status: draft
---

<!--
Notes like this one never reach the site, not even in the preview.
A year or month that isn't the vendor's deadline goes in {keep: ...}, such as {keep: since 2020}.
Facts for a sentence: {date}, {other_date}, {vendor}, {product}.
Facts for a line of their own: {what_breaks}, {who_is_affected}, {what_to_do}, {other_dates}, {date_note}.
A quote below can be copied out of its note as it is, with its >.
-->

## Is my scanner affected?

TODO: Say which scanners this is about, and which ones it isn't.

TODO: Say when it starts and how fast it spreads.

<!--
What changes. For the entry's full text: {what_breaks}
> SMTP AUTH Basic Authentication will be disabled by default for existing tenants.

Who it affects. For the entry's full text: {who_is_affected}
Only mailboxes hosted in Exchange Online:
> These settings only apply to mailboxes that are hosted in Exchange Online (Office 365 or Microsoft 365).
What SMTP AUTH is used for. Microsoft's list includes:
> Applications, reporting servers, and multifunction devices that generate and send email messages.
Microsoft's setup guide names scanners, as an example of a device that sends email:
> Network-connected scanners that send scanned documents as attachments in email messages.

When it starts: {date}. For Microsoft's account of the pace: {date_note}
> The change will begin rolling out toward the end of January 2027.

> This will be a slow, gradual rollout rather than a change applied to all tenants and traffic at once.
-->

## How do I check?

TODO: Say what to look for on the scanner.

TODO: Say what to look for in Microsoft 365.

<!--
The entry has no quote with steps for checking a scanner or a mailbox. If you give a vendor's steps,
quote them from the vendor's page, with these two lines under the quote:
> source: https://...
> read: YYYY-MM-DD

What the entry does give, to say what to look for:
It is Basic authentication for SMTP AUTH that goes off by default. Other names for SMTP AUTH:
> SMTP client email submissions (also known as authenticated SMTP submissions or SMTP AUTH) are used in the following scenarios in Office 365 and Microsoft 365:
The mailbox has to be in Exchange Online:
> These settings only apply to mailboxes that are hosted in Exchange Online (Office 365 or Microsoft 365).
-->

## What are my options?

TODO: Explain the choices in plain words.

TODO: Say which choice buys time and which one lasts.

<!--
What Microsoft recommends. For the entry's full text: {what_to_do}
> We recommend using Modern authentication (OAuth) to connect to our service.

Microsoft's alternatives to Basic authentication:
> Send email to internal recipients only: Use High Volume Email for Microsoft 365.

> Send email to internal and external recipients: Use Azure Communication Services Email.

More time, for up to 50 mailboxes, until {other_date}:
> exempt up to 50 mailboxes to continue using basic authentication until March 31, 2027.
How that exemption is given, in the same Microsoft post:
> No settings available in the service grant this exemption and customers need to use the diagnostic above.

From Microsoft's other post, the timeline. It doesn't say how this fits with the exemption above, and
neither does the entry:
> Administrators will still be able to enable it if needed.
-->

## Who do I ask?

TODO: Say who in or around the office can answer this.

TODO: Give the exact question to ask them.

<!--
The entry has no quote on who to ask. What it gives is who can act:
An administrator can turn it back on:
> Administrators will still be able to enable it if needed.
The customer runs the diagnostic for the exemption:
> No settings available in the service grant this exemption and customers need to use the diagnostic above.
The entry page itself tells readers to ask whoever manages their computers or email.
-->
