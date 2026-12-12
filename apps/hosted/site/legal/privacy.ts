/** cad.fun's Privacy Policy (`GET /privacy`), its Cookie Notice a section of it, in the Markdown `markdown.ts`
 * renders, filled in from `facts.ts`. */

import { contactList, FACTS, scope, type LegalFacts } from "./facts";

export const PRIVACY_TITLE = "Privacy Policy";

export function privacy(facts: LegalFacts = FACTS): string {
  const { operator, short, site } = facts;
  const email = facts.contact.email;
  const mail = email ? `[${email}](mailto:${email})` : "us using the details in [How to contact us](#contact)";
  const us = facts.headquarters === "United States";
  const representatives = [
    facts.euRepresentative && `- **Our Representative in the EU.** Our EU representative appointed under the EU GDPR is ${facts.euRepresentative}.`,
    facts.ukRepresentative && `- **Our Representative in the UK.** Our UK representative appointed under the UK GDPR is ${facts.ukRepresentative}.`,
  ].filter(Boolean).join("\n");
  return `
${scope("This Privacy Policy")}

**California Notice at Collection/State Privacy Rights Notice**: See the
[State privacy rights notice](#state-privacy-rights) section below for important information about your rights under
applicable state privacy laws.

${operator} ("**${short}**," "**we**", "**us**" or "**our**") provides ${facts.description}. This Privacy Policy
describes how ${short} processes personal information that we collect through our digital or online properties or
services that link to this Privacy Policy (including as applicable, our website, mobile application, and social media
pages) as well as our marketing activities, live events and other activities described in this Privacy Policy
(collectively, the "**Service**").

**NOTICE TO EUROPEAN USERS:** Please see the [Notice to European users](#european-users) section for additional
information for individuals located in the European Economic Area or United Kingdom (which we refer to as "Europe",
and "European" should be understood accordingly) below.

**Index**

- [Personal information we collect](#personal-information-we-collect)
- [Tracking & other technologies](#tracking-technologies)
- [How we use your personal information](#how-we-use)
- [Retention](#retention)
- [How we share your personal information](#how-we-share)
- [Your choices](#your-choices)
- [Other sites and services](#other-sites)
- [Security](#security)
- [International data transfer](#international-transfer)
- [Children](#children)
- [Changes to this Privacy Policy](#changes)
- [How to contact us](#contact)
- [State privacy rights notice](#state-privacy-rights)
- [Notice to European users](#european-users)
- [Cookie Notice](#cookies)

## Personal information we collect {#personal-information-we-collect}

### Information you provide to us {#information-you-provide}

Personal information you may provide to us through the Service or otherwise includes:

- **Contact data**, such as your first and last name, salutation, email address, billing and mailing addresses, professional title and company name, and phone number.
- **Demographic data**, such as your city, state, country of residence, postal code, and age.
- **Profile data**, such as the name, email address and sign-in methods associated with the online account you establish on the Service, date of birth, redemption code, biographical details, photograph or picture, links to your profiles on social networks, interests, preferences, information about your participation in our contests, promotions, or surveys, and any other information that you add to your account profile.
- **Communications data** based on our exchanges with you, including when you contact us through the Service, social media, or otherwise.
- **Transactional data**, such as information relating to or needed to complete your orders on or through the Service, including order numbers and transaction history.
- **Marketing data**, such as your preferences for receiving our marketing communications and details about your engagement with them.
- **User-generated content and input data**, such as CAD models, their source code and the other files you upload, build, export or share, photos, images, music, videos, comments, questions, messages, works of authorship, and other content or information that you generate, transmit, or otherwise make available on the Service, as well as associated metadata. Metadata includes information on how, when, where and by whom a piece of content was collected and how that content has been formatted or edited. Metadata also includes information that users can add or can have added to their content, such as keywords, geographical or location information, and other similar data.
- **Relationship data**, such as family or other relationships to third parties whose personal information you may provide to us.
- **Financial data**, such as your stated income, economic standing, financial account numbers or payment card information.
- **Government-issued identification number data**, such as national identification number (e.g., Social Security Number, tax identification number, passport number), state or local identification number (e.g., driver's license or state ID number), and an image of the relevant identification card.
- **Payment data** needed to complete transactions, including payment card information or bank account number.
- **Promotion data**, including information you share when you enter a competition, promotion or complete a survey. Please note that if you participate in a sweepstakes, contest or giveaway through the Service, we may ask you for your Contact Data to notify you if you win or not, to verify your identity, determine your eligibility, and/or to send you prizes. In some situations, we may need additional information as a part of the entry process, such as a prize selection choice. These sweepstakes and contests are voluntary. We recommend that you read the rules and other relevant information for each sweepstakes and contest that you enter.
- **Other data** not specifically listed here, which we will use as described in this Privacy Policy or as otherwise disclosed at the time of collection.

### Third-party sources {#third-party-sources}

We may combine personal information we receive from you with personal information falling within one of the
categories identified above that we obtain from other sources, such as:

- **Public sources**, such as government agencies, public records, social media platforms, and other publicly available sources.
- **Data providers**, such as information services and data licensors.
- **Partners**, such as marketing partners and event co-sponsors.
- **Customers.**
- **Service providers** that provide services on our behalf or help us operate the Service or our business.
- **Business transaction partners**. We may receive personal information in connection with an actual or prospective business transaction. For example, we may receive your personal information from an entity we acquire or are acquired by, a successor, or assignee or any party involved in a business transaction such as a merger, acquisition, sale of assets, or similar transaction, and/or in the context of an insolvency, bankruptcy, or receivership.
- **Third-party services**, such as GitHub and Google, that you use to log into, or otherwise link to, your Service account. This data may include your username, profile picture and other information associated with your account on that third-party service that is made available to us based on your account settings on that service.

### Automatic data collection {#automatic-data-collection}

We, our service providers, and our business partners may automatically log information about you, your computer or
mobile device, and your interaction over time with the Service, our communications and other online services, such
as:

- **Device data**, such as your computer or mobile device's operating system type and version, manufacturer and model, browser type, screen resolution, RAM and disk size, CPU usage, device type (e.g., phone, tablet), IP address, unique identifiers (including identifiers used for advertising purposes), language settings, mobile device carrier, radio/network information (e.g., Wi-Fi, LTE, 3G), and general location information such as city, state or geographic area. When you sign in from a command-line tool, this includes the name your computer gives itself, the name and version of the tool, and the city, country and IP address the request came from. We show these to you on the page where you approve that sign-in, so you can tell it is yours, and keep them only until you answer or the sign-in's code expires, 10 minutes at most.
- **Online activity data**, such as pages or screens you viewed, how long you spent on a page or screen, the website you visited before browsing to the Service, navigation paths between pages or screens, information about your activity on a page or screen, access times and duration of access, and whether you have opened our emails or clicked links within them.
- **Location data** when you authorize the Service to access your device's location.
- **Communication interaction data** such as your interactions with our email, text or other communications (e.g., whether you open and/or forward emails) - we may do this through use of pixel tags (which are also known as clear GIFs), which may be embedded invisibly in our emails.

For more information concerning our automatic collection of data, please see the
[Tracking & other technologies](#tracking-technologies) section below.

### Data about others {#data-about-others}

We may offer features that help users invite their friends or contacts to use the Service, and we may collect contact
details about these invitees so we can deliver their invitations. Please do not refer someone to us or share their
contact details with us unless you have their permission to do so.

## Tracking & other technologies {#tracking-technologies}

**Cookies and other technologies**. Some of our automatic data collection is facilitated by cookies and other
technologies. For more information, see our [Cookie Notice](#cookies).

**Chat and other artificial intelligence ("AI") technologies**, such as the AI agents and other apps that you choose
to connect to the Service (for example, through its MCP server), to input your prompts and other data and to act on
your content on your behalf. The providers of those apps and other third parties may access and use information about
your activity on the Service and other personal information you share through those apps or within inputs, for the
purposes described in their own privacy policies.

For information concerning your choices with respect to the use of tracking technologies, see the
[Your choices](#cookie-choices) section of our Cookie Notice.

## How we use your personal information {#how-we-use}

We may use your personal information for the following purposes or as otherwise described at the time of collection:

### Service delivery and operations {#service-delivery}

We may use your personal information to:

- provide the Service;
- enable security features of the Service;
- establish and maintain your user profile on the Service;
- facilitate your invitations to friends who you want to invite to join the Service;
- facilitate social features of the Service, such as identifying and suggesting connections with other users of the Service and providing chat or messaging functionality;
- communicate with you about the Service, including by sending Service-related announcements, updates, security alerts, and support and administrative messages;
- communicate with you about events or contests in which you participate; and
- provide support for the Service, and respond to your requests, questions and feedback.

### Service personalization {#service-personalization}

We may use your personal information to:

- understand your needs and interests;
- personalize your experience with the Service and our Service-related communications; and
- remember your selections and preferences as you navigate webpages.

### Service improvement and analytics {#service-improvement}

We may use your personal information to analyze your usage of the Service, improve the Service, improve the rest of
our business, help us understand user activity on the Service, including which pages are most and least visited and
how visitors move around the Service, as well as user interactions with our emails, and to develop new products and
services. For more information on analytics, see our [Cookie Notice](#cookies).

### Marketing and advertising {#marketing}

We, our service providers and our third-party advertising partners may collect and use your personal information for
marketing and advertising purposes:

- **Direct marketing.** We may send you direct marketing communications and may personalize these messages based on your needs and interests. You may opt out of our marketing communications as described in the [Opt-out of communications](#your-choices) section below.
- **Interest-based advertising.** We, our service providers, and third-party advertising partners may use cookies and other technologies to collect information about your interaction (including the data described in the automatic data collection section above) with the Service, our communications and other online services over time, and use that information to serve online ads that we or they think will interest you. This is called interest-based advertising. We may also share information about our users with these companies to facilitate interest-based advertising to those or similar users on other online platforms. You can learn more about your choices for limiting interest-based advertising in the [Your choices](#cookie-choices) section of our Cookie Notice.

### Events, promotions and contests {#events}

We may use your personal information to:

- administer promotions and contests
- communicate with you about promotions or contests in which you participate
- contact or market to you after collecting your personal information at an event

### Compliance and protection {#compliance}

We may use your personal information to:

- comply with applicable laws, lawful requests, and legal process, such as to respond to subpoenas, investigations or requests from government authorities;
- protect our, your or others' rights, privacy, safety or property (including by making and defending legal claims);
- audit our internal processes for compliance with legal and contractual requirements or our internal policies;
- enforce the terms and conditions that govern the Service; and
- prevent, identify, investigate and deter fraudulent, harmful, unauthorized, unethical or illegal activity, including cyberattacks and identity theft.

### Data sharing in the context of corporate events {#corporate-events}

We may share certain personal information in the context of actual or prospective corporate events - for more
information, see [How we share your personal information](#how-we-share), below.

### To create aggregated, de-identified and/or anonymized data {#de-identified-data}

We may create aggregated, de-identified and/or anonymized data from your personal information and other individuals
whose personal information we collect. We make personal information into de-identified and/or anonymized data by
removing information that makes the data identifiable to you and we will not attempt to reidentify any such data. We
may use this aggregated, de-identified and/or anonymized data and share it with third parties for our lawful business
purposes, including analyzing and improving the Service and promoting our business, and to train our AI models and for
other machine learning purposes. See the [Your choices](#your-choices) section, below, for information concerning
choices you may have to opt-out of use of your personal information for AI training purposes.

### Further uses {#further-uses}

In some cases, we may use your personal information for further uses, in which case we will ask for your consent to
use your personal information for those further purposes if they are not compatible with the initial purpose for
which information was collected.

## Retention {#retention}

We generally retain personal information to fulfill the purposes for which we collected it, including for the
purposes of satisfying any legal, accounting, or reporting requirements, establishing or defending legal claims, or for
fraud prevention purposes. To determine the appropriate retention period for personal information, we may consider
factors such as the amount, nature, and sensitivity of the personal information, the potential risk of harm from
unauthorized use or disclosure of your personal information, the purposes for which we process your personal
information and whether we can achieve those purposes through other means, and the applicable legal requirements.

When we no longer require the personal information we have collected about you, we may either delete it, anonymize it,
or isolate it from further processing.

## How we share your personal information {#how-we-share}

We may share your personal information with the following parties (or as otherwise described in this Privacy Policy,
in other applicable notices, or at the time of collection).

- **Affiliates.** Our corporate parent, subsidiaries, and affiliates.
- **Service providers.** Third parties that provide services on our behalf or help us operate the Service or our business (such as hosting, information technology, customer support, email delivery, marketing, consumer research and website analytics). For example, Amazon Web Services, Inc. hosts the Service, stores its data and delivers its email.
- **Payment processors**. Any payment card information you use to make a purchase on the Service is collected and processed directly by our payment processors.
- **Advertising partners.** Third-party advertising companies for the interest-based advertising purposes described above.
- **Third parties designated by you.** We may share your personal information with third parties where you have instructed us or provided your consent to do so, such as the apps and AI agents you allow to access your account.
- **Partners.** Third parties with whom we partner, including parties with whom we co-sponsor events or promotions, with whom we jointly offer products or services, or whose products or services may be of interest to you.
- **Linked third-party services**. If you log into the Service with, or otherwise link your Service account to, a social media or other third-party service, such as GitHub or Google, we may share your personal information with that third-party service. The third party's use of the shared information will be governed by its privacy policy and the settings associated with your account with the third-party service.
- **Professional advisors.** Professional advisors, such as lawyers, auditors, bankers and insurers, in the course of the professional services that they render to us.
- **Authorities and others.** Law enforcement, government authorities, and private parties, as we believe in good faith to be necessary or appropriate for the Compliance and protection purposes described above.
- **Business transferees**. We may disclose personal information in the context of actual or prospective business transactions (e.g., investments in ${short}, financing of ${short}, public stock offerings, or the sale, transfer or merger of all or part of our business, assets or shares). For example, we may need to share certain personal information with prospective counterparties and their advisers. We may also disclose your personal information to an acquirer, successor, or assignee of ${short} as part of any merger, acquisition, sale of assets, or similar transaction, and/or in the event of an insolvency, bankruptcy, or receivership in which personal information is transferred to one or more third parties as one of our business assets.
- **Other users and the public.** Your profile and other user-generated content and input data may be visible to other users of the Service and the public. For example, other users of the Service or the public may have access to your information if you chose to make your profile or other personal information available to them through the Service, such as when you share a file by link, provide comments, reviews, survey responses, or share other content. This information can be seen, collected and used by others, including being cached, copied, screen captured or stored elsewhere by others (e.g., search engines), and we are not responsible for any such use of this information.

## Your choices {#your-choices}

In this section, we describe the rights and choices available to all users. Users who are located in certain U.S.
states and Europe can find additional information about their rights below.

- **Access or update your information.** If you have registered for an account with us through the Service, you may review and update certain account information by logging into the account.
- **Opt-out of communications.** You may opt out of marketing-related emails by following the opt-out or unsubscribe instructions at the bottom of the email, or by contacting us. Please note that if you choose to opt out of marketing-related emails, you may continue to receive service-related and other non-marketing emails.
- **Training data.** As set out in the [How we use your personal information](#how-we-use) section, we may use your personal information, provided it is aggregated, de-identified and/or anonymized, to train our AI models and for other machine learning purposes. This helps improve the Service. If you would like to opt-out of our processing of your personal information for this purpose, please contact ${mail}.
- **Cookies and other technologies**. For information about cookies and other technologies employed by the Service and how to control them, see our [Cookie Notice](#cookies).
- **Blocking images/clear gifs:** Most browsers and devices allow you to configure your device to prevent images from loading. To do this, follow the instructions in your particular browser or device settings.
- **Do Not Track.** Some Internet browsers may be configured to send "Do Not Track" signals to the online services that you visit. We currently do not respond to "Do Not Track" signals. To find out more about "Do Not Track," please visit [allaboutdnt.com](https://allaboutdnt.com).
- **Declining to provide information.** We need to collect personal information to provide certain services. If you do not provide the information we identify as required or mandatory, we may not be able to provide those services.
- **Linked third-party platforms.** If you choose to connect to the Service through your social media account or other third-party platform, you may be able to use your settings in your account with that platform to limit the information we receive from it. If you revoke our ability to access information from a third-party platform, that choice will not apply to information that we have already received from that third party.
- **Delete your content or close your account.** You can choose to delete certain content through your account. If you wish to close your account, you can delete it from your [account page](/account), or contact ${mail}.

## Other sites and services {#other-sites}

The Service may contain links to websites, mobile applications, and other online services operated by third parties.
In addition, our content may be integrated into web pages or other online services that are not associated with us.
These links and integrations are not an endorsement of, or representation that we are affiliated with, any third
party. We do not control websites, mobile applications or online services operated by third parties, and we are not
responsible for their actions. We encourage you to read the privacy policies of the other websites, mobile
applications and online services you use.

## Security {#security}

We employ technical, organizational and physical safeguards designed to protect the personal information we collect.
However, security risk is inherent in all internet and information technologies and we cannot guarantee the security
of your personal information.

## International data transfer {#international-transfer}

${us ? "We are headquartered in the United States and may use service providers that operate in other countries."
    : "We may use service providers that operate in the United States and other countries."} Your personal information
may be transferred to the United States or other locations where privacy laws may not be as protective as those in
your state, province, or country.

Users in Europe should read the important information provided in the [Notice to European users](#transfers-outside-europe)
about transfer of personal information outside of Europe.

## Children {#children}

The Service is not intended for use by anyone under ${facts.minimumAge} years of age. If you are a parent or guardian
of a child from whom you believe we have collected personal information in a manner prohibited by law, please contact
us. If we learn that we have collected personal information through the Service from a child without the consent of
the child's parent or guardian as required by law, we will comply with applicable legal requirements to delete the
information.

## Changes to this Privacy Policy {#changes}

We reserve the right to modify this Privacy Policy at any time. If we make material changes to this Privacy Policy, we
will notify you by updating the date of this Privacy Policy and posting it on the Service or other appropriate means.
Any modifications to this Privacy Policy will be effective upon our posting the modified version (or as otherwise
indicated at the time of posting). In all cases, your use of the Service after the effective date of any modified
Privacy Policy indicates your acknowledging that the modified Privacy Policy applies to your interactions with the
Service and our business.

## How to contact us {#contact}

If you have questions about our practices or if you would like to exercise any privacy related right that may be
available to you, please contact us via one of the methods listed below.

${contactList(facts)}

## State privacy rights notice {#state-privacy-rights}

Except as otherwise provided, this section applies to residents of U.S. states to the extent they have privacy laws
applicable to us that grant their residents the rights described below (collectively the "**State Privacy Laws**").

This section describes how we collect, use, and share Personal Information of residents of these states and the
rights these users may have with respect to their Personal Information. Please note that not all rights listed below
may be afforded to all users and that if you are not a resident of one of these states listed above, you may not be
able to exercise these rights. In addition, **we may not be able to process your request if you do not provide us with
sufficient detail to allow us to confirm your identity or understand and respond to it. For example, we may ask you to
make your request from the email address associated with your account, or to confirm that address.**

For purposes of this section, the term "**Personal Information**" has the meaning given to "personal data", "personal
information" or other similar terms and "**Sensitive Personal Information**" has the meaning given to "sensitive
personal information," "sensitive data", or other similar terms in the State Privacy Laws, except that in neither
case does such term include information exempted from the scope of the State Privacy Laws. In some cases, we may
provide a different privacy notice to certain categories of residents of these states, in which case that notice will
apply instead of this section.

**Your privacy rights.** The State Privacy Laws may provide residents with some or all of the rights listed below.
However, these rights are not absolute and some State Privacy Laws do not provide these rights to their residents.
Therefore, we may decline your request in certain cases as permitted by law.

**Information.** You can request the following information about how we have collected and used your Personal
Information:

- The categories of Personal Information that we have collected.
- The categories of sources from which we collected Personal Information.
- The business or commercial purpose for collecting and/or selling Personal Information.
- The categories of third parties with which we share Personal Information.
- The categories of Personal Information that we sold or disclosed for a business purpose.
- The categories of third parties to whom the Personal Information was sold or disclosed for a business purpose.

**Access**. You can request a copy of the Personal Information that we have collected about you.

**Appeal.** You can appeal our denial of any request validly submitted.

**Correction.** You can ask us to correct inaccurate Personal Information that we have collected about you.

**Deletion.** You can ask us to delete the Personal Information that we have collected from you.

**Opt-out.**

- **Opt-out of certain processing for targeted advertising purposes.** We may process Personal Information for targeted advertising purposes. You can opt-out of certain processing of personal information for targeted advertising purposes.
- **Opt-out of or appeal profiling/automated decision making.** We do not use your Personal Information to engage in profiling or to perform automated decision-making that results in significant financial impacts, significant impacts on housing, education, employment, health care, or criminal justice, or similarly significant impacts.
- **Opt-out of other sales of personal data.** You can opt-out of other sales of your Personal Information.

**Consumers under 16.** We do not have actual knowledge that we collect, sell or share the personal information of
consumers under 16 years of age.

**Sensitive Personal Information.** While we process certain categories of Sensitive Personal Information as described
in this Privacy Policy, we do not process Sensitive Personal Information for the purpose of inferring characteristics
about consumers under the CCPA.

**Nondiscrimination.** You are entitled to exercise the rights described above free from discrimination as prohibited
by the State Privacy Laws.

**Exercising your right to opt-out of the "sale" or "sharing" of your Personal Information.** We do not sell personal
information for money. Like many companies, we may use services that help deliver interest-based ads to you as
described above. The State Privacy Laws may classify our use of some of these services as "selling" or "sharing" your
Personal Information with the advertising partners that provide the services. You can submit requests to opt-out of
tracking for targeted advertising purposes or other sales of Personal Information via email to ${mail}, or by
broadcasting the Global Privacy Control ("GPC") signal. We honor GPC signals as valid opt-out requests for the sale or
sharing of Personal Information, as required by applicable law. When we detect a GPC signal from your browser, we will
treat it as a request to opt out of the sale or sharing of your Personal Information. For more information about GPC,
visit [globalprivacycontrol.org](https://globalprivacycontrol.org).

**Exercising other state privacy rights.** You may submit requests to exercise any of the other state privacy rights
listed above via email to ${mail}.

**Verification of Identity; Authorized agents.** We may need to verify your identity in order to process your
information/know, access, appeal, correction, or deletion requests and reserve the right to confirm your residency. To
verify your identity, we may require government identification, a declaration under penalty of perjury, or other
information, where permitted by law.

Under some State Privacy Laws, you may enable an authorized agent to make a request on your behalf. However, we may
need to verify your authorized agent's identity and authority to act on your behalf. We may require a copy of a valid
power of attorney given to your authorized agent pursuant to applicable law. If you have not provided your agent with
such a power of attorney, we may ask you to take additional steps permitted by law to verify that your request is
authorized, such as by providing your agent with written and signed permission to exercise your State Privacy Laws
rights on your behalf, the information we request to verify your identity, and confirmation that you have given the
authorized agent permission to submit the request.

**Information practices**. The following describes our practices currently and during the past 12 months:

- **Sources and purposes**. We collect all categories of personal information from the sources and use them for the business/commercial purposes described above in the Privacy Policy.
- **Retention**. The criteria for deciding how long to retain personal information is generally based on whether such period is sufficient to fulfill the purposes for which we collected it as described in this notice, including complying with our legal obligations.
- **Deidentification**. We do not attempt to reidentify deidentified information derived from personal information, except for the purpose of testing whether our deidentification processes comply with applicable law.

**Personal information that we collect, use and disclose.** We have summarized the Personal Information we collect,
the purposes for which we collect it and the third parties to whom we may disclose it by reference below to both the
categories defined in the ["Personal information we collect"](#personal-information-we-collect) section of this Privacy
Policy above and the categories of Personal Information specified in the CCPA (Cal. Civ. Code §1798.140). This chart
describes our practices currently and during the 12 months preceding the effective date of this Privacy Policy.
Information you voluntarily provide to us, such as in free-form webforms, may contain other categories of personal
information not described below.

| Personal Information ("PI") we collect | CCPA statutory category | Purposes | Categories of third parties to whom we "disclose" PI for a business purpose | Categories of third parties to whom we "sell" or "share" PI |
| --- | --- | --- | --- | --- |
| Contact data | Identifiers; personal information categories listed in Cal. Civ. Code §1798.80(e) | Service delivery and operations; Compliance and protection | Service providers; Linked third-party services; Professional advisors; Authorities and others; Business transferees | None |
| Profile data | Identifiers; Sensitive Personal Information (account log-in) | Service delivery and operations; Compliance and protection | Service providers; Third parties designated by you; Professional advisors; Authorities and others; Business transferees | None |
| User-generated content and input data | Any category, depending on what you include in your content | Service delivery and operations; Compliance and protection | Service providers; Third parties designated by you; Other users and the public, where you share it; Authorities and others; Business transferees | None |
| Communications data | Identifiers; personal information categories listed in Cal. Civ. Code §1798.80(e) | Service delivery and operations; Compliance and protection | Service providers; Professional advisors; Authorities and others; Business transferees | None |
| Device data | Identifiers; Internet or other electronic network activity information | Service delivery and operations; Compliance and protection | Service providers; Authorities and others; Business transferees | None |
| Online activity data | Internet or other electronic network activity information | Service delivery and operations; Service improvement and analytics; Compliance and protection | Service providers; Authorities and others; Business transferees | None |

**Additional information for California residents.**

**Shine the light law.** Under California's Shine the Light law (California Civil Code Section 1798.83), California
residents may ask companies with whom they have formed a business relationship primarily for personal, family or
household purposes to provide the names of third parties to which they have disclosed certain personal information (as
defined under the Shine the Light law) during the preceding calendar year for their own direct marketing purposes, and
the categories of personal information disclosed. You may send us requests for this information to ${mail}. In your
request, you must include the statement "Shine the Light Request," and provide your first and last name and mailing
address and certify that you are a California resident. We reserve the right to require additional information to
confirm your identity and California residency. Please note that we will not accept requests via telephone, mail, or
facsimile, and we are not responsible for notices that are not labeled or sent properly, or that do not have complete
information.

**Additional information for Nevada residents.** Nevada residents have the right to opt-out of the sale of certain
personal information for monetary consideration. While we do not currently engage in such sales, if you are a Nevada
resident and would like to make a request to opt out of any potential future sales, please email ${mail}.

**Contact Us.** If you have questions or concerns about our privacy policies or information practices, please contact
us using the contact details set forth in the [How to contact us](#contact) section above.

## Notice to European users {#european-users}

### General {#european-general}

**Where this Notice to European users applies.** The information provided in this "Notice to European users" section
applies only to individuals in the United Kingdom and the European Economic Area (i.e., "Europe" as defined at the top
of this Privacy Policy).

**Personal information.** References to "personal information" in this Privacy Policy should be understood to include
a reference to "personal data" (as defined in the GDPR) - i.e., information about individuals from which they are
either directly identified or can be identified.

**Controller.** ${operator} is the controller in respect of the processing of your personal information covered by
this Privacy Policy for purposes of European data protection legislation (i.e., the EU General Data Protection
Regulation and the so-called 'UK GDPR' (as and where applicable, the "GDPR")). See the
[How to contact us](#contact) section above for our contact details.
${representatives ? `
**Our GDPR Representatives.** We have appointed the following representatives in Europe as required by the GDPR - you
can also contact them directly should you wish:

${representatives}
` : ""}${facts.dataProtectionOfficer ? `
**Our Data Protection Officer.** We have appointed a "Data Protection Officer", this is a person who is responsible for
independently overseeing and advising us in relation to our compliance with the GDPR (including compliance with the
practices described in this Privacy Policy). If you want to contact our Data Protection Officer directly, you can
email: ${facts.dataProtectionOfficer}
` : ""}
### Our legal bases for processing {#legal-bases}

In respect of each of the purposes for which we use your personal information, the GDPR requires us to ensure that we
have a "legal basis" for that use.

Our legal bases for processing your personal information described in this Privacy Policy are listed below.

- Where we need to perform a contract, we are about to enter into or have entered into with you ("**Contractual Necessity**").
- Where it is necessary for our legitimate interests and your interests and fundamental rights do not override those interests ("**Legitimate Interests**"). More detail about the specific legitimate interests pursued in respect of each Purpose we use your personal information for is set out in the table below.
- Where we need to comply with a legal or regulatory obligation ("**Compliance with Law**").
- Where we have your specific consent to carry out the processing for the Purpose in question ("**Consent**").

We have set out below, in a table format, the legal bases we rely on in respect of the relevant Purposes for which we
use your personal information - for more information on these Purposes and the data types involved, see
[How we use your personal information](#how-we-use).

| Purpose | Categories of personal information involved | Legal basis |
| --- | --- | --- |
| Service delivery and operations | Contact data; Demographic data; Profile data; Communications data; Transactional data; User-generated content and input data; Relationship data; Payment data; Data from Third Party Services; Device data | Contractual Necessity. |
| Security | Contact data; Device data; Online activity data; Location data | Compliance with Law. Legitimate Interests. We have a legitimate interest in ensuring the ongoing security and proper operation of our Service and associated IT services, systems, and networks. |
| Service improvement and analytics | Contact data; Demographic data; Profile data; Device data; Online activity data; Location data; Communication interaction data | Legitimate Interests. We have a legitimate interest in providing you with a good service, which is personalised to you and that remembers your selections and preferences. Consent, in respect of any optional cookies used for this purpose. |
| Direct marketing | Contact data; Demographic data; Profile data; Communications data; Transactional data; Marketing data; Communication interaction data | Legitimate Interests. We have a legitimate interest in promoting our operations and goals as an organisation and sending marketing communications for that purpose. Consent, in circumstances or in jurisdictions where consent is required under applicable data protection laws to the sending of any given marketing communications. |
| Interest-based advertising | Demographic data; Device data; Online activity data; Location data | Consent. |
| Events, promotions and contests | Promotion data; Contact data; Demographic data; Profile data; Communications data | Contractual Necessity to administer the promotions and contests in accordance with the terms or rules thereof (including communicating with you as and where necessary). In respect of promoting these promotions and contests: Legitimate Interests - we have a legitimate interest in promoting these promotions and contests, including associated publicising of our business and operations; Consent - in circumstances or in jurisdictions where consent is required under applicable data protection laws to the sending of any given promotional communications. |
| Compliance and protection | Contact data; Demographic data | Compliance with Law. Legitimate Interests. Where Compliance with Law is not applicable, we and any relevant third parties have a legitimate interest in participating in, supporting, and following legal process and requests, including through co-operation with authorities. We and any relevant third parties may also have a legitimate interest of ensuring the protection, maintenance, and enforcement of our and their rights, property, and/or safety. |
| Data sharing in the context of corporate events | Any and all data types relevant in the circumstances | Legitimate Interests. We and any relevant third parties have a legitimate interest in providing information to relevant third parties who are involved in an actual or prospective corporate event (including to enable them to investigate - and, where relevant, to continue to operate - all or relevant part(s) of our operations). However, we would always look to take steps to minimize the amount and sensitivity of any personal information shared in these contexts where possible and appropriate. |
| Research and development; to create aggregated, de-identified and/or anonymized data | Any and all data types relevant in the circumstances | Legitimate Interests. We have legitimate interest, and believe it is also in your interests, that we are able to take steps to ensure that our Services operate as intended. |
| Further uses | Any and all data types relevant in the circumstances | The original legal basis relied upon, if the relevant further use is compatible with the initial purpose for which the Personal Information was collected. Consent, if the relevant further use is not compatible with the initial purpose for which the personal information was collected. |

### Retention {#european-retention}

We retain personal information for as long as necessary to fulfil the purposes for which we collected it, including
for the purposes of satisfying any legal, accounting, or reporting requirements, establishing or defending legal
claims, or for Compliance and protection purposes.

To determine the appropriate retention period for personal information, we consider the amount, nature, and
sensitivity of the personal information, the potential risk of harm from unauthorized use or disclosure of your
personal information, the purposes for which we process your personal information and whether we can achieve those
purposes through other means, and the applicable legal requirements.

When we no longer require the personal information we have collected about you, we will either delete or anonymize it
or, if this is not possible (for example, because your personal information has been stored in backup archives), then
we will securely store your personal information and isolate it from any further processing until deletion is
possible. If we anonymize your personal information (so that it can no longer be associated with you), we may use this
information indefinitely without further notice to you.

### Other info {#european-other-info}

**No sensitive personal information.** We ask that you not provide us with any sensitive personal information (e.g.,
social security numbers, information related to racial or ethnic origin, political opinions, religion or other
beliefs, health, biometrics or genetic characteristics, criminal background or trade union membership) on or through
the services, or otherwise to us. If you provide us with any sensitive personal information to us when you use the
services, you must consent to our processing and use of such sensitive personal information in accordance with this
Privacy Policy. If you do not consent to our processing and use of such sensitive personal information, you must not
submit such sensitive personal information through our services.

**No Automated Decision-Making and Profiling.** As part of the Service, we do not engage in automated decision-making
and/or profiling, which produces legal or similarly significant effects.

### Your rights {#european-rights}

**General.** European data protection laws give you certain rights regarding your personal information. If you are
located in Europe, you may ask us to take the following actions in relation to your personal information that we hold:

- **Access.** Provide you with information about our processing of your personal information and give you access to your personal information.
- **Correct.** Update or correct inaccuracies in your personal information.
- **Delete.** Delete your personal information where there is no good reason for us continuing to process it - you also have the right to ask us to delete or remove your personal information where you have exercised your right to object to processing (see below).
- **Transfer.** Transfer a machine-readable copy of your personal information to you or a third party of your choice.
- **Restrict.** Restrict the processing of your personal information, for example if you want us to establish its accuracy or the reason for processing it.
- **Object.** Object to our processing of your personal information where we are relying on Legitimate Interests - you also have the right to object where we are processing your personal information for direct marketing purposes.
- **Withdraw Consent.** When we use your personal information based on your consent, you have the right to withdraw that consent at any time.

**Exercising These Rights.** You may submit these requests by email to ${mail}${facts.contact.postal ? " or our postal address provided above" : ""}. We may request
specific information from you to help us confirm your identity and process your request. Whether or not we are
required to fulfill any request you make will depend on a number of factors (e.g., why and how we are processing your
personal information), if we reject any request you may make (whether in whole or in part) we will let you know our
grounds for doing so at the time, subject to any legal restrictions.

**Your Right to Lodge a Complaint with your Supervisory Authority.** In addition to your rights outlined above, if you
are not satisfied with our response to a request you make, or how we process your personal information, you can make
a complaint to the data protection regulator in your habitual place of residence.

For users in the European Economic Area - the contact information for the data protection regulator in your place of
residence can be found here: [edpb.europa.eu](https://edpb.europa.eu/about-edpb/about-edpb/members_en).

For users in the UK - the contact information for the UK data protection regulator is below: The Information
Commissioner's Office, Water Lane, Wycliffe House, Wilmslow - Cheshire SK9 5AF. Tel. +44 303 123 1113. Website:
[ico.org.uk](https://ico.org.uk).

### Data Processing outside Europe {#transfers-outside-europe}

${us ? "We are a U.S.-based company and many of our service providers, advisers, partners or other recipients of data are also based in the U.S. This means that, if you use the Service, your personal information will necessarily be accessed and processed in the U.S."
    : "Many of our service providers, advisers, partners or other recipients of data are based in the U.S. This means that, if you use the Service, your personal information may be accessed and processed in the U.S."}
It may also be provided to recipients in other countries outside Europe.

It is important to note that the US is not the subject of an 'adequacy decision' under the GDPR - basically, this
means that the U.S. legal regime is not considered by relevant European bodies to provide an adequate level of
protection for personal information, which is equivalent to that provided by relevant European laws.

Where we share your personal information with third parties who are based outside Europe, we try to ensure a similar
degree of protection is afforded to it by making sure one of the following mechanisms is implemented:

- **Transfers to territories with an adequacy decision.** We may transfer your personal information to countries or territories whose laws have been deemed to provide an adequate level of protection for personal information by the European Commission or UK Government (as and where applicable) (from time to time).
- **Transfers to territories without an adequacy decision.** We may transfer your personal information to countries or territories whose laws have not been deemed to provide such an adequate level of protection (e.g., the U.S., see above). However, in these cases:
  - we may use specific appropriate safeguards, which are designed to give personal information effectively the same protection it has in Europe - for example, standard-form contracts approved by relevant authorities for this purpose; or
  - in limited circumstances, we may rely on an exception, or 'derogation', which permits us to transfer your personal information to such country despite the absence of an 'adequacy decision' or 'appropriate safeguards' - for example, reliance on your explicit consent to that transfer.

You may contact us if you want further information on the specific mechanism used by us when transferring your
personal information out of Europe. You may have the right to receive a copy of the appropriate safeguards under which
your personal information is transferred by contacting us at ${mail}.

## Cookie Notice {#cookies}

This Cookie Notice explains how ${short} uses cookies and similar technologies in connection with the ${site} website
and any other website that we own or control and which posts or links to this Cookie Notice (collectively, the
"**Sites**").

### What are cookies? {#what-are-cookies}

Cookies are small data files that are placed on your computer or mobile device when you visit a website. Cookies
serve different purposes, like helping us understand how a site is being used, letting you navigate between pages
efficiently, remembering your preferences, and generally improving your browsing experience.

Our Sites may use both session cookies (which expire once you close your web browser) and persistent cookies (which
stay on your computer or mobile device until you delete them).

We may use two broad categories of cookies: (1) first party cookies, served directly by us to your computer or mobile
device, which we use to recognize your computer or mobile device when it revisits our Sites; and (2) third-party
cookies, which are served by service providers or business partners on our Sites, and can be used by these parties to
recognize your computer or mobile device when it visits other websites. Third-party cookies can be used for a variety
of purposes, including site analytics, advertising, and social media features.

### What types of cookies and similar tracking technologies do we use on the Sites? {#cookie-types}

On the Sites, we use cookies and other tracking technologies in the following categories described in the table below.

| Type | Description | Who serves the cookies | How to control them |
| --- | --- | --- | --- |
| Essential | These cookies are necessary to allow the technical operation of our services (e.g., they enable you to move around on a website and to use its features). On ${site} they include \`cad_session\`, which keeps you signed in for 30 days from its last use; \`cad_signin\`, which ties a sign-in with GitHub or Google to your browser for up to 10 minutes; \`cad_email\`, which ties a sign-in code we email you to the browser that asked for it, for up to 10 minutes; \`cad_signed_out\`, which lets the sign-in page confirm that you signed out, for 30 seconds; and a cookie that the page where you allow an app to use your account sets for up to 10 minutes. | ${short} (${site}), as first party cookies. | Your browser settings. Signing out removes \`cad_session\`. Without these cookies you cannot sign in to the Sites. |
| Functionality / performance | Enhance the performance and functionality of our services. On ${site} these include browser web storage, which the viewer uses to remember the language you choose and to keep what it works out from a file you open, up to 512 MiB, so that the file opens faster the next time; and, until you close the tab, the tab's own session storage, in which the viewer keeps that tab's settings (its appearance, its panels, how it lists files), the view of the file on screen, and a note that it reloaded itself for a newer version, so that a reload brings the tab back as you left it. | ${short} (${site}), as first party storage. | Clearing your browser's data for the Sites. |

### Other technologies {#other-technologies}

In addition to cookies, our Sites may use other technologies, such as pixel tags to collect information
automatically.

**Browser Web Storage.** We may use browser web storage (including via HTML5), also known as locally stored objects
("LSOs"), for similar purposes as cookies. Browser web storage enables the storage of a larger amount of data than
cookies. Your web browser may provide functionality to clear your browser web storage.

**Web Beacons.** We may also use web beacons (which are also known as pixel tags and clear GIFs) on our Sites and in
our HTML formatted emails to track the actions of users on our Sites and interactions with our emails. Unlike
cookies, which are stored on the hard drive of your computer or mobile device by a website, pixel tags are embedded
invisibly on webpages or within HTML formatted emails. Pixel tags are used to demonstrate that a webpage was accessed
or that certain content was viewed, typically to measure the success of our marketing campaigns or engagement with
our emails and to compile statistics about usage of the Sites, so that we can manage our content more effectively.

**Session-replay technologies.** We may use products and services provided by third parties that employ software code
to record users' interactions with the Services in a manner that allows us to watch DVR-like replays of those user
sessions. The replays include users' clicks, mobile app touches, mouse movements, scrolls and keystrokes/key touches
during those sessions. These replays help us diagnose usability problems and identify areas for improvement.

### Your choices {#cookie-choices}

Your options for controlling what information cookies and similar technologies collect about you include:

- **Blocking cookies in your browser.** Most browsers let you remove or reject cookies. To do this, follow the instructions in your browser settings. Many browsers accept cookies by default until you change your settings. Please note that if you set your browser to disable cookies, the Sites may not work properly. For more information about cookies, including how to see what cookies have been set on your device and how to manage and delete them, visit [allaboutcookies.org](https://www.allaboutcookies.org). If you do not accept our cookies, you may experience some inconvenience in your use of our Sites. For example, we may not be able to recognize your computer or mobile device and you may need to log in every time you visit our Sites.
- **Blocking images/clear gifs:** Most browsers and devices allow you to configure your device to prevent images from loading. To do this, follow the instructions in your particular browser or device settings.
- **Industry association opt-outs.** You may opt out of receiving interest-based advertising on websites through members of the Network Advertising Initiative by clicking [optout.networkadvertising.org](https://optout.networkadvertising.org) or the Digital Advertising Alliance by clicking [optout.aboutads.info](https://optout.aboutads.info). You may opt out of receiving targeted advertising in mobile apps through participating members of the Digital Advertising Alliance by installing the AppChoices mobile app, available at [youradchoices.com/appchoices](https://youradchoices.com/appchoices), and selecting the user's choices. Please note that we also may work with companies that offer their own opt-out mechanisms and may not participate in the opt-out mechanisms linked above.
- **Blocking advertising ID use in your mobile settings.** Your mobile device settings may provide functionality to limit use of the advertising ID associated with your mobile device for interest-based advertising purposes.

If you choose to opt out of targeted advertisements, you will still see advertisements online, but they may not be
relevant to you. Even if you do choose to opt out, not all companies that serve online behavioral advertising are
included in this list, and so you may still receive some cookies and tailored advertisements from companies that are
not listed.

You will need to apply these opt-out settings on each device and browser from which you wish to limit the use of your
information for interest-based advertising purposes.

### Changes {#cookie-changes}

Information about the cookies we use may be updated from time to time, so please check back on a regular basis for
any changes.

### Questions {#cookie-questions}

If you have any questions about this Cookie Notice, please contact us by email at ${mail}.
`;
}
