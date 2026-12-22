# Can a cheaper model do the job?

**No:** keep contract-review on Opus 5.5.

The cheaper models (**Sonnet 5.5 and Haiku 5.5**) answered the same 50 real contract-review requests your app sent to **Opus 5.5**, from your log file `replay.jsonl`. Each answer was then checked against your original model's answer by an AI judge (Opus 5.5) that didn't know which model wrote it. **Passed** means it was as good as the original.

## Summary

| | |
|---|---:|
| Passing switch | Keep the current model |
| Biggest saving, but quality fell short | $97.53 per 1,000 requests: contract-review: Opus 5.5 → Haiku 5.5 (8/50 passed) |
| Features that can switch | 0 of 1 |
| Typical saving if you switch anyway | 97% cheaper, but quality fell short |
| Requests tested | 50 |

## What to do next

**Keep contract-review on Opus 5.5.** No cheaper model reached your 90% bar: Haiku 5.5 passed 8 of 50, Sonnet 5.5 passed 39 of 50. Even Opus 5.5 only agrees with itself 74–93% of the time, so most of the gap is the original's own inconsistency. Most failures missed details: add 2–3 examples to the prompt and test again.


**Batch contract-review if it can wait.** If answers can take up to 24 hours (usually under 1), the Batch API halves the price: saves $75.57 a month at 1,500 requests a month.



## Noise floor

Your current model answered the same requests again and the same judge graded it. No cheaper model can be expected to beat this. It is context only: the 90.0% bar does not move.

- **contract-review (v1):** Opus 5.5 agrees with itself 86% of the time [likely 74–93%]. Haiku 5.5's 16% is about 19% of what's achievable. Sonnet 5.5's 78% is about 91% of what's achievable.

## Savings by feature

Biggest dollar saving first.

| Feature | Now | Tested | Passed | Pass rate | Likely range | Cost per 1,000 | $ saved per 1,000 | % saved | Verdict |
|---|---|---|---:|---:|---|---:|---:|---:|---|
| contract-review (v1) | Opus 5.5 | Haiku 5.5 | 8/50 | 16% | 8.3% to 28.5% | $100.76 → $3.22 | $97.53 | 97% | Fail |
| contract-review (v1) | Opus 5.5 | Sonnet 5.5 | 39/50 | 78% | 64.8% to 87.2% | $100.76 → $63.07 | $37.69 | 37% | Fail |


## Insights

### Most expensive requests

| Feature | Request | Prompt | Answer | Cost now |
|---|---|---:|---:|---:|
| contract-review | `CHERRYHILLMORTGAGEINVESTMENTCORP_09_26_2013-EX-10.1-Strategi` Exhibit 10.1 Strategic Alliance Agreement AGREEMENT made as of , 2013, between Freedom Mortgage Corporation, a New Jersey corporation ("Freedom Mortgage"), and … | 10,241 | 4,332 | $0.13 |
| contract-review | `ADAMSGOLFINC_03_21_2005-EX-10.17-ENDORSEMENT AGREEMENT` REDACTED COPY CONFIDENTIAL TREATMENT REQUESTED CONFIDENTIAL PORTIONS OF THIS DOCUMENT HAVE BEEN REDACTED AND HAVE BEEN SEPARATELY FILED WITH THE COMMISSION 1 EN… | 10,317 | 4,218 | $0.13 |
| contract-review | `ABILITYINC_06_15_2020-EX-4.25-SERVICES AGREEMENT` EXHIBIT 4.25 INFORMATION IN THIS EXHIBIT IDENTIFIED BY &#91; * * * ] IS CONFIDENTIAL AND HAS BEEN EXCLUDED BECAUSE IT IS BOTH (I) NOT MATERIAL AND (II) WOULD LIKELY… | 9,477 | 4,177 | $0.12 |
| contract-review | `ReedsInc_20191113_10-Q_EX-10.4_11888303_EX-10.4_Development ` RECIPE DEVELOPMENT AGREEMENT This Recipe Development Agreement (this "Agreement") is made between Reed's, Inc., a Delaware corporation ("Reed's") and B C Market… | 10,203 | 3,979 | $0.12 |
| contract-review | `HealthcareIntegratedTechnologiesInc_20190812_8-K_EX-10.1_117` WALABOT-HOME RESELLER AGREEMENT This Walabot-HOME Reseller Agreement ("Agreement") is made and entered into as of this 31 day of July 2019 ("Effective Date") by… | 8,841 | 4,193 | $0.12 |

