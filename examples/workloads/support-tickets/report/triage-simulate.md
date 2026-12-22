# Can a cheaper model do the job?

**No:** keep ticket-routing on Opus 5.5.

The cheaper models (**Haiku 5.5 and Sonnet 5.5**) answered the same 300 real ticket-routing requests your app sent to **Opus 5.5**, from your log file `replay.jsonl`. Each answer was then checked against your original model's answer by an AI judge (Opus 5.5) that didn't know which model wrote it. **Passed** means it was as good as the original.

## Summary

| | |
|---|---:|
| Passing switch | Keep the current model |
| Biggest saving, but quality fell short | $15.88 per 1,000 requests: ticket-routing: Opus 5.5 → Haiku 5.5 (182/300 passed) |
| Features that can switch | 0 of 1 |
| Prompt caching, quality unchanged | $239.25 a month at 40,000 requests a month |
| Typical saving if you switch anyway | 97% cheaper, but quality fell short |
| Requests tested | 300 |

## What to do next

**Keep ticket-routing on Opus 5.5.** No cheaper model reached your 90% bar: Haiku 5.5 passed 182 of 300, Sonnet 5.5 passed 194 of 300. Most failures missed details: add 2–3 examples to the prompt and test again.


**Cache ticket-routing's instructions.** Every request resends the same 1,574-token instructions. Caching them saves $239.25 a month at 40,000 requests a month, with no change to the answers. Add this to your system prompt:


```
system=[{"type": "text", "text": INSTRUCTIONS, "cache_control": {"type": "ephemeral"}}]
```

**Batch ticket-routing if it can wait.** If answers can take up to 24 hours (usually under 1), the Batch API halves the price: saves $326.58 a month at 40,000 requests a month.



## Noise floor

Your current model answered the same requests again and the same judge graded it. No cheaper model can be expected to beat this. It is context only: the 90.0% bar does not move.

- **ticket-routing (v3):** Opus 5.5 agrees with itself 90% of the time [likely 86–93%]. Haiku 5.5's 61% is about 67% of what's achievable. Sonnet 5.5's 65% is about 72% of what's achievable.

## Savings by feature

Biggest dollar saving first.

| Feature | Now | Tested | Passed | Pass rate | Likely range | Cost per 1,000 | $ saved per 1,000 | % saved | Verdict |
|---|---|---|---:|---:|---|---:|---:|---:|---|
| ticket-routing (v3) | Opus 5.5 | Haiku 5.5 | 182/300 | 61% | 55.0% to 66.0% | $16.33 → $0.45 | $15.88 | 97% | Fail |
| ticket-routing (v3) | Opus 5.5 | Sonnet 5.5 | 194/300 | 65% | 59.1% to 69.9% | $16.33 → $7.35 | $8.97 | 55% | Fail |


## Insights

### Most expensive requests

| Feature | Request | Prompt | Answer | Cost now |
|---|---|---:|---:|---:|
| ticket-routing | `ticket-019` Subject: Legal hold / retention on Enterprise Our counsel has asked us to put a legal hold on all documents belonging to three former employees, so nothing can … | 2,906 | 742 | $0.03 |
| ticket-routing | `ticket-210` Subject: 4th time writing - nobody answers This is my fourth email in two weeks about the same thing (see tickets from the 3rd, 7th and 12th). I asked to have t… | 2,885 | 698 | $0.03 |
| ticket-routing | `ticket-290` Subject: Notification emails arriving hours late Share notifications and comment alerts are reaching us 3 to 5 hours after the action. It was fine until Monday.… | 2,855 | 605 | $0.02 |
| ticket-routing | `ticket-063` Subject: HEIC photos have no thumbnails Our marketing team uploads lots of iPhone photos (HEIC) and in the web app they all show a grey box instead of a thumbna… | 2,876 | 597 | $0.02 |
| ticket-routing | `ticket-105` Subject: Credit note for cancelled add-on We cancelled the extra 2TB storage add-on on the 12th but were billed for the full month. Support said by chat that a … | 2,860 | 552 | $0.02 |

## Failures

