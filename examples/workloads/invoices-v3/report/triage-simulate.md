# Can a cheaper model do the job?

**No:** keep invoice-extraction on Sonnet 5.5.

The cheaper model (**Haiku 5.5**) answered the same 300 real invoice-extraction requests your app sent to **Sonnet 5.5**, from your log file `replay.jsonl`. Each answer was then checked against your original model's answer by an AI judge (Sonnet 5.5) that didn't know which model wrote it. **Passed** means it was as good as the original.

## Summary

| | |
|---|---:|
| Passing switch | Keep the current model |
| Biggest saving, but quality fell short | $9.39 per 1,000 requests: invoice-extraction: Sonnet 5.5 → Haiku 5.5 (142/300 passed) |
| Features that can switch | 0 of 1 |
| Typical saving if you switch anyway | 92% cheaper, but quality fell short |
| Requests tested | 300 |

## What to do next

**Keep invoice-extraction on Sonnet 5.5.** No cheaper model reached your 90% bar: Haiku 5.5 passed 142 of 300. Most failures missed details: add 2–3 examples to the prompt and test again.


**Batch invoice-extraction if it can wait.** If answers can take up to 24 hours (usually under 1), the Batch API halves the price: saves $40.86 a month at 8,000 requests a month.



## Noise floor

Your current model answered the same requests again and the same judge graded it. No cheaper model can be expected to beat this. It is context only: the 90.0% bar does not move.

- **invoice-extraction (v3):** Sonnet 5.5 agrees with itself 94% of the time [likely 90–96%]. Haiku 5.5's 47% is about 51% of what's achievable.

## Savings by feature

Biggest dollar saving first.

| Feature | Now | Tested | Passed | Pass rate | Likely range | Cost per 1,000 | $ saved per 1,000 | % saved | Verdict |
|---|---|---|---:|---:|---|---:|---:|---:|---|
| invoice-extraction (v3) | Sonnet 5.5 | Haiku 5.5 | 142/300 | 47% | 41.8% to 53.0% | $10.22 → $0.83 | $9.39 | 92% | Fail |


## Insights

### Most expensive requests

| Feature | Request | Prompt | Answer | Cost now |
|---|---|---:|---:|---:|
| invoice-extraction | `invoice-92627663` Invoice no: 92627663 Date of issue: 05/12/2018 Seller: Client: Solis Group Nguyen, Ray and Allen 161 Michael Squares 415 Kenneth Locks Fernandezmouth, OK 58557 … | 2,175 | 1,904 | $0.02 |
| invoice-extraction | `invoice-80028090` Invoice no: 80028090 Date of issue: 11/20/2018 Seller: Client: Shaw-Miller Burke-Gordon 41968 Kevin Locks Unit 0044 Box Vaughnhaven, NC 80627 4449 DPO AA 80093 … | 2,118 | 1,829 | $0.02 |
| invoice-extraction | `invoice-12456262` Invoice no: 12456262 Date of issue: 02/22/2012 Seller: Client: Williams and Sons Medina-Kennedy 655 Stephanie Inlet 217 Veronica Glen East James, DC 00603 Floyd… | 2,119 | 1,601 | $0.02 |
| invoice-extraction | `invoice-86602235` Invoice no: 86602235 Date of issue: 04/03/2021 Seller: Client: Yoder Inc Barnes-Morton 0908 Corey Key 329 Marcia Lodge East Bobbymouth, KY 79023 Port Markview, … | 2,168 | 1,579 | $0.02 |
| invoice-extraction | `invoice-43846862` Invoice no: 43846862 Date of issue: 01/10/2017 Seller: Client: Phillips PLC USCGC Harrington FPO AE 01096 Elliott, Moreno and Garcia 085 Schmitt Loaf Apt. 207 K… | 2,202 | 1,571 | $0.02 |

## Failures

