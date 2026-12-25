---
title: Will my scanner still send email through Microsoft 365?
description: Starting in {date}, Microsoft turns off by default a password sign-in that scanners can use to send email. How to check yours, and your options.
for: Offices with no IT person, whose scanner emails documents
topic: vendor-changes
reviewed: 2026-12-24
entries: exchange-online-smtp-auth-basic-auth
status: published
---

<!--
Notes like this one never reach the site, not even in the preview.
A year or month that isn't the vendor's deadline goes in {keep: ...}, such as {keep: since 2020}.
Facts for a sentence: {date}, {other_date}, {vendor}, {product}.
Facts for a line of their own: {what_breaks}, {who_is_affected}, {what_to_do}, {other_dates}, {date_note}.
A quote below can be copied out of its note as it is, with its >.
-->

## Is my scanner affected?

It may be, if it sends email by signing in to a Microsoft 365 mailbox with a username and password. Microsoft is turning that kind of sign-in off by default.

These are Microsoft's names for the parts:

- **Exchange Online** is the email service in Microsoft 365.
- **SMTP AUTH** is a way for a device or program to send email by signing in to a mailbox.
- **Basic authentication** is signing in with a username and password.

The change is to Basic authentication for SMTP AUTH in Exchange Online. Email programs and other devices can use it too, not only scanners.

This change isn't about:

- a scanner that saves scans to a computer or a folder and doesn't email them
- a scanner that sends from a mailbox that isn't in Microsoft 365
- a scanner that already uses Microsoft's newer sign-in, called **modern authentication** or **OAuth**

It starts in {date}, and it won't reach every office at once. (A "tenant" is one customer's Microsoft 365, such as your office's.)

{date_note}

Microsoft's post doesn't say when it will reach any one office. Once the change reaches yours, email sent with this kind of sign-in can be blocked. So a scanner that still works in the first weeks may be one the change hasn't reached yet.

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

What Basic authentication is:
> Basic authentication simply means the application sends a username and password with every request, and those credentials are also often stored or saved on the device.
> source: https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/deprecation-of-basic-authentication-exchange-online
> read: 2026-12-24

What SMTP AUTH is:
> Client SMTP submission (also known as authenticated SMTP submission or SMTP AUTH): Send authenticated email using the credentials of a cloud mailbox.
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365
> read: 2026-12-24

Modern authentication works with SMTP AUTH too, and it isn't what is being turned off:
> SMTP AUTH supports modern authentication (Modern Auth) through OAuth in addition to basic authentication.
> source: https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/authenticated-client-smtp-submission
> read: 2026-12-24

What happens to email once the change arrives:
> this is a planned change to the service and blocked messages will be by design.
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24
-->

## How do I check?

Look at the scanner's email settings first. Then have an administrator open a Microsoft report that lists the mailboxes affected.

**On the scanner**

1. Open its email settings. The names differ between models, so its manual can help.
2. Find the name of the email server.
3. See whether an email address and a password are filled in. Write down the address, because the report lists addresses.

The scanner is set up for SMTP AUTH if you find what Microsoft describes here:

> Your printer is connected to the server named smtp.office365.com. You entered an email address and password for Microsoft 365 or Office 365 account/mailbox that the printer uses.
> source: https://learn.microsoft.com/en-us/troubleshoot/exchange/email-delivery/fix-issues-with-printers-scanners-and-lob-applications-that-send-email-using-off
> read: 2026-12-24

The report below shows which sign-in it uses, Basic or modern.

If the server's name ends with mail.protection.outlook.com instead, the scanner uses a way of sending that needs no sign-in. This change isn't about that.

**In Microsoft 365**

This part needs an account that is allowed to see the report, such as an Exchange administrator's.

1. Open the Exchange admin center, the website where Microsoft 365 email is managed.
2. Choose **Reports**, then **Mail flow**, then the **SMTP AUTH clients** report.
3. Set the dates to go back 90 days, the most it allows. At first it shows only the last 7 days, which can miss a scanner you rarely use.
4. Find the scanner's email address and read its **Authentication Protocol**.

**Basic Auth** means something still signs in to that mailbox with a username and password, most likely the scanner. **Modern Auth** is the newer sign-in. If the address isn't there, the scanner may not have sent anything this way in those dates.

> The report will show you the mailboxes being used by applications, devices, and workflows with basic authentication that will be affected when the rollout reaches your tenant.
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24

