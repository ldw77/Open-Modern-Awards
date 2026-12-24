# Blind AI review of Retail overtime v1

A separate AI reviewer received the 12 scenario narratives and their supplied facts, plus the pinned award. It did not receive the evaluator, expected answers, validation report or earlier conversation. I compared its results with a fresh run of the frozen checker. This review uses synthetic facts and a shared award source. Human payroll or legal sign-off remains pending. [Pinned award](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Table_10).

## Results

The reviewer matched the evaluator for every published payable or zero result. It agreed with the public holiday scope exclusion. For R10 it agreed that the pilot withholds payment, and identified a case where the known span trigger is sufficient to determine the overtime amount.

Clock ranges are local minutes from midnight. End minutes are exclusive. The bands column lists overtime minutes in rate order.

| Case | Review | Qualifying ranges and bands | Amount |
|---|---|---|---:|
| R01 | Permanent change meets the stated notice requirement. Consultation was outside the facts supplied. | None | A$0.00 |
| R02 | Mutual agreement before arrival supports the change. The emergency excludes the one-off extra-time rule. | None | A$0.00 |
| R03 | Saturday span, Level 2 | Item (ii) 410–420. 10 min at 150%. | A$7.11 |
| R04 | Newsagency opening extension | Item (ii) 295–300. 5 min at 150%. | A$3.48 |
| R05 | Late trading extends the Sunday span to 11 pm | Item (ii) 1380–1395. 15 min at 200%. | A$13.91 |
| R06 | The one-off change accounts for 20 extra minutes. Its first 10 minutes also fall outside the usual span. | Item (i) 450–480, (ii) 405–420, (iii) 410–430. 55 distinct min at 150%. | A$38.24 |
| R07 | Nine-hour cap reached with 179 overtime minutes already worked | Item (iii) 1170–1173. 1 min at 150% and 2 min at 200%. | A$2.55 |
| R08 | Confirmed eleven-hour day reaches its cap | Item (iii) 1146–1148. 2 min at 150%. | A$1.39 |
| R09 | Six plus five days fails the paired-week exception. The supplied review attributes the evaluated 30 minutes to the sixth day. | Item (iii) 600–630. 30 min at 200%. | A$32.67 |
| R10 | The pilot withholds the amount because roster evidence is missing. The known span trigger covers the full interval. | Item (ii) 1270–1290. 20 min at 150%. Any item (iii) minutes would overlap. | A$13.91 by span alone |
| R11 | Public holidays are outside the frozen pilot. The reviewer separately calculated 30 minutes at the public holiday overtime rate using the asserted synthetic facts. | Item (i) 1230–1260. 30 min at 250%. | A$34.77 outside pilot scope |
| R12 | Seventeen minutes above the confirmed ordinary-hours balance, Level 3 | Item (i) 940–957. 17 min at 150%. | A$12.28 |

The reviewer used the published hourly rates and rounded fractional cents half-up after summing the interval. The evaluator rounds each band line before summing. Those methods agree on this set. R05 exercises half-cent rounding and R07 crosses a band. A case where the methods diverge is still needed to validate an explicit rounding policy. [Pinned overtime rates](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Table_11) · [Pinned Schedule B](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Sched_b).

## Findings for the next revision

- **R10 is the clearest evaluator change.** Friday 21:10–21:30 is entirely beyond the 21:00 ordinary span. Every minute qualifies under item (ii), so unknown roster eligibility cannot change the covered minutes or amount. A new version could publish the span-based amount with incomplete roster provenance when a known trigger covers the whole interval. Test a partial-span control where missing roster facts can still change the amount. The frozen checker continues to expect `missing_roster_facts` for R10. [Pinned Table 2](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Table_2) · [Pinned Table 10](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Table_10).
- **R07 and R08 expose a citation choice.** Item (iii) supports both daily-cap results. If item (i) is also read to encompass any lawful cap on ordinary hours, it can support those same minutes. The frozen pilot uses item (i) for the confirmed ordinary-hours balance and item (iii) for the cap. The interpretation affects attribution and leaves the amount unchanged in both cases. [Pinned clause 15](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref461010001).
- **R06 and R09 show the limits of the supplied roster evidence.** R06 supplies the original start, changed start, cause, and reversion, enough to reconstruct the affected interval. R09 supplies the 6+5 day pattern and a reviewed attribution. The day-count rule can determine that the exception fails, but identifying the affected minutes in a full roster still needs a rule and a verified roster record. [Pinned one-off roster change](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref75791760) · [Pinned weekly roster conditions](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref530134757).