| Tested | Feature | Requests | Score | What was different (original → cheaper model) |
|---|---|---:|---:|---|
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…enniferville, PA 98601" → "…enniferville PA 98601"; seller › address: "356 Kyle Vista New James, MA 46228" → "356 Kyle Vista New James MA 46228" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Morrowmouth, AK 77182" → "… Morrowmouth AK 77182" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…9 Burtonstad, NE 12662" → "…9 Burtonstad NE 12662"; seller › address: "… New Marilyn, WA 49740" → "… New Marilyn WA 49740" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Pattersonton, HI 63052" → "…Pattersonton HI 63052"; line_items #2 › description: "…er Intel i5v 8GV 1Tbv WIN…" → "…er Intel i5v8GV 1Tbv WIN…"; seller › address: "…67 Doyleport, SC 14345" → "…67 Doyleport SC 14345" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…n Harperport, TN 23702" → "…n Harperport TN 23702" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…orth William DC 96680" → "…orth William, DC 96680"; seller › address: "72057 Castillo Via Deniseshire KY 95233" → "72057 Castillo Via Deniseshire, KY 95233" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "8621 Maria Fords North Miguel, KS 38601" → "8621 Maria Fords North Miguel KS 38601"; seller › address: "…leriechester, AZ 99439" → "…leriechester AZ 99439" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "0243 Adkins Shoals Westchester, AK 72317" → "0243 Adkins Shoals Westchester AK 72317"; seller › address: "673 Ryan Loop Rodriguezhaven, NE 81351" → "673 Ryan Loop Rodriguezhaven NE 81351" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Zacharyshire, WI 95033" → "…Zacharyshire WI 95033"; seller › address: "…83 New Laura, WA 77568" → "…83 New Laura WA 77568" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "8747 Charles Alley Sherrybury, CT 27957" → "8747 Charles Alley Sherrybury CT 27957"; seller › address: "6341 Pamela Views Smithtown, DC 63428" → "6341 Pamela Views Smithtown DC 63428" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…th Hollyberg, NH 35858" → "…th Hollyberg NH 35858"; seller › address: "…03 Lake Jane, MA 15473" → "…03 Lake Jane MA 15473" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › address: "PSC 4501, Box 4964 APO AA 03160" → "PSC 4501 Box 4964 APO AA 03160" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "802 Pamela Mission Matthewview, IL 73213" → "802 Pamela Mission Matthewview IL 73213"; seller › address: "… Pamelamouth, SC 83489" → "… Pamelamouth SC 83489" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…5 East Jared, NJ 51167" → "…5 East Jared NJ 51167"; seller › address: "…chaelborough, NE 70613" → "…chaelborough NE 70613" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "70134 Bridges Plains Priceton, CO 07903" → "70134 Bridges Plains Priceton CO 07903"; seller › address: "…eredithburgh, ND 48117" → "…eredithburgh ND 48117" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › name: "Smith, Landry and Ruiz" → "Smith Landry and Ruiz"; seller › address: "4646 Joshua Ranch South Karen, ME 87798" → "4646 Joshua Ranch South Karen ME 87798" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "PSC 3715, Box 5395 APO AE 90242" → "PSC 3715 Box 5395 APO AE 90242"; line_items #1 › description: "…lor Block Hem NWT Size 1…" → "…lor Block Helm NWT Size 1…"; seller › address: "8415 Suarez Rapids Hicksfort, FL 60166" → "8415 Suarez Rapids Hicksfort FL 60166" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "217 Veronica Glen Floydton, AZ 76011" → "217 Veronica Glen Floydton AZ 76011"; seller › address: "655 Stephanie Inlet East James, DC 00603" → "655 Stephanie Inlet East James DC 00603" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Brianchester, MI 84023" → "…Brianchester MI 84023"; line_items #3 › description: "…he Child COS BABY Mini Fi…" → "…he Child COSBABY Mini Fi…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…st Adrianton, OR 66623" → "…st Adrianton OR 66623"; seller › address: "PSC 4671, Box 8111 APO AA 17287" → "PSC 4671 Box 8111 APO AA 17287" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "PSC 8737, Box 8683 APO AE 12600" → "PSC 8737 Box 8683 APO AE 12600"; seller › address: "PSC 9675, Box 3115 APO AP 66862" → "PSC 9675 Box 3115 APO AP 66862" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…East Heather, OK 70218" → "…East Heather OK 70218"; seller › address: "…Nicholsville, NC 06077" → "…Nicholsville NC 06077" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Crystalland, ND 67903" → "… Crystalland ND 67903"; seller › address: "…Zacharymouth, NE 79246" → "…Zacharymouth NE 79246" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…ie Andreside, AL 50687" → "…ie Andreside AL 50687"; seller › address: "…New Kimberly, WV 35092" → "…New Kimberly WV 35092" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Rebeccamouth, MI 17974" → "…Rebeccamouth MI 17974"; line_items #2 › description: "…er Intel i5v 8GV 1Tbv WIN…" → "…er Intel i5v8GV 1Tbv WIN…"; line_items #6 › description: "…Core 2216 2. .6GHz /8GB/25…" → "…Core 2216 2.6GHz /8GB/25…" (+1 more) |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…h Bradleyton NC 21207" → "…h Bradleyton, NC 21207"; seller › address: "…Daniellebury MI 72789" → "…Daniellebury, MI 72789" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "306 Valdez Run Edwardsmouth, DC 53145" → "306 Valdez Run Edwardsmouth DC 53145"; line_items #1 › description: "… Cuphead Mug man Mecup Br…" → "… Cuphead Mugman Mecup Br…"; seller › address: "789 Ramirez Row Jeffreybury, SC 21462" → "789 Ramirez Row Jeffreybury SC 21462" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…768 Hornbury, CT 89077" → "…768 Hornbury CT 89077"; seller › address: "…t Cindyshire, CO 65813" → "…t Cindyshire CO 65813" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…6 Lake Karen, NM 55829" → "…6 Lake Karen NM 55829"; seller › address: "…h Melanieton, VA 36822" → "…h Melanieton VA 36822"; seller › name: "Jenkins, Green and Strickland" → "Jenkins Green and Strickland" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "6424 Terry Cliff New Jacob, RI 57421" → "6424 Terry Cliff New Jacob RI 57421"; seller › address: "… West Amanda, MN 41051" → "… West Amanda MN 41051" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "959 Michael Ridges Carterhaven, MO 19856" → "959 Michael Ridges Carterhaven MO 19856"; seller › address: "…ivingstonton, VT 48889" → "…ivingstonton VT 48889" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…92 Lisahaven, NY 75573" → "…92 Lisahaven NY 75573"; seller › address: "…s Dudleyport, GA 24388" → "…s Dudleyport GA 24388" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Sullivanbury, TN 83437" → "…Sullivanbury TN 83437"; seller › address: "40533 Joseph Summit Davistown, ME 15851" → "40533 Joseph Summit Davistown ME 15851" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Oscarchester, KS 93753" → "…Oscarchester KS 93753"; seller › address: "3122 Gene Mountain Marcport, AK 52348" → "3122 Gene Mountain Marcport AK 52348" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "685 Daniel Alley Audreyview OR 28942" → "685 Daniel Alley Audreyview, OR 28942"; seller › address: "… Holdershire CO 20226" → "… Holdershire, CO 20226" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…68 Jeanville, CO 37508" → "…68 Jeanville CO 37508"; seller › address: "…h Victorfurt, CO 37971" → "…h Victorfurt CO 37971" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "2308 Sarah Island South Larry, NH 84344" → "2308 Sarah Island South Larry NH 84344"; seller › address: "9294 Tina Plains East Emily, IL 26489" → "9294 Tina Plains East Emily IL 26489" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Brandonport, NC 62378" → "… Brandonport NC 62378"; line_items: 3 items → 2; seller › address: "…s Dennistown, MD 47477" → "…s Dennistown MD 47477" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… North Sarah, WV45252" → "… North Sarah WV45252"; seller › address: "…t Leslieport, MS 04768" → "…t Leslieport MS 04768" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "94800 Diane Via Kellybury, MN 10858" → "94800 Diane Via Kellybury MN 10858"; seller › address: "…Port Melissa, NY 40256" → "…Port Melissa NY 40256" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "PSC 7928, Box 7446 APO AE 33867" → "PSC 7928 Box 7446 APO AE 33867"; seller › address: "…est Samantha, KS 31457" → "…est Samantha KS 31457" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "7698 Davis Freeway Rachelport, CO 79421" → "7698 Davis Freeway Rachelport CO 79421"; seller › address: "… Gregoryberg, NM 46284" → "… Gregoryberg NM 46284" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #1 › description: "…ss sleeveless, size UK 12" → "…ss sleeveles, size UK 12" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › address: "…464 Johnview, OH 74615" → "…464 Johnview OH 74615" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Ericborough, IL 39257" → "… Ericborough IL 39257"; seller › address: "…ard Park Apt. 046 East Matthew, MI 14088" → "…ard Park Apt 046 East Matthew MI 14088" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Port Kristen, SD 88510" → "…Port Kristen SD 88510"; seller › address: "0340 Moran Port Pattonborough, WI 65859" → "0340 Moran Port Pattonborough WI 65859" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… New lanside WV 53879" → "… New lanside, WV 53879"; seller › address: "… Port Gloria TN 84764" → "… Port Gloria, TN 84764" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…est Loristad, WY 38537" → "…est Loristad WY 38537"; seller › address: "…lexanderstad, NH 49836" → "…lexanderstad NH 49836" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "90829 Jill Plain East Stacy PA 48537" → "90829 Jill Plain East Stacy, PA 48537"; seller › address: "… Margaretton WA 58752" → "… Margaretton, WA 58752" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…t Kristyport, DC 95110" → "…t Kristyport DC 95110"; seller › address: "PSC 9667, Box 7958 APO AP 21099" → "PSC 9667 Box 7958 APO AP 21099" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Jefferyburgh, SC 27960" → "…Jefferyburgh SC 27960"; seller › address: "…1 North Lisa, HI 19378" → "…1 North Lisa HI 19378" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…North Shelby, ND 14461" → "…North Shelby ND 14461"; seller › address: "886 Valerie Way Robertfort, AZ 94445" → "886 Valerie Way Robertfort AZ 94445" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "9310 Luis Club West Andrea, IA 85378" → "9310 Luis Club West Andrea IA 85378"; seller › address: "… Bradleyport, AZ 49946" → "… Bradleyport AZ 49946" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "620 Allen Ports Jamestown, NM 45303" → "620 Allen Ports Jamestown NM 45303" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Angelaville, AK 95465" → "… Angelaville AK 95465"; seller › address: "…0 Michaelton, PA 34086" → "…0 Michaelton PA 34086" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "34813 Davis Views Jasonhaven, MO 32671" → "34813 Davis Views Jasonhaven MO 32671"; seller › address: "…ke Kellyview, NH 03078" → "…ke Kellyview NH 03078" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "439 Emma Trace South Dannyberg WI 23002" → "439 Emma Trace South Dannyberg, WI 23002"; seller › address: "…386 Dawnstad DC 17193" → "…386 Dawnstad, DC 17193" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…h Ronaldbury AZ 91030" → "…h Ronaldbury, AZ 91030"; seller › address: "…t Alexandria AR 97978" → "…t Alexandria, AR 97978" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Samanthaton, AR 01797" → "… Samanthaton AR 01797"; seller › address: "668 Marie Isle New Kimberg, AR 92381" → "668 Marie Isle New Kimberg AR 92381" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…m Knolls Apt. 628 Andreaside, UT 62682" → "…m Knolls Apt 628 Andreaside UT 62682"; seller › address: "…st Lisaville, DC 67918" → "…st Lisaville DC 67918" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…9 North Kari, LA 34931" → "…9 North Kari LA 34931"; seller › address: "…33 Odomville, DC 06454" → "…33 Odomville DC 06454" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "1478 Carr Lane Port George, ND 31020" → "1478 Carr Lane Port George ND 31020"; seller › address: "14292 Leslie Ford Evansview, OK43757" → "14292 Leslie Ford Evansview OK43757" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "138 Taylor Shores Port Mary, WY 68962" → "138 Taylor Shores Port Mary WY 68962"; seller › address: "…06 Lorimouth, MO 13585" → "…06 Lorimouth MO 13585" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…outh Cameron, MO 61064" → "…outh Cameron MO 61064"; line_items #4 › description: "…rIntel i5 8GITENOMF.NVDA…" → "…rIntel i5 8G ITENOMF.NVDA…"; seller › address: "97614 Timothy Plaza Mooreview, FL 34546" → "97614 Timothy Plaza Mooreview FL 34546" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…18 Bryanfurt, CO 16408" → "…18 Bryanfurt CO 16408"; seller › address: "…niferborough, ID 77615" → "…niferborough ID 77615" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "607 Pearson Plaza New Jeffrey, NJ 42303" → "607 Pearson Plaza New Jeffrey NJ 42303" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "8616 Flores Vista Markstad, PA 32021" → "8616 Flores Vista Markstad PA 32021"; client › name: "Morris, Gentry and Nguyen" → "Morris Gentry and Nguyen"; seller › address: "… Mendozabury, HI 51398" → "… Mendozabury HI 51398" (+1 more) |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…ra Ridge Apt. 731 West Katherine, MA 65…" → "…ra Ridge Apt 731 West Katherine MA 65969"; seller › address: "…t Robertfort, IN 78530" → "…t Robertfort IN 78530" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | client › address: "PSC 1100, Box 6819 APO AP 69267" → "PSC 1100 Box 6819 APO AP 69267" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…lizabethbury, MO 57836" → "…lizabethbury MO 57836"; seller › address: "065 Anthony Prairie Morganfurt, AR 58377" → "065 Anthony Prairie Morganfurt AR 58377" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…e East Jared OR 03244" → "…e East Jared, OR 03244"; seller › address: "…rt Lancefurt NV 06191" → "…rt Lancefurt, NV 06191" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › name: "Golden, Gross and Rivera" → "Golden Gross and Rivera" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › address: "6756 Morgan Lakes Port Derek, AK 56886" → "6756 Morgan Lakes Port Derek AK 56886" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…e 213 Wustad, NC 65483" → "…e 213 Wustad NC 65483"; client › name: "Jacobs, Patterson and Church" → "Jacobs Patterson and Church"; line_items #5 › vat_rate_percent: 0 → 10 (+2 more) |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › address: "…ntgomeryburg", OR 70049" → "…ntgomeryburg OR 70049" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "7297 Smith Roads Lake Sherri, TN 88469" → "7297 Smith Roads Lake Sherri TN 88469"; seller › address: "…7 East James, MA 63095" → "…7 East James MA 63095" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Veronicatown, NC 12403" → "…Veronicatown NC 12403"; seller › address: "365 Tyler Plaza Lake Jessica, ND 82382" → "365 Tyler Plaza Lake Jessica ND 82382" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…01 New Laura, DC 84719" → "…01 New Laura DC 84719"; seller › address: "41474 Alexa Valley Maddoxside, DC 90699" → "41474 Alexa Valley Maddoxside DC 90699" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › address: "2180 Huffman Curve Jackville, ND 19375" → "2180 Huffman Curve Jackville ND 19375" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › address: "… Lake Lauren, FL 85948" → "… Lake Lauren FL 85948" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…ort Samantha ID 90647" → "…ort Samantha, ID 90647"; seller › address: "…8 Tracyshire WI 66027" → "…8 Tracyshire, WI 66027" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "81225 Steven Street Kerrmouth, NY 78258" → "81225 Steven Street Kerrmouth NY 78258"; seller › address: "4154 Jennifer Vista Tracyfort, MN 65215" → "4154 Jennifer Vista Tracyfort MN 65215" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "329 Marcia Lodge Port Markview, AL 25138" → "329 Marcia Lodge Port Markview AL 25138"; line_items #2 › description: "…Area Rug Soft Mat Palm Le…" → "…Area Rug Sofa Mat Palm Le…"; seller › address: "0908 Corey Key East Bobbymouth, KY 79023" → "0908 Corey Key East Bobbymouth KY 79023" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…2 Howellberg, WI 25854" → "…2 Howellberg WI 25854"; seller › address: "…3 Osbornland, PA 76183" → "…3 Osbornland PA 76183" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Richardmouth, CA 87376" → "…Richardmouth CA 87376"; seller › address: "…ristopherton, VA 87978" → "…ristopherton VA 87978" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… New Loretta, NH 77733" → "… New Loretta NH 77733"; seller › address: "…orth Antonio, KS 84993" → "…orth Antonio KS 84993" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Christopher, KS 80815" → "… Christopher KS 80815"; seller › address: "…l Youngmouth, KY 32938" → "…l Youngmouth KY 32938" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…9 Mariamouth, UT 44968" → "…9 Mariamouth UT 44968"; seller › address: "237 Steven Views Lake Robert, MI 28151" → "237 Steven Views Lake Robert MI 28151" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…rth Victoria, MI 38860" → "…rth Victoria MI 38860"; seller › address: "… Lake Nathan, MO 18866" → "… Lake Nathan MO 18866" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #2 › description: "…ing PC 4.2GHZ Computer 8G…" → "…ing PC 4.2GHz Computer 8G…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Heights Apt. 974 North Ryantown, TX 02…" → "… Heights Apt 974 North Ryantown TX 02748"; client › name: "Moore, Hall and Figueroa" → "Moore Hall and Figueroa"; seller › address: "77336 Steven Plains East Ann, DC 60349" → "77336 Steven Plains East Ann DC 60349" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…86 Tammyfurt, RI 24469" → "…86 Tammyfurt RI 24469"; seller › address: "…lliamsonport, NM 97897" → "…lliamsonport NM 97897" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…67 Silvaland, MN 16233" → "…67 Silvaland MN 16233"; seller › address: "…t Joshuafort, OK49084" → "…t Joshuafort OK49084" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "PSC 8001, Box 1211 APO AP 77071" → "PSC 8001 Box 1211 APO AP 77071"; seller › address: "…Dylanborough, MS 91324" → "…Dylanborough MS 91324" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Perezchester RI 36940" → "…Perezchester, RI 36940"; seller › address: "…arloschester DC 24903" → "…arloschester, DC 24903" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "9260 Gutierrez Pass New Derek, SC 13007" → "9260 Gutierrez Pass New Derek SC 13007"; seller › address: "… West Joshua, AZ 20100" → "… West Joshua AZ 20100" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…359 New Jose, NC 55061" → "…359 New Jose NC 55061"; seller › address: "…lexanderland, VT 83464" → "…lexanderland VT 83464" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Kennethmouth, NV 76378" → "…Kennethmouth NV 76378"; seller › address: "…Bautistafurt, FL 80497" → "…Bautistafurt FL 80497" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…1 Victorfort, KY 65016" → "…1 Victorfort KY 65016"; seller › address: "…Lake Carolyn, MN 88734" → "…Lake Carolyn MN 88734" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…h Sarahmouth, MN 36061" → "…h Sarahmouth MN 36061"; seller › address: "…134 Mayoport, IL 75224" → "…134 Mayoport IL 75224" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "138 Stephanie Keys Joycemouth, KS 06054" → "138 Stephanie Keys Joycemouth KS 06054"; seller › address: "185 Stewart Mall Phillipsland, AK 27118" → "185 Stewart Mall Phillipsland AK 27118" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Port Matthew, MS 47751" → "…Port Matthew MS 47751"; seller › address: "…2 Robertfurt, IN 29490" → "…2 Robertfurt IN 29490" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "378 Elijah Divide North Sharon, NM 63947" → "378 Elijah Divide North Sharon NM 63947"; seller › address: "0258 Katie Terrace Lake Joseph, DC 99273" → "0258 Katie Terrace Lake Joseph DC 99273" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › address: "… Maureenside, DE 84080" → "… Maureenside DE 84080" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Stewartfort, KS 31161" → "… Stewartfort KS 31161"; seller › address: "4425 Ricky Flat Michaelview, MI 08322" → "4425 Ricky Flat Michaelview MI 08322" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Singletonton, MN 12547" → "…Singletonton MN 12547"; seller › address: "7758 Robbins Port Morganmouth, WY 15331" → "7758 Robbins Port Morganmouth WY 15331" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "38137 Tran Vista Louisland, AZ 06320" → "38137 Tran Vista Louisland AZ 06320" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Brookemouth, TN 17425" → "… Brookemouth TN 17425"; seller › address: "…hristianstad, VT 67126" → "…hristianstad VT 67126" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…th Jacobstad, CT 77222" → "…th Jacobstad CT 77222"; seller › address: "PSC 0033, Box 7503 APO AE 92369" → "PSC 0033 Box 7503 APO AE 92369" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…hanieborough, MN 40920" → "…hanieborough MN 40920"; line_items #1 › description: "…, Power, A/V," → "…, Power, A/V" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #3 › description: "…B 120GB SSD+ 1TB Win10 WI…" → "…B 120GB SSD+1TB Win10 WI…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Zacharystad, NH 23026" → "… Zacharystad NH 23026"; seller › address: "016 Devin Points West Oscar, WV 54780" → "016 Devin Points West Oscar WV 54780" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…asseychester CO 35372" → "…asseychester, CO 35372"; seller › address: "…s Wilsonfurt TX 17884" → "…s Wilsonfurt, TX 17884" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › address: "41968 Kevin Locks Vaughnhaven, NC 80627" → "41968 Kevin Locks Vaughnhaven NC 80627" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…rthjoelhaven, HI 29120" → "…rthjoelhaven HI 29120"; client › name: "Nguyen, Ray and Allen" → "Nguyen Ray and Allen"; line_items #1 › description: "… Scene Hand Knotted Silk…" → "… Scene Hand and Knotted Silk…" (+1 more) |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "903 Rowe Parks Carrieburgh, AR 83973" → "903 Rowe Parks Carrieburgh AR 83973"; seller › address: "…Debraborough, RI 59743" → "…Debraborough RI 59743" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…t Donaldfort, DC 14910" → "…t Donaldfort DC 14910"; seller › address: "…Emilyborough, AL 98737" → "…Emilyborough AL 98737" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #4 › description: "…Slippers Zip Fastening 350…" → "…Slippers Zipfastening 350…" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Kennethburgh, RI 28039" → "…Kennethburgh RI 28039"; seller › address: "…obsonchester, CA 65720" → "…obsonchester CA 65720" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "PSC 4579, Box 9565 APO AP 50180" → "PSC 4579 Box 9565 APO AP 50180"; seller › address: "8648 Johnston Street Markmouth, CT 87013" → "8648 Johnston Street Markmouth CT 87013" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…nninghamland, MO 52038" → "…nninghamland MO 52038" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…th Lindaside, VT 52983" → "…th Lindaside VT 52983"; seller › address: "… Rodneymouth, CT 43616" → "… Rodneymouth CT 43616" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "9614 Raymond View West Misty, NE 77361" → "9614 Raymond View West Misty NE 77361"; line_items #6 › description: "…SCPH-39000 " Aqua Color " I TESTED 1…" → "…SCPH-39000 "Aqua Color" I TESTED 1…"; seller › address: "8873 Tasha Lake West Katelyn, SD 70525" → "8873 Tasha Lake West Katelyn SD 70525" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Butlermouth, MD 94016" → "… Butlermouth MD 94016"; seller › address: "…ake Lisafort, AZ 26815" → "…ake Lisafort AZ 26815" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Michaelview, IA 45666" → "… Michaelview IA 45666"; line_items #2 › description: "…oss New Hard cover Englis…" → "…oss New Hardcover Englis…"; seller › address: "2948 Cheryl Wells Scotthaven, WI 35189" → "2948 Cheryl Wells Scotthaven WI 35189" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…858 Rayville, AZ 10556" → "…858 Rayville AZ 10556"; seller › address: "…690 Seanberg, DE 85994" → "…690 Seanberg DE 85994" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Jasmineburgh NE 57893" → "…Jasmineburgh, NE 57893"; seller › address: "3613 Sherri Meadow New Justin TX 45931" → "3613 Sherri Meadow New Justin, TX 45931" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Kirkborough, DE 67708" → "… Kirkborough DE 67708"; seller › address: "…h Shawnburgh, ID 35022" → "…h Shawnburgh ID 35022" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…w Andreaside, WI 21028" → "…w Andreaside WI 21028"; line_items #1 › description: "…ids Children Gift Cute T…" → "…ids Childrens Gift Cute T…"; seller › address: "…East Richard, MI 82755" → "…East Richard MI 82755" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…0 Robertview TX 80736" → "…0 Robertview, TX 80736"; seller › address: "… Anthonyside TX 66837" → "… Anthonyside, TX 66837" |
| Haiku 5.5 | invoice-extraction | 1 | 3/5 | line_items #1 › description: "…on "PREORDER"" → "…on "PREORDER "" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "31391 Shannon Pine Port Jimmy, TN 27732" → "31391 Shannon Pine Port Jimmy TN 27732"; client › name: "Wagner, Brown and Moore" → "Wagner Brown and Moore"; seller › address: "PSC 6790, Box 1966 APO AA 64461" → "PSC 6790 Box 1966 APO AA 64461" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…New Ryanside, SC 39728" → "…New Ryanside SC 39728"; seller › address: "…Stephensbury, NC 34871" → "…Stephensbury NC 34871" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…838 Lunastad NY 64122" → "…838 Lunastad, NY 64122"; seller › address: "… Sandramouth ID 78920" → "… Sandramouth, ID 78920" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Lake Robert, KY 09423" → "… Lake Robert KY 09423"; seller › address: "54132 Jessica Wall Patriciaton, ME 99149" → "54132 Jessica Wall Patriciaton ME 99149" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Randolphstad, CA 25528" → "…Randolphstad CA 25528"; seller › address: "…emingchester, CO 70749" → "…emingchester CO 70749" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "38424 Johnson Route Nicoleland, TX 52590" → "38424 Johnson Route Nicoleland TX 52590"; line_items #1 › description: "…op Inlay Kit chen Table w…" → "…op Inlay Kitchen Table w…"; seller › address: "900 Chad Estates Munozburgh, MO 24170" → "900 Chad Estates Munozburgh MO 24170" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "832 Shane Gateway West Justin, CA 49833" → "832 Shane Gateway West Justin CA 49833"; line_items #7 › vat_rate_percent: 10 → 0; seller › address: "…Deborahmouth, MN 59310" → "…Deborahmouth MN 59310" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "9456 Marc Loaf Keithtown, OR 03404" → "9456 Marc Loaf Keithtown OR 03404"; seller › address: "… Circles Apt. 821 Hicksbury, IN 99247" → "… Circles Apt 821 Hicksbury IN 99247" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…h Sharonstad, OR 79299" → "…h Sharonstad OR 79299" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "8218 Kelly Mountains Bishopfort, CO40626" → "8218 Kelly Mountains Bishopfort CO40626"; seller › name: "Morgan, Moss and Bush" → "Morgan Moss and Bush" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…ke Jennaland, CA 14762" → "…ke Jennaland CA 14762" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | seller › name: "Garcia, Powell and Osborne" → "Garcia Powell and Osborne" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Michelleland, AZ 02670" → "…Michelleland AZ 02670"; seller › address: "89817 Joseph Trail Port Carmen, KS 65014" → "89817 Joseph Trail Port Carmen KS 65014" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…izabethmouth, MA 80380" → "…izabethmouth MA 80380"; seller › address: "…h Victorbury, NJ 09179" → "…h Victorbury NJ 09179" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…uth Jonathan, AK 18373" → "…uth Jonathan AK 18373"; line_items #1 › description: "… 120GB SSD+1TB Win10 WIF…" → "… 120GB SSD+1 TB Win10 WIF…"; line_items #5 › description: "… 120GB SSD+2TB HD8570 Wi…" → "… 120GB SSD+2 TB HD8570 Wi…" (+1 more) |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | line_items #2 › description: "…ndle w/extra s tested" → "…ndle w/extras tested" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "05025 Mary Fall Mackside, OR 70036" → "05025 Mary Fall Mackside OR 70036" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Thompsonberg, AL 63203" → "…Thompsonberg AL 63203"; seller › address: "…ort Miahaven, IL 59645" → "…ort Miahaven IL 59645" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…7 Curtisland, MO 66045" → "…7 Curtisland MO 66045"; seller › address: "20762 Wright Island Perryfort, NC 50103" → "20762 Wright Island Perryfort NC 50103" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…6 Smithmouth, MO 96262" → "…6 Smithmouth MO 96262"; seller › address: "… Travismouth, MN 45326" → "… Travismouth MN 45326" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Thomasmouth, MT 23614" → "… Thomasmouth MT 23614"; seller › address: "… Hannahhaven, SC 16881" → "… Hannahhaven SC 16881" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Richardfurt, NV 89323" → "… Richardfurt NV 89323"; seller › address: "…3 West Tammy, WI 40412" → "…3 West Tammy WI 40412" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Timothytown, MS 10460" → "… Timothytown MS 10460"; seller › address: "…82 West John, GA 03631" → "…82 West John GA 03631" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "6481 Brenda Mills Medinaville, AR 71900" → "6481 Brenda Mills Medinaville AR 71900"; seller › address: "…e Petermouth, ID 35934" → "…e Petermouth ID 35934" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "… Jaclynshire, GA 60987" → "… Jaclynshire GA 60987"; seller › address: "…th Rogerland, NC 21168" → "…th Rogerland NC 21168" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…Fraziershire, NY 14255" → "…Fraziershire NY 14255"; seller › address: "… Lunachester, AZ 52099" → "… Lunachester AZ 52099" |
| Haiku 5.5 | invoice-extraction | 1 | 2/5 | client › address: "…279 Chenstad, CO 51180" → "…279 Chenstad CO 51180"; seller › address: "…West Patrick, CO 12332" → "…West Patrick CO 12332" |

## How to read this report

- **Pass:** the cheaper model's pass rate is at least 90.0%. Set your own bar with `--min-pass-rate`.
- **Too few tested:** fewer than 20 requests were graded, so it is not a pass or a fail yet. Set the minimum with `--min-requests`.
- **Likely range:** how much the pass rate could move on other requests (95% confidence). Testing more requests narrows it.
- **Feature / version:** the tag in your logs for the part of your product that sent the request, and the prompt version it used.
- **Costs:** per 1,000 requests at standard API prices, from the tokens each model used; your current model's cost comes from your logs. This test ran on the Batch API (half price) and cost $3.90.
- **Failure:** the answer was not as good as your original (the grader marked it down), or it broke the format your app relies on.
- **Grader agreement:** the grader and triage's own format checks gave the same verdict 47.3% [41.8%–53.0%], n=300.
- **Noise floor:** how often your current model agrees with its own earlier answers when asked again, graded the same way. It shows how much of a cheaper model's gap is the original's own inconsistency; it is never a switch and never lowers the bar.
- **Errors:** requests that errored, expired or were canceled have no answer to grade; they are counted separately, never as failures.

Source: `replay.jsonl` · Generated 2026-12-18 14:06 UTC