Other addresses can be on the list too, and the change affects those with Basic Auth in the same way. Microsoft has [a page about this report](https://learn.microsoft.com/en-us/exchange/monitoring/mail-flow-reports/mfr-smtp-auth-clients-report).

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

More from Microsoft's other pages. Each quote keeps its source: and read: lines when you copy it.

The report that lists affected mailboxes:
> The report will show you the mailboxes being used by applications, devices, and workflows with basic authentication that will be affected when the rollout reaches your tenant.
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24

Where it is:
> You can find this report at Reports > Mail Flow in the new EAC.
> source: https://learn.microsoft.com/en-us/exchange/monitoring/mail-flow-reports/mfr-smtp-auth-clients-report
> read: 2026-12-24

The column to read:
> Authentication Protocol: Values are either Basic Auth or Modern Auth. Basic Auth is TlsAuthLogin and Modern Auth is XOAUTH2.
> source: https://learn.microsoft.com/en-us/exchange/monitoring/mail-flow-reports/mfr-smtp-auth-clients-report
> read: 2026-12-24

How far back:
> You can specify a date range up to 90 days.
> source: https://learn.microsoft.com/en-us/exchange/monitoring/mail-flow-reports/mfr-smtp-auth-clients-report
> read: 2026-12-24

On the scanner:
> Your printer is connected to the server named smtp.office365.com. You entered an email address and password for Microsoft 365 or Office 365 account/mailbox that the printer uses.
> source: https://learn.microsoft.com/en-us/troubleshoot/exchange/email-delivery/fix-issues-with-printers-scanners-and-lob-applications-that-send-email-using-off
> read: 2026-12-24

If it asks for no password:
> If your printer didn't require a password for the username/email address that you entered, then your printer is trying to send email without logging on to Microsoft 365 or Office 365.
> source: https://learn.microsoft.com/en-us/troubleshoot/exchange/email-delivery/fix-issues-with-printers-scanners-and-lob-applications-that-send-email-using-off
> read: 2026-12-24

Names differ by device:
> If you're using a third-party device or application, be aware that this device or application might use different names for the settings; so, check their documentation for instructions.
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365
> read: 2026-12-24

The other server name, and why it isn't part of this change:
> Your printer is connected to a Microsoft 365 or Office 365 server whose name ends with mail.protection.outlook.com.
> source: https://learn.microsoft.com/en-us/troubleshoot/exchange/email-delivery/fix-issues-with-printers-scanners-and-lob-applications-that-send-email-using-off
> read: 2026-12-24

> Direct send and Microsoft 365 or Office 365 SMTP relay don't require a logon; consider one of these options instead.
> source: https://learn.microsoft.com/en-us/troubleshoot/exchange/email-delivery/fix-issues-with-printers-scanners-and-lob-applications-that-send-email-using-off
> read: 2026-12-24

The dates the report covers at first:
> By default, the report shows data for the last 7 days. If the report is empty, try changing the date range.
> source: https://learn.microsoft.com/en-us/exchange/monitoring/mail-flow-reports/mfr-smtp-auth-clients-report
> read: 2026-12-24

Who can see the report. Exchange Administrator is one of the roles listed under this:
> To view and use mail flow reports, you need to be a member of one of the following role groups in Exchange Online:
> source: https://learn.microsoft.com/en-us/exchange/monitoring/mail-flow-reports/mail-flow-reports
> read: 2026-12-24

-->

## What are my options?

There are two kinds. An exemption from Microsoft buys time, until {other_date}. Changing how the scanner sends is the longer-lasting choice. You can do both.

**Change how it sends**

- **Modern authentication (OAuth).** Microsoft recommends this. The scanner still sends through its mailbox, but signs in the newer way. The scanner has to support it, so check its manual or ask its maker.
- **SMTP relay.** The scanner sends through Microsoft 365 without signing in to a mailbox, to people inside and outside your office. An administrator sets up a "connector", which recognizes the scanner by a certificate or by an internet address that never changes and that only your office uses. Microsoft lists it for cases where its other ways don't work for you.
- **High Volume Email.** This reaches only people inside your organization, so it can't send scans to clients. An administrator sets up a separate account for the scanner, with pay-as-you-go billing.

The Microsoft pages we read give no end date for the first two. High Volume Email also accepts a username and password, and Microsoft has given that an end date:

> Today, we are announcing continued support for Basic Authentication in High Volume Email until September 2028.
> source: https://techcommunity.microsoft.com/blog/exchange/high-volume-email-continued-support-for-basic-authentication--other-important-up/4411197
> read: 2026-12-24

Microsoft's [setup page for scanners](https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365) also names Azure Communication Services Email (ACS Email). We left it out because Microsoft is retiring it, and advises against starting with it now:

> We recommend using the two-year retirement period to migrate existing workloads off ACS Email rather than onboarding new solutions.
> source: https://learn.microsoft.com/en-us/azure/communication-services/acs-retirement-and-breaking-changes-guide
> read: 2026-12-24

If none of these suits your scanner, our own suggestion is to save scans to a computer and attach them to an email from there.

**Get more time**

An exemption lets up to 50 of an office's mailboxes keep using Basic authentication until {other_date}. The person who asks for it needs the Global Admin or Exchange Admin role in Microsoft 365.

1. Open the "self-service diagnostic" linked in [Microsoft's reminder](https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078). It opens in the Microsoft 365 admin center.
2. Click **Run Diagnostic**.
3. Under the choice to request a new exemption, enter the scanner's email address and click **Run Tests**.

Can an administrator turn Basic authentication back on instead? Microsoft's timeline says:

> Administrators will still be able to enable it if needed.

Microsoft's reminder says this about the exemption:

> No settings available in the service grant this exemption and customers need to use the diagnostic above.

Neither post says how the two fit together, so we suggest the diagnostic. Microsoft also plans to remove Basic authentication for SMTP AUTH for good:

> Second half of 2027: Microsoft will announce the final removal date for SMTP AUTH Basic Authentication.
> source: https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835
> read: 2026-12-24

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

Also from Microsoft. The exemption diagnostic:


> Access the self-service diagnostic using: https://aka.ms/SMTPBasicAuthDiag (this will open your Microsoft 365 admin center).
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24


> To Request a new exemption, enter up to 10 mailbox UPNs or email addresses, separated by commas, and click Run Tests. You can request exemptions for up to 50 mailboxes in total.
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24

Ways to send with no mailbox password. This one can't reach outside addresses:
> Can't deliver email to external recipients (for example, recipients with Yahoo! or Gmail addresses).
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365
> read: 2026-12-24

SMTP relay (needs a connector set up by an administrator):
> Doesn't require a licensed Microsoft 365 or Office 365 mailbox to send email.
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365
> read: 2026-12-24

Who SMTP relay reaches, and how it recognizes the scanner:
> The printer can send email to people inside and outside your organization.
> source: https://learn.microsoft.com/en-us/troubleshoot/exchange/email-delivery/fix-issues-with-printers-scanners-and-lob-applications-that-send-email-using-off
> read: 2026-12-24

> An inbound connector in Microsoft 365 or Office 365 authenticates your device or application using a TLS certificate (recommended) or public IP address.
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365
> read: 2026-12-24

> If the device or application can't use a certificate for authentication, use a static IP address that isn't shared with another organization.
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365
> read: 2026-12-24

When Microsoft offers SMTP relay. Its list under this names modern authentication, High Volume Email and
Azure Communication Services Email:
> When the following methods don't work for you:
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/how-to-set-up-a-multifunction-device-or-application-to-send-email-using-microsoft-365-or-office-365
> read: 2026-12-24

High Volume Email: who it reaches, how a device signs in, and what it needs:
> HVE accounts cannot be used for external email delivery.
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/high-volume-mails-m365
> read: 2026-12-24

> High Volume Email supports both modern authentication (OAuth) and basic authentication for SMTP connections.
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/high-volume-mails-m365
> read: 2026-12-24

> As High Volume Email uses M365 pay as you go (PAYG) billing, each HVE account must be associated with a billing policy, which links the account to an Azure subscription for usage based billing.
> source: https://learn.microsoft.com/en-us/exchange/mail-flow-best-practices/high-volume-mails-m365
> read: 2026-12-24

Azure Communication Services, which ACS Email is part of, is being retired. The same page lists ACS Email as retired:
> On September 23, 2026, Microsoft announced the retirement of Azure Communication Services (ACS) as a standalone offering, effective September 30, 2028.
> source: https://learn.microsoft.com/en-us/azure/communication-services/acs-retirement-and-breaking-changes-guide
> read: 2026-12-24

The first step of the diagnostic:
> Once you click on Run Diagnostic, you will be offered two options:
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24

-->

## Who do I ask?

Start with whoever looks after your computers or email. That is our suggestion, because Microsoft doesn't say who to ask. If nobody does, try:

- **whoever set up Microsoft 365 for your office**, who may have the administrator account
- **the company that sold you the scanner or services it**, which may know what your model supports

For the person who manages Microsoft 365, you could copy this:

- "Our scanner emails documents from (its email address). Is it using Basic authentication for SMTP AUTH? If it is, can we move it to modern authentication, or to SMTP relay? Can you request Microsoft's exemption for that address, to give us time?"

For the scanner company:

- "Does our scanner, model (its name), support modern authentication (OAuth) for sending email through Microsoft 365? If it does, how do we turn it on?"

We suggest asking before the change reaches your office. Microsoft asks customers not to wait until then, and says a customer whose email is suddenly blocked can't ask for emergency help with it:

> this is a planned change to the service and blocked messages will be by design.
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24

<!--
The entry has no quote on who to ask. What it gives is who can act:
An administrator can turn it back on:
> Administrators will still be able to enable it if needed.
The customer runs the diagnostic for the exemption:
> No settings available in the service grant this exemption and customers need to use the diagnostic above.
The entry page itself tells readers to ask whoever manages their computers or email.

Microsoft has no statement on who to ask. These are the nearest.

Who can run the diagnostic:
> You need Global Admin or Exchange Admin role to run the diagnostic!
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24

Microsoft on asking early:
> Please do not wait until your tenant is affected.
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24

Don't count on an urgent fix from Microsoft:
> Customers who suddenly have their mail flow blocked (including business critical messages), will not be able to raise an urgent escalation as this is a planned change to the service and blocked messages will be by design.
> source: https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078
> read: 2026-12-24

-->