## Failures

| Tested | Feature | Requests | Score | What was different (original → cheaper model) |
|---|---|---:|---:|---|
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "Services Agreement (cost-plus provision…" → "Intercompany/Services Agreement (cost-p…"; overall_risk: "medium" → "high"; parties #1: "&#91;Redacted] (Provider)" → "&#91;Redacted Provider]" (+3 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "Celebrity athlete endorsement and consu…" → "Celebrity endorsement agreement (golf e…"; parties #1: "Adams Golf, Ltd." → "TOM WATSON (CONSULTANT)"; parties #2: "Tom Watson (Consultant)" → "ADAMS GOLF, LTD. (ADAMS GOLF)" (+32 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "Website Development, Hosting and E-comm…" → "Site Development and Hosting Agreement …"; parties #1: "…, Inc. (HDI), a New Jersey corporation" → "…, Inc. (HDI)"; parties #2: "…the Company), a Nevada corporation" → "…the Company)" (+37 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "Firm natural gas transportation service…" → "Natural gas firm/interruptible transpor…"; overall_risk: "medium" → "high"; parties #2: "…any (Shipper / Releasing Shipper)" → "…any (Shipper)" (+33 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Sports sponsorship agreement (NFL team …" → "Sponsorship Agreement (NFL team, stadiu…"; overall_risk: "high" → "medium"; parties #1: "Jacksonville Jaguars, LLC (Club)" → "Jacksonville Jaguars, LLC" (+3 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "…(intra-group spin-off license of the AR…" → "…(intra-group, post-spin-off, licensing …"; overall_risk: "medium" → "high"; risks #1 › clause_type: "Uncapped one-sided indemnity" → "Indemnification and liability cap" (+33 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…nt No. 1 to an aircraft Global Maintena…" → "…nt No. 1 to Global Maintenance Agreemen…"; parties #1: "Azul Linhas Aéreas Brasileiras S/A (Com…" → "AZUL LINHAS AÉREAS BRASILEIRAS S/A"; parties #2: "Avions de Transport Régional, G.I.E. (A…" → "AVIONS DE TRANSPORT REGIONAL, G.I.E." (+2 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "Contractual Joint Venture Agreement (Fl…" → "Contractual joint venture agreement (Fl…"; parties #1: "…ney.com, inc (Fort Lauderdale, FL)" → "…ney.com, inc"; parties #2: "JVLS, LLC dba Vaccines 2Go (Suwanee, GA)" → "JVLS, LLC dba Vaccines 2Go" (+2 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "… Agreement (related-party framework for…" → "… Agreement (Excess MSR sale and flow ar…"; parties #1: "… Corporation (New Jersey corporation; o…" → "… Corporation"; parties #2: "…stment Corp. (Maryland corporation; new…" → "…stment Corp." (+35 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "…illary to a Share Subscription Agreemen…" → "…illary to a share subscription for Taiw…"; risks: 8 items → 7; summary: "The alliance terms are largely soft, bu…" → "Sign only after negotiation: the most s…" |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Online and television promotion / adver…" → "Internet promotion and advertising agre…"; parties #2: "Cyberian Outpost, Inc." → "Cyberian Outpost, Inc. (the Company)"; risks #1 › clause_type: "Confidentiality gap / customer data use" → "Minimum payment and revenue share oblig…" (+35 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…e affiliate / referral marketing agreem…" → "…e affiliate (referral) marketing agreem…"; parties #1: "Chase Bank USA, N.A. ("Chase")" → "Chase Bank USA, N.A. (Chase)"; parties #2: "Affiliate (the registering website oper…" → "Affiliate (website operator enrolling i…" (+33 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Fund sponsorship / administrative servi…" → "Investment company sponsorship agreemen…"; parties #1: "…dvisor Trust (Massachusetts business tr…" → "…dvisor Trust"; parties #2: "Domini Social Investments LLC (Sponsor)" → "Domini Social Investments LLC" (+34 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Content Licensing / Revenue-Share Distr…" → "Content licensing and distribution agre…"; parties #2: "PLAN_B MEDIA AG (plan_b / Licensee)" → "PLAN_B MEDIA AG (plan_b, Licensee)"; risks #1 › clause_type: "Uncapped IP indemnity and warranty" → "Indemnity and uncapped liability" (+34 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Celebrity endorsement / spokesperson ag…" → "Celebrity spokesperson and endorsement …"; risks #1 › clause_type: "Up-front equity with no vesting or claw…" → "Indemnity (uncapped, broad scope)"; risks #1 › quote: "ESSI will provide Talent with one-milli…" → "ESSI hereby agrees to indemnify, defend…" (+35 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "… Agreement (FCC time brokerage; WLIB-AM…" → "… Agreement (radio HD-2 channel simulcas…"; overall_risk: "medium" → "high"; parties #2: "… (Programmer; Emmis subsidiary)" → "… (Programmer)" (+33 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Corporate cause-marketing sponsorship a…" → "Corporate sponsorship and trademark lic…"; parties #1: "… Tag, Inc. (Company / Sponsor)" → "… Tag, Inc. (Delaware corporation, Compa…"; parties #2: "…tion, Inc. (Association)" → "…tion, Inc. (Ohio not-for-profit, Associ…" (+35 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…reement (independent contractor, M&amp;A an…" → "…reement (individual consultant, transac…"; risks #1 › clause_type: "…rcumvention / restrictive covenant on t…" → "…rcumvention and exclusivity over introd…"; risks #1 › quote: "neither it n…" → "The Company further agrees that neither……" (+31 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Affiliate Agreement (Rule 145 / pooling…" → "SEC Rule 145 affiliate agreement (share…"; parties: 3 items → 2; risks: 8 items → 7 (+1 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…n-exclusive product reseller agreement …" → "…n-exclusive reseller agreement (Walabot…"; risks #1 › clause_type: "Minimum purchase commitment (take-or-pa…" → "Limitation of liability (one-sided cap)"; risks #1 › quote: "then Reseller shall pay Supplier a sum …" → "THE AGGREGATE LIABILITY OF SUPPLIER UND…" (+32 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…chitectural design, permitting and cons…" → "…chitectural and engineering outsourcing…"; parties #2: "…B, architect/consultant)" → "…B, architect)"; risks #1 › clause_type: "One-sided refund / forfeiture of fees" → "Fee refund / termination asymmetry" (+33 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "Mutual fund distribution (principal und…" → "Principal underwriter distribution and …"; parties #1: "…nment Fund (series of The Integrity Fun…" → "…nment Fund (the Fund), a series of The …"; parties #2: "…ributor, LLC" → "…ributor, LLC (Integrity), principal und…" (+34 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Exclusive international distribution ag…" → "Exclusive distributor agreement for med…"; parties #2: "&#91;Distributor - name not completed]" → "&#91;*] (Distributor, unnamed; risks assess…"; risks #1 › clause_type: "Termination for convenience / no termin…" → "Limitation of liability" (+34 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "… agreement (affreightment / time-charte…" → "… agreement (vessel-based bulk fuel tran…"; risks #1 › clause_type: "Pricing – missing core commercial term" → "Pricing / missing material term"; risks #1 › suggested_change: "…gallon rate (or a rate schedule by rout…" → "…gallon rate and, if needed, a rate sche…" (+32 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "… Agreement (affiliate brand licence fro…" → "… Agreement (Licensor-favourable; Licens…"; overall_risk: "medium" → "high"; parties #2: "…Lending Fund, a Delaware corporation (L…" → "…Lending Fund (Licensee)" (+34 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…mendment to Software Distributor (Licen…" → "…mendment to Distributor Agreement (soft…"; parties #3: "…or, joining for Sections 15.11 and 15.1…" → "…or, joining party)"; risks #1 › clause_type: "Minimum commitment / escalating royalty…" → "Option to purchase Licensor (Section 15…" (+33 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…ntra-group sub-investment management, s…" → "…ntra-group services and sub-investment …"; parties #1: "…gement, L.P. (Oaktree US)" → "…gement, L.P."; parties #2: "…nal) Limited (Sub-Advisor)" → "…nal) Limited" (+2 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Outsourced IT platform maintenance and …" → "Service Agreement (system maintenance a…"; parties #1: "…vate Limited (India, RBI-registered NBF…" → "…vate Limited"; parties #2: "…ic Co., Ltd. (People's Republic of Chin…" → "…ic Co., Ltd." (+35 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…ic Alliance / Technology Scouting Servi…" → "…ic Alliance Agreement (technology acqui…"; risks #1 › clause_type: "Non-circumvention / post-termination re…" → "Uncapped mutual indemnity"; risks #1 › quote: "AVDU shall be prohibited from acquiring…" → "AVDU shall indemnify, defend and hold h…" (+34 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "…development right of first offer and in……" → "…development and management alignment fo……"; parties #1: "…rica, L.L.C. (Hyatt)" → "…rica, L.L.C."; parties #2: "Playa Hotels &amp; Resorts, B.V. (Playa)" → "Playa Hotels &amp; Resorts, B.V." (+33 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Three-party patent licence, licence ass…" → "Intellectual property exclusive license…"; parties #1: "…rprises, LLC (licensor; sole member Dr.…" → "…rprises, LLC"; parties #2: "…edical, Inc. (existing exclusive licens…" → "…edical, Inc." (+35 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…se Agreement (royalty-free licence of t…" → "…se Agreement"; overall_risk: "medium" → "high"; parties: 3 items → 2 (+34 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…Development Statement of Work (Appendix…" → "…Development Agreement with Statement of…"; risks #1 › clause_type: "Missing master agreement terms" → "Missing governing agreement"; risks #1 › quote: "…fective Date (the Agreement)." → "…fective Date" (+32 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Broker-dealer selling and servicing agr…" → "Broker dealer marketing and servicing a…"; parties: 3 items → 4; risks #1 › clause_type: "Unilateral amendment" → "Indemnification (one-way, uncapped)" (+31 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "… Agreement (framework collaboration agr…" → "… Agreement (with concurrent Distributio…"; overall_risk: "medium" → "high"; parties #1: "…ration (YEC), Japan" → "…ration (YEC)" (+37 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "…ftware Licence and Maintenance Agreemen…" → "…ftware License and Maintenance Agreement"; overall_risk: "medium" → "high"; parties #1: "…tems, Inc. (Licensor)" → "…tems, Inc. (licensor/vendor)" (+37 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Activist settlement / cooperation agree…" → "Cooperation Agreement (activist stockho…"; parties #1: "Spôk Holdings, Inc. (the Company)" → "Spôk Holdings, Inc."; risks: 8 items → 7 (+1 more) |
| Haiku 5.5 | contract-review | 1 | 2/5 | contract_type: "Groundwater lease and water-supply deve…" → "Water supply cooperation and lease agre…"; risks #1 › clause_type: "Uncapped mutual indemnity covering own …" → "Indemnification (mutual, uncapped, negl…"; risks #1 › quote: "whether due to the negligence of a Part…" → "The Parties shall indemnify, hold harml…" (+33 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Software end-user licence agreement (Ci…" → "Software License Agreement (Cisco end-u…"; parties #1: "…stems, Inc. (or its licensing subsidiar…" → "…stems, Inc. or its licensing subsidiary"; parties #2: "Customer (the business entity whose rep…" → "Customer (business entity accepting the…" (+35 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "…d marketing (contract sales representat…" → "…d marketing agreement (contract sales r…"; parties #1: "…ical, Inc. ("Surgical") – sales represe…" → "…ical, Inc. (Surgical)"; parties #2: "…icals, Inc. and its subsidiaries ("Impr…" → "…icals, Inc. (Imprimis)" (+34 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "… management standard terms (online clic…" → "… management general terms and condition…"; overall_risk: "medium" → "high"; parties #1: "…ement 5 GmbH, Cologne, Germany, and its…" → "…ement 5 GmbH (and subsidiaries)" (+35 more) |
| Haiku 5.5 | contract-review | 1 | 3/5 | contract_type: "Exclusive business cooperation and tech…" → "Exclusive technical services and busine…"; parties #1: "…td. (Party A, the domestic operating co…" → "…td. (Party A)"; parties #2: "…td. (Party B, the service provider)" → "…td. (Party B)" (+35 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "Celebrity athlete endorsement and consu…" → "Celebrity endorsement and consulting ag…"; overall_risk: "medium" → "high"; parties #1: "Adams Golf, Ltd." → "Tom Watson (CONSULTANT)" (+35 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "Exclusive insurance agency agreement (h……" → "Insurance agency agreement (exclusive a……"; parties: 3 items → 2; risks #1 › clause_type: "Indemnification (drafting error, uncapp…" → "Unilateral suspension/modification right" (+31 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "…ce Agreement (ancillary to a Share Subs…" → "…ce Agreement, linked to a Share Subscri…"; risks #1 › clause_type: "Entire agreement / supersession" → "Governing law and dispute resolution"; risks #1 › quote: "supersedes all prior documents and agre…" → "submit such dispute to the Hong Kong In…" (+32 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "…n agreement (reviewed from ESSI's persp…" → "…n agreement with equity and cash compen…"; parties #1: "… Inc. (ESSI)" → "… Inc. (ESSI), a Nevada corporation"; parties #2: "Stephen Marley (Talent)" → "Stephen Marley (Talent), an individual" (+32 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "…chitectural design, permitting and cons…" → "…chitectural and development consulting …"; overall_risk: "high" → "medium"; parties #2: "…B, architect/consultant)" → "…B, architect)" (+34 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "Consulting agreement (individual consul…" → "Consulting Agreement (offer-letter form…"; parties #1: "…iromic, Inc. (Delaware corporation)" → "…iromic, Inc., a Delaware corporation (t…"; risks #1 › clause_type: "Worker misclassification / contradictor…" → "Worker classification / employment inco…" (+34 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "Exclusive international distribution ag…" → "Exclusive Distributor Agreement (VivaSc…"; parties #1: "Lucid Inc. (New York corporation, suppl…" → "Lucid Inc., a New York corporation (sup…"; parties #2: "&#91;Distributor - name not completed]" → "&#91;*] (Distributor, name not yet complete…" (+32 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "… agreement (English law, executed as a …" → "… agreement (UK FCA-regulated sub-adviso…"; parties #1: "…ment, L.P. (Oaktree US)" → "…ment, L.P. (Delaware limited partnershi…"; parties #2: "…l) Limited (Sub-Advisor)" → "…l) Limited (England &amp; Wales, FCA-author…" (+2 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "Broker-dealer selling and servicing agr……" → "Broker dealer marketing and servicing a……"; overall_risk: "high" → "medium"; parties #3: "Broker Dealer (blank / ABC Company) and…" → "Broker dealer counterparty (name left b…" (+33 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "…ftware Licence and Maintenance Agreemen…" → "…ftware License and Maintenance Agreemen…"; parties #1: "…tems, Inc. (Licensor)" → "…tems, Inc. (licensor/vendor)"; parties #2: "…up Limited (Licensee)" → "…up Limited (licensee/customer)" (+35 more) |
| Sonnet 5.5 | contract-review | 1 | 3/5 | contract_type: "Affiliate program and affiliate managem…" → "Online affiliate program and affiliate …"; overall_risk: "medium" → "high"; parties #1: "…ement 5 GmbH, Cologne, Germany, and its…" → "…ement 5 GmbH (Cologne, Germany) and its…" (+34 more) |

## How to read this report

- **Pass:** the cheaper model's pass rate is at least 90.0%. Set your own bar with `--min-pass-rate`.
- **Too few tested:** fewer than 20 requests were graded, so it is not a pass or a fail yet. Set the minimum with `--min-requests`.
- **Likely range:** how much the pass rate could move on other requests (95% confidence). Testing more requests narrows it.
- **Feature / version:** the tag in your logs for the part of your product that sent the request, and the prompt version it used.
- **Costs:** per 1,000 requests at standard API prices, from the tokens each model used; your current model's cost comes from your logs. This test ran on the Batch API (half price) and cost $8.78.
- **Failure:** the answer was not as good as your original (the grader marked it down), or it broke the format your app relies on.
- **Grader agreement:** the grader and triage's own format checks gave the same verdict 47.0% [37.5%–56.7%], n=100.
- **Noise floor:** how often your current model agrees with its own earlier answers when asked again, graded the same way. It shows how much of a cheaper model's gap is the original's own inconsistency; it is never a switch and never lowers the bar.
- **Errors:** requests that errored, expired or were canceled have no answer to grade; they are counted separately, never as failures.

Source: `replay.jsonl` · Generated 2026-12-17 23:58 UTC