| Tested | Feature | Requests | Score | What was different (original → cheaper model) |
|---|---|---:|---:|---|
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "high" → "medium"; sentiment: "neutral" → "frustrated"; summary: "Mac desktop client 4.8.2 stuck on 'Proc…" → "Customer's macOS desktop client has bee…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Since last week's update, three Windows…" → "Three Windows 11 users get error 0x8007…"; tags: 4 items → 3; type: "Problem" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "…er's invoice-upload API integration has……" → "…er's invoice upload integration gets HT……"; tags #2: "Upload" → "Error Code"; tags #3: "Error Code" → "Performance" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "… customer's users invited before SAML S……" → "… customer's SAML SSO causes a login red……"; tags: 3 items → 2; type: "Problem" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | needs_human: false → true; summary: "Entire Projects shared folder (~12,000 ……" → "Customer's shared Projects folder (abou……"; tags #3: "Web App" → "Desktop App" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Customer asks how to make all shared li…" → "Customer wants shared links to expire a…"; tags: 4 items → 3 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Admin asks how to transfer a departing …" → "Admin wants to transfer a departing emp…"; tags: 5 items → 4 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | queue: "Product Support" → "Sales and Pre-Sales"; summary: "Customer asks about the Business plan's……" → "Business plan customer asks how many ou……"; tags #1: "Sharing" → "Pricing" (+2 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Admin needs a 12-month CSV export of fi……" → "Customer needs a CSV export of 12 month……"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | queue: "Customer Service" → "Technical Support"; summary: "Customer still cannot add new users aft……" → "Customer cannot add new users to their ……"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Long-time customer complains a phone ag…" → "Six-year customer complains that a supp…"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Former account owner has left the compa…" → "Former primary owner left the company; …"; type: "Request" → "Change" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "medium"; summary: "…s to cancel at the end of the current t…" → "…s to cancel the subscription at term en…"; tags: 3 items → 2 (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Customer rebranded and asks to update t…" → "Customer requests updating the company …"; tags #2: "Permissions" → "Plan Change"; type: "Request" → "Change" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Enterprise admin's Azure AD SCIM provis……" → "Enterprise customer's Azure AD SCIM pro……"; tags #3: "Onboarding" → "Account"; type: "Request" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "high"; summary: "Customer on a new laptop asks whether t…" → "Customer set up a new laptop, worries t…"; tags #1: "Desktop App" → "Data Loss" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer added VAT number to billing se…" → "Customer asks for January to March invo…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | sentiment: "neutral" → "frustrated"; summary: "New Enterprise customer wants a breakdo…" → "Customer upgraded from Business to Ente…"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer wants PO 77-2210-B added to ex……" → "Customer asks to add PO 77-2210-B to ex……" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "medium"; summary: "…stomer asks whether Saturday's maintena……" → "…stomer asks to move Saturday's schedule……"; tags #2: "Outage" → "Access" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Since yesterday's maintenance, about on…" → "Uploads fail intermittently with 502 er…"; tags: 3 items → 4 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…ct with 250 employees wants Enterprise …" → "…ct with 250 staff wants Enterprise pric…"; tags: 4 items → 3 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "very_low"; summary: "A former support team employee (2021–20……" → "Former employee requests written verifi……"; tags: 2 items → 1 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | needs_human: false → true; summary: "… journalist wants a press contact on cu…" → "… journalist on deadline next Tuesday as…"; tags #2: "Compliance" → "Account" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "HEIC photos show grey boxes and 'cannot……" → "Marketing team's HEIC photos show grey ……"; type: "Request" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "…ir names as 'invalid name'; customer as……" → "…ir names as invalid; customer asks if a……"; type: "Request" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Android app (Pixel, Android 14) signs t…" → "Customer's Android app signs them out d…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Linux CLI client 3.1.0 on Ubuntu 22.04 …" → "Linux CLI 3.1.0 on build server skips a…"; tags: 3 items → 2; type: "Incident" → "Request" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Several users get 'path exceeds maximum…" → "Several architects get 'path exceeds ma…"; tags #3: "Error Code" → "Download" (+2 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Since Thursday, file.created webhooks a…" → "Customer's file.created webhooks are de…"; tags #2: "Documentation" → "Error Code"; type: "Incident" → "Problem" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "medium"; summary: "Customer asks whether a folder deleted ……" → "Customer needs to know if a folder dele……"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "high" → "critical"; tags #2: "Versioning" → "Sync" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "… cap stored versions per file or folder……" → "… cap stored file versions per file or f……"; tags #2: "Feature Request" → "Storage" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Customer has duplicate accounts after a…" → "Customer wants to merge a duplicate acc…"; tags #2: "Login" → "Documentation"; type: "Request" → "Change" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; sentiment: "neutral" → "frustrated"; summary: "…he departed former employee with themse…" → "…he departed primary contact on the acco…" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer's earlier request to add a col…" → "Customer asks why their earlier request…"; type: "Request" → "Change" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | sentiment: "neutral" → "frustrated"; summary: "Admin urgently needs a lost laptop with……" → "Admin reports a lost laptop with synced……"; tags: 4 items → 3 (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | sentiment: "neutral" → "frustrated"; summary: "Customer needs invoice #4471 and the tw……" → "Customer asks to reissue invoices #4471……"; tags: 2 items → 3 (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Customer on monthly plan wants to switc…" → "Customer on a monthly plan in month 4 w…"; type: "Request" → "Change" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; sentiment: "neutral" → "frustrated"; summary: "…tead of the contracted EUR and wants a ……" → "…tead of the EUR in their order form and……" (+2 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…pt customer provided a certificate and ……" → "…pt customer asks to remove sales tax fr……"; tags #2: "Refund" → "Invoice" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer on invoice billing found an un…" → "Customer asks what a $49 card charge fr…"; tags #1: "Payment" → "Invoice" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "low"; summary: "UK customer received a Cloud Box with a……" → "UK customer's Acme Cloud Box arrived wi……" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; sentiment: "neutral" → "frustrated"; summary: "Customer needs the return label for app…" → "Approved RMA-7740 for a faulty Cloud Bo…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "critical" → "high"; summary: "Customer and several colleagues have ha…" → "Customer's web app login and file list …" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "very_low"; summary: "…er asks who to contact to arrange a ref…" → "…er asks who at Acme Cloud can give a sh…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "… data center regions store their files,…" → "… data centers store their files and whe…"; tags #2: "Documentation" → "Security" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | queue: "IT Support" → "Sales and Pre-Sales"; summary: "Customer requests a VPAT or accessibili…" → "Prospect's public sector customer requi…"; tags #3: "Web App" → "Pricing" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "About 1,800 files stuck in 'Waiting to …" → "Windows 11 laptop has about 1,800 files…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Browser preview shows #REF! for Excel f…" → "Excel files using XLOOKUP and dynamic a…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Since the latest Android app update, ca…" → "Since a recent Android update, a Pixel …"; tags #1: "Mobile App" → "Upload"; tags #2: "Upload" → "Mobile App" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "…in a synced folder show sync errors and…" → "…in a synced Acme folder show sync error…"; tags: 3 items → 4 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "very_low"; queue: "Product Support" → "General Inquiry"; summary: "Customer with 300+ folders asks whether……" → "Customer asks whether pinning or starri……" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "medium"; summary: "…ager Daniel appears to have left; they ……" → "…ager Daniel has left and they need a ne……"; tags: 2 items → 1 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | queue: "Technical Support" → "Product Support"; summary: "Invitation emails to new hires arrive i……" → "Customer's new-hire invitation emails a……"; tags #2: "Account" → "Documentation" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "IT admin needs the desktop sync client'…" → "Admin reports the desktop client fails …"; tags: 4 items → 3 (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | queue: "IT Support" → "Product Support"; summary: "IT admin needs supported guidance for r…" → "Customer asks for supported VDI guidanc…"; tags: 4 items → 3 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "medium" → "high"; summary: "Admin's new TLS-inspecting firewall cau…" → "IT admin's new TLS-inspecting firewall …"; tags #1: "Security" → "Error Code" (+2 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | queue: "IT Support" → "Product Support"; summary: "Admin asks whether a service user or an……" → "Customer asks whether a backup tool sho……"; tags: 5 items → 4 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; sentiment: "neutral" → "frustrated"; summary: "Invoice INV-20418 bills 48 seats but on…" → "Customer was billed for 48 seats but ha…" (+2 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer needs the annual renewal invoi…" → "Customer asks for the annual renewal in…"; tags: 2 items → 3 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…pite paying before the due date and req……" → "…pite paying on time and asks for its re……" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer received the maintenance notic…" → "APAC team was disrupted by maintenance …"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | queue: "Service Outages and Maintenance" → "Technical Support"; sentiment: "neutral" → "frustrated"; summary: "All uploads fail with 'Network error' o…" → "Uploads fail with Network error in web,…" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "very_low"; summary: "Unsolicited job application from an exp…" → "Candidate with five years of SaaS suppo…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; sentiment: "neutral" → "frustrated"; summary: "Since Monday, conflicted-copy files kee…" → "Shared Design/Assets folder keeps gener…" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "…ktop client on Ubuntu 24.04 aborts at l…" → "…ktop client crashes at login on Ubuntu …"; tags #1: "Desktop App" → "Crash" (+2 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "One synced spreadsheet visible on web a……" → "One file from a shared folder is missin……" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "iOS share sheet closes without uploadin…" → "iPhone 13 user's iOS share sheet closes…"; tags #1: "Mobile App" → "Crash"; tags #2: "Crash" → "Mobile App" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Web app grid thumbnails show portrait p…" → "Portrait phone photos display rotated i…"; tags #2: "Mobile App" → "Upload"; type: "Problem" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | sentiment: "neutral" → "frustrated"; summary: "… error B-217; customer needs a fix befo……" → "… error B-217 since the 9th; customer ne……"; type: "Problem" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "…ktop client stops syncing with 'Not eno…" → "…ktop client reports 'Not enough disk sp…"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Customer rebranded and wants the accoun…" → "Customer asks to update company name af…"; tags: 1 items → 2; type: "Request" → "Change" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; sentiment: "positive" → "neutral"; summary: "…onfirmation and date of deletion of all…" → "…onfirmation of data and backup deletion…" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | sentiment: "angry" → "frustrated"; summary: "Customer has asked four times in two we……" → "Fourth unanswered contact in two weeks;……"; tags #2: "Permissions" → "Feedback" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "critical" → "high"; summary: "…y's invoice showing their address and p……" → "…y's invoice with address and partial ca……" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "IT admin asks whether a new IdP signing…" → "Customer asks whether a new SAML signin…"; type: "Request" → "Change" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "…ment of the desktop client fails on abo…" → "…ment of the Acme client fails with 0x80…"; tags #1: "Desktop App" → "Error Code"; tags #2: "Error Code" → "Desktop App" (+2 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Since SSO enforcement, external partner…" → "External partners using their own Entra…"; tags: 4 items → 3 (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Behind an NTLM-authenticated PAC proxy,……" → "IT admin reports desktop client repeate……"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer's finance team asks to reissue…" → "Customer asks to reissue invoice INV-10…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "… VAT ID for reverse charge before their……" → "… VAT ID for intra-EU reverse charge bef……" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | needs_human: true → false; priority: "low" → "medium"; summary: "…lly renewed the Starter plan annually t…" → "…lly renewed Starter plan for a year two…" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Cloud Box bay 2 drive is clicking with …" → "Customer's Cloud Box bay 2 drive is cli…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…and wants a free exchange." → "…and wants a no-cost exchange." |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "low"; summary: "Customer Success Manager candidate, int…" → "Job applicant interviewed two weeks ago…" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "very_low"; summary: "…mer support team employee (2021–2023) r……" → "…mer support employee requests an employ……"; tags: 2 items → 1 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "very_low"; summary: "…st requests a press contact to answer q…" → "…st requests written questions to an Acm…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "very_low"; summary: "…er asks for our support hours and the s…" → "…er asks for support hours and the statu…"; tags #2: "Feedback" → "Account" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Since last week, HEIC photos uploaded t…" → "HEIC iPhone photos show grey placeholde…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Windows client sync keeps pausing with …" → "Windows desktop client pauses sync with…"; type: "Problem" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "high" → "critical"; sentiment: "neutral" → "frustrated"; summary: "After a file rename, version history sh…" → "Customer's file version history shrank …" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "…0 items for several folders that contai…" → "…0 items for folders that contain files,…"; tags: 2 items → 3; type: "Incident" → "Problem" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | sentiment: "neutral" → "frustrated"; summary: "Safari uploads over about 500MB hang at…" → "Large uploads over 500MB freeze at 99% …"; tags: 2 items → 3 (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "…tent search misses PDFs uploaded in the…" → "…tent search no longer finds text in PDF…"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "high" → "critical"; summary: "Reviewer comments on shared Word docs i…" → "Comments added by reviewers in shared W…"; tags: 3 items → 2 (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Finder sync status badges disappeared a…" → "After a macOS update, Finder sync statu…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "About 60 files with accented names re-s……" → "About 60 HR folder files with accented ……"; tags #3: "Desktop App" → "Performance" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "…crashes whenever an external drive hold…" → "…crashes when an external SSD with a syn…"; tags: 4 items → 3; type: "Problem" → "Incident" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Admin asks where to restrict external s…" → "Admin wants to block sharing with exter…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | sentiment: "neutral" → "frustrated"; summary: "…stomer asks how to make new subfolders …" → "…stomer asks whether new subfolders can …" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | queue: "IT Support" → "Customer Service"; summary: "Customer needs GDPR erasure of a former…" → "Customer requests GDPR Article 17 erasu…"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | queue: "General Inquiry" → "Customer Service"; summary: "…ks Dana for quick migration help and re……" → "…ks Dana for resolving a migration issue……"; tags #1: "Feedback" → "Onboarding" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | queue: "Customer Service" → "Billing and Payments"; sentiment: "neutral" → "frustrated"; summary: "Paying customer's invited user still re…" → "Customer on a paid plan wants trial-end…" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | sentiment: "neutral" → "frustrated"; summary: "Okta group push deactivated 14 users, a……" → "After an Okta group rule change, 14 use……"; tags: 5 items → 4 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | queue: "IT Support" → "Product Support"; summary: "IT admin asks whether two API tokens ca…" → "Customer asks whether they can create a…" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "IT admin asks whether syncing inside re…" → "IT admin reports duplicate files and pe…"; tags: 4 items → 3; type: "Request" → "Problem" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…mer reduced from 40 to 32 seats on the …" → "…mer reduced seats from 40 to 32 on the …"; tags #2: "Refund" → "Plan Change" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer's latest invoice (ending 4471)……" → "Customer's contract specifies EUR billi……"; tags #2: "Payment" → "Pricing" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "medium" → "high"; summary: "…r disputes an unexpected 1.2 TB storage……" → "…r disputes a 1.2 TB storage overage inv……"; tags #3: "Versioning" → "Storage Overage" |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "Cloud Box arrived without its rack-moun…" → "Customer's Cloud Box arrived without it…" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | queue: "Service Outages and Maintenance" → "Technical Support"; summary: "Customer has seen 502 errors on web app…" → "Web app returns 502 Bad Gateway at logi…"; tags #1: "Web App" → "Error Code" (+3 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…hether sync will queue changes during S…" → "…hether sync queues changes during Satur…"; tags: 3 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | queue: "Technical Support" → "Service Outages and Maintenance"; sentiment: "neutral" → "frustrated"; summary: "Since Monday, share and comment notific……" → "Share and comment notification emails a……" (+1 more) |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | summary: "For about an hour, iOS and Android apps…" → "iOS and Android apps show 'Unable to co…"; tags: 2 items → 3 |
| Haiku 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "very_low"; summary: "…tudent asks about summer internships in……" → "…tudent asks whether Acme offers remote ……"; tags: 1 items → 2 |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | needs_human: false → true; summary: "…erification of a former support analyst…" → "…erification and rehire eligibility for …"; tags #1: "Recruiting" → "Account" |
| Haiku 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "very_low"; summary: "Customer wants a press kit with approve……" → "Customer marketing team wants Acme pres……"; tags #1: "Documentation" → "Feedback" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "high" → "medium"; summary: "Mac desktop client 4.8.2 stuck on 'Proc…" → "Customer's Mac desktop client 4.8.2 has…" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "high" → "medium"; sentiment: "neutral" → "frustrated"; summary: "Cloud Box nightly backups have failed f…" → "Customer's Acme Cloud Box has failed ni…" (+2 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "critical" → "high"; sentiment: "neutral" → "frustrated"; summary: "After a successful version-history rest……" → "Customer restored a folder via version ……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Enterprise customer's users invited bef…" → "Enterprise admin reports a SAML login l…"; type: "Problem" → "Incident" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | needs_human: false → true; summary: "Entire Projects shared folder (~12,000 ……" → "Entire shared Projects folder of about ……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | needs_human: false → true; priority: "high" → "critical"; summary: "…admin needs help configuring retention ……" → "…admin needs guidance configuring retent……" (+2 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "Customer Service" → "Technical Support"; summary: "Customer still cannot add new users aft…" → "Customer cannot add new users, so new h…"; tags: 3 items → 2 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Long-time customer complains a phone ag…" → "Long-term customer complains that a pho…"; tags #1: "Feedback" → "Data Loss" (+2 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "Customer Service" → "General Inquiry"; summary: "A user on a company workspace submits a…" → "User on a company workspace requests a …"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | needs_human: false → true; priority: "low" → "medium"; summary: "Former account owner has left the compa…" → "Customer wants to transfer account owne…" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "medium"; queue: "Billing and Payments" → "Customer Service"; summary: "…omer wants to cancel at the end of the …" → "…omer wants the whole account cancelled …" (+4 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | summary: "Customer rebranded and asks to update t…" → "Customer requests updating the company …"; tags: 2 items → 1; type: "Request" → "Change" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "high" → "medium"; summary: "Network team needs the full domain, IP ……" → "Customer's network team needs the full ……"; tags #4: "Documentation" → "Security" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "high" → "medium"; summary: "Enterprise admin's Azure AD SCIM provis…" → "Enterprise IT admin's Azure AD SCIM pro…"; tags: 3 items → 4 (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer added VAT number to billing se…" → "Customer asks for invoices from January…"; tags #1: "Tax" → "Invoice" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer wants PO 77-2210-B added to ex…" → "Customer asks to add their PO number to…"; tags: 2 items → 3 (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Customer's 14-month-old Cloud Box has a…" → "Customer reports failed drive 2 (SMART …"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "critical" → "high"; summary: "…op or mobile while the status page show…" → "…op or mobile, and asks whether there is…"; tags: 4 items → 5 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…furt office has had very slow downloads…" → "…furt office users report very slow down…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…her Saturday's maintenance can be moved……" → "…her Saturday night's scheduled maintena……" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "Service Outages and Maintenance" → "Technical Support"; sentiment: "neutral" → "frustrated"; summary: "Since yesterday's maintenance, about on…" → "Customer sees intermittent 502 upload e…" (+2 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | sentiment: "neutral" → "positive"; summary: "…pricing, SSO, EU data residency and onb…" → "…pricing, SSO and EU data residency deta…"; tags: 4 items → 5 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "A former support team employee (2021–20…" → "Former support team employee requests w…"; tags: 2 items → 1 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Senior Support Engineer candidate wants……" → "Job applicant for Senior Support Engine……" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | needs_human: false → true; summary: "… journalist wants a press contact on cu…" → "… journalist on a deadline next Tuesday …"; tags #2: "Compliance" → "Feedback" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…ndor review requests the security white…" → "…ndor review asks where to find the secu…"; tags #1: "Compliance" → "Security"; tags #2: "Security" → "Compliance" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…nce Monday, co-editing .docx files fail…" → "…nce Monday, .docx files open read-only …"; tags: 3 items → 4 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "HEIC photos show grey boxes and 'cannot……" → "Marketing team's HEIC photos show no th……"; tags: 2 items → 3; type: "Request" → "Incident" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Full-text search no longer finds text i…" → "Customer's workspace search no longer f…"; tags: 2 items → 3; type: "Problem" → "Incident" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Android app (Pixel, Android 14) signs t…" → "Customer is signed out of the Android a…"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "medium" → "high"; summary: "Since update 2.4.1, the Outlook add-in …" → "Outlook add-in version 2.4.1 inserts an…"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Several users get 'path exceeds maximum…" → "Several architects get 'path exceeds ma…"; type: "Problem" → "Incident" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "medium"; summary: "…stomer asks whether a folder deleted ab……" → "…stomer asks how long deleted files stay……"; tags: 3 items → 2 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Review comments disappeared after desig……" → "Customer's review comments disappeared ……"; tags #2: "Versioning" → "Documentation" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "… to replace the departed former employe…" → "… to replace a former employee as the ac…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…mer praises Priya's onboarding session,…" → "…mer praises an onboarding session and a…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…ction; they want an explanation and the…" → "…ction; they ask why and want it reopene…" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | needs_human: false → true; priority: "medium" → "high"; summary: "…space admin lost their authenticator an…" → "…space admin is locked out after losing …" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…ted EUR and wants a correct…" → "…ted EUR and requests a correct…"; tags #2: "Payment" → "Refund" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Tax-exempt customer provided a certific…" → "Tax-exempt organization provided its ce…"; tags #2: "Refund" → "Invoice" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer on invoice billing found an un…" → "Customer sees an unrecognised $49 card …"; tags #3: "Plan Change" → "Account" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…r cancelled the 2TB add-on on the 12th,…" → "…r cancelled a 2TB storage add-on but wa…"; tags #1: "Refund" → "Invoice" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "… colleagues have had 502 Bad Gateway er…" → "… colleagues get 502 Bad Gateway errors …" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "high" → "medium"; summary: "Remote management portal cannot reach a…" → "Customer's three Cloud Box units are un…"; tags: 4 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "high" → "medium"; summary: "Prospect asks for a one-week trial exte…" → "Prospect's 14-day trial ends tomorrow; …"; tags #3: "Plan Change" → "Pricing" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "low" → "medium"; summary: "… comparison and volume discount details…" → "… comparison on versioning, retention an…"; tags #3: "Feature Request" → "Onboarding" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "IT Support" → "Sales and Pre-Sales"; summary: "Customer requests a VPAT or accessibili…" → "Customer asks for a VPAT or accessibili…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "About 1,800 files stuck in 'Waiting to …" → "One user's Windows 11 desktop client ha…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; sentiment: "neutral" → "frustrated"; summary: "… errors and conflict sections; customer…" → "… errors and 'Conflict' sections; custom…" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Web app upload in Chrome rejects file n…" → "Customer gets 'Invalid file name' uploa…"; type: "Incident" → "Problem" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "Sales and Pre-Sales" → "Product Support"; summary: "Customer wants custom logo and colours …" → "Customer asks whether they can add thei…"; tags #3: "Pricing" → "Feature Request" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Customer considering downgrade from Bus……" → "Customer asks what happens to shared fo……" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "Technical Support" → "Customer Service"; summary: "…omer escalating a nine-day-old ticket: …" → "…omer escalates a nine-day-old ticket: t…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | queue: "Technical Support" → "Product Support"; summary: "Invitation emails to new hires arrive i……" → "Customer's invited new hires receive th……"; tags: 2 items → 3 (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "IT admin deploying desktop client to 12……" → "IT admin rolling out the desktop client……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "low"; summary: "IT admin needs supported guidance for r…" → "IT admin running non-persistent Citrix …" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | queue: "IT Support" → "Product Support"; summary: "Admin asks whether a service user or an……" → "Customer asks whether to use a dedicate……"; tags: 5 items → 4 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Invoice INV-20418 bills 48 seats but on…" → "Customer says invoice INV-20418 bills 4…"; tags #2: "Refund" → "Plan Change" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…legal entity, Northfield Services Ltd, ……" → "…legal entity so accounts payable can pa……"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…ue date and requests its removal." → "…ue date and asks for the fee to be remo…"; tags #2: "Refund" → "Payment" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "Service Outages and Maintenance" → "Technical Support"; summary: "All uploads fail with 'Network error' o…" → "Customer's uploads fail with 'Network e…"; tags: 5 items → 4 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "IT manager asks about migration service…" → "IT manager at a law practice asks about…"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "very_low"; summary: "Unsolicited job application from an exp…" → "Support engineer with five years of Saa…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "Since Monday, conflicted-copy files kee…" → "Customer's shared Design/Assets folder …"; tags #3: "Versioning" → "Sharing" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "high"; summary: "…buntu 24.04 aborts at login with a Qt x…" → "…buntu 24.04 crashes at login with a Qt …"; tags: 3 items → 4 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "User's authenticator 2FA codes are sudd…" → "Customer's authenticator 2FA codes are …"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "One synced spreadsheet visible on web a……" → "Customer's spreadsheet shows as synced ……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "low"; sentiment: "frustrated" → "neutral"; summary: "…dows client keeps trying to sync Office…" → "…dows client repeatedly tries to upload …" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Web app grid thumbnails show portrait p…" → "Portrait phone photos appear rotated in…"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…ghtly backups have failed four nights w…" → "…ghtly backup has failed with B-217 for …" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…ktop client stops syncing with 'Not eno…" → "…ktop client reports not enough disk spa…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | needs_human: false → true; summary: "…sks whether legal hold on specific fold……" → "…sks whether folders can be put on legal……"; tags #2: "Security" → "Permissions" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…branded and wants the account name and …" → "…branded and asks to update the account …"; tags: 1 items → 2; type: "Request" → "Change" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; sentiment: "positive" → "neutral"; summary: "…mer customer's legal team requests writ…" → "…mer customer needs written confirmation…" (+2 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | needs_human: false → true; summary: "…e needed to transfer account ownership …" → "…e needed to become account owner after …"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "critical" → "high"; summary: "…y's invoice showing their address and p…" → "…y's invoice with address and partial ca…" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | needs_human: false → true; summary: "New Entra ID SCIM provisioning created …" → "Admin's Entra ID SCIM provisioning crea…"; tags: 3 items → 4 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Since SSO enforcement, external partner……" → "Admin reports external partners on othe……"; type: "Request" → "Incident" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Behind an NTLM-authenticated PAC proxy,……" → "IT admin reports the desktop client rep……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer's finance team asks to reissue…" → "Customer asks for an existing invoice t…"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "medium" → "high"; summary: "… VAT ID for reverse charge before their……" → "… VAT ID for EU reverse charge, required……"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | needs_human: true → false; summary: "…tarter plan annually two days ago, has ……" → "…tarter plan for a full year two days ag……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "… 2-bay model and wants a free exchange." → "… 2-bay model, likely a packing error, a…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Customer Success Manager candidate, int……" → "Job candidate for Customer Success Mana……"; tags: 2 items → 1 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…er asks for our support hours and the s……" → "…er asks for the support hours and the s……"; tags: 2 items → 1 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "Safari uploads over about 500MB hang at…" → "Uploads over about 500MB from Safari ha…"; tags: 2 items → 3; type: "Problem" → "Incident" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Finder sync status badges disappeared a…" → "Customer's Finder sync status badges di…"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "high" → "medium"; summary: "Browser zip downloads of folders over a……" → "Customer's browser zip download of fold……"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "medium" → "low"; summary: "Desktop client crashes whenever an exte…" → "Customer reports the desktop client cra…"; tags #1: "Crash" → "Desktop App" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | queue: "IT Support" → "Product Support"; summary: "For compliance, customer asks whether o…" → "Customer asks whether the recycle bin r…"; tags #2: "Versioning" → "Account" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "IT Support" → "Customer Service"; summary: "Customer needs GDPR erasure of a former……" → "Customer submits a GDPR Article 17 eras……"; tags: 3 items → 2 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Customer is following up on last week's…" → "Customer asks to change their workspace…"; tags #2: "Web App" → "Onboarding" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | sentiment: "neutral" → "frustrated"; summary: "Okta group push deactivated 14 users, a……" → "Okta push deactivated 14 users; after r……"; tags: 5 items → 4 |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "IT Support" → "Product Support"; summary: "IT admin asks whether two API tokens ca…" → "Customer asks whether overlapping API t…"; tags: 2 items → 3 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "…mer reduced from 40 to 32 seats on the ……" → "…mer reduced seats from 40 to 32 as agre……"; tags #2: "Refund" → "Plan Change" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; sentiment: "frustrated" → "neutral"; summary: "…est invoice (ending 4471) was issued in……" → "…est invoice was issued in USD instead o……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Tax-exempt customer charged sales tax a……" → "Tax-exempt organisation was charged sal……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…r disputes an unexpected 1.2 TB storage……" → "…r disputes a 1.2 TB storage overage lin……" |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | queue: "Service Outages and Maintenance" → "Technical Support"; summary: "Customer has seen 502 errors on web app…" → "Customer sees recurring 502 Bad Gateway…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | queue: "Technical Support" → "Service Outages and Maintenance"; summary: "Since Monday, share and comment notific……" → "Customer's share and comment notificati……"; tags: 3 items → 2 |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "medium"; summary: "Law firm IT l…" → "Prospective law firm IT l…"; tags #1: "Permissions" → "Pricing" (+3 more) |
| Sonnet 5.5 | ticket-routing | 1 | 2/5 | priority: "high" → "medium"; summary: "Prospect asks for a one-week trial exte…" → "Prospect with a trial ending tomorrow a…" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "very_low"; summary: "Computer science student asks about sum……" → "Student asks whether Acme offers remote……" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "…ntries host our data centres and whethe…" → "…ntries host the data centres, whether p…"; tags #1: "Compliance" → "Security"; tags #2: "Security" → "Compliance" |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | priority: "low" → "very_low"; sentiment: "positive" → "neutral"; summary: "…omer wants a press kit with approved lo…" → "…omer wants approved Acme logos and bran…" (+1 more) |
| Sonnet 5.5 | ticket-routing | 1 | 3/5 | summary: "… client has 40+ files stuck on 'Waiting…" → "… client has had 40+ files stuck on 'Wai…" |

## How to read this report

- **Pass:** the cheaper model's pass rate is at least 90.0%. Set your own bar with `--min-pass-rate`.
- **Too few tested:** fewer than 20 requests were graded, so it is not a pass or a fail yet. Set the minimum with `--min-requests`.
- **Likely range:** how much the pass rate could move on other requests (95% confidence). Testing more requests narrows it.
- **Feature / version:** the tag in your logs for the part of your product that sent the request, and the prompt version it used.
- **Costs:** per 1,000 requests at standard API prices, from the tokens each model used; your current model's cost comes from your logs. This test ran on the Batch API (half price) and cost $11.75.
- **Failure:** the answer was not as good as your original (the grader marked it down), or it broke the format your app relies on.
- **Grader agreement:** the grader and triage's own format checks gave the same verdict 62.7% [58.7%–66.4%], n=600.
- **Noise floor:** how often your current model agrees with its own earlier answers when asked again, graded the same way. It shows how much of a cheaper model's gap is the original's own inconsistency; it is never a switch and never lowers the bar.
- **Errors:** requests that errored, expired or were canceled have no answer to grade; they are counted separately, never as failures.

Source: `replay.jsonl` · Generated 2026-12-18 00:00 UTC
