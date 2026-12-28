# Open issues between modules

Things one module needs another role to know or decide. Add new issues to **Open** with the next free number. When one is settled, move its row to **Done** and say how it was settled; keep its number. If the answer changes a shared decision, update `CLAUDE.md` in the same commit.

## Open

| # | For | Issue | What is needed | Raised by |
| --- | --- | --- | --- | --- |
| 14 | Roles 3 and 4 | Issue 13 changed the company data, so two parts of the paper no longer describe it. Section 5a says all 8 groups were found each time and that each group shares exactly the same details. Section 6 was measured on the old companies. | Role 4: update section 5a from `docs/data_sources/links_check.txt`. On seeds 7, 42, 101, 102 and 103, `network.py` now links 142 of 200 shell companies (71%), completes 18 of 40 groups and links none of 2,300 honest companies. It misses the groups that share only an address or only a director, as expected. Linking on one of these alone would find 195 of 200, but also link 339 honest companies. Role 3: update section 6 from the figures below the table. | Role 5, for Role 2 |

**Figures for issue 14.** Measured on 2026-12-28 with the new companies, BACI prices and the same method as the note at the top of the paper. On simulated data.

Section 6, first table (seed 42, 20 company splits; paper figure in brackets):

| | Fraud caught | Alerts that were fraud | Honest payments flagged |
| --- | --- | --- | --- |
| TradeGuard | 97.7% (98.0%) | 95.3% (96.0%) | 0.9% (0.8%) |
| Our flags without the model | 97.0% (96.9%) | 93.3% (93.2%) | 1.3% (1.3%) |
| Any payment unmatched after 180 days | 22.8% (22.9%) | 73.2% (73.6%) | 1.4% (1.4%) |
| Any unmatched payment | 32.7% (33.7%) | 69.1% (69.2%) | 2.5% (2.7%) |

Section 6, second table (seeds 42, 101, 102 and 103 added up; paper figure in brackets):

| Share flagged | Payments | TradeGuard | Flags only | 180-day rule |
| --- | --- | --- | --- | --- |
| Phantom | 245 (243) | 93.5% (97.1%) | 89.4% (88.5%) | 66.1% (67.5%) |
| Undervalued, wrong goods, overpriced | 297 (302) | 99.7% (99.0%) | 100% (100%) | 1.0% (1.7%) |
| Honest, arrived late | 173 (178) | 0% (0%) | 0% (0%) | 0% (0%) |
| Honest, still waiting | 60 (65) | 23.3% (20.0%) | 43.3% (41.5%) | 43.3% (50.8%) |

- Honest delays rank below fraud in 99.7% of pairs (99.4%), and waiting payments below phantoms in 96.5% (94.9%).
- Linked companies kept together: TradeGuard catches 97.3% (96.9%) and flags 0.6% (0.6%); flags alone catch 96.4% (97.4%) and flag 1.4% (1.3%).
- The lower phantom figure comes mostly from the new on-arrival dates (issue 11): with the old companies and the same payments it is already 93.9%.
- Section 5a, group information: still no real gain. Without the two group features, fraud caught changes by 0.1 percentage points or less (seeds 7 and 42).

## Done

| # | For | Issue | How it was settled | Raised by |
| --- | --- | --- | --- | --- |
| 1 | Role 2 | `match.py` only matches goods that arrive on or after the payment date. An `on_arrival` payment dated after its goods arrive will never match, so it will look like a phantom import. | Implemented: generator dates `on_arrival` payments on arrival; covered by data integrity tests. | Role 1 |
| 2 | Roles 2 and 4 | `match.py` ignored goods that arrived more than 365 days after payment, so those payments counted as unmatched. | Limit raised to 730 days, the longest period the import rules allow. This does not delay `no_arrival` flags, which Role 4 sets separately. | Role 1 |
| 3 | Roles 1, 2 and 4 | Pipeline check was pending until `run_pipeline.py` existed. | `python src/run_pipeline.py --input samples` runs without errors on the issue 8 sample. Since 2026-12-27 all six modules run, on the sample and on 5,000 generated payments (demo prices). Run it before every push (`CLAUDE.md` section 6, rule 3). | Role 1 |
| 4 | Role 2 | Reference-price source for the prototype. | BACI HS22 V202601, year 2024, successfully loaded; current datasets use its unit values and matching official product descriptions. Offline illustrative mode remains available. Evaluation is still on generated transactions. See `docs/DATA.md`. | Role 2 |
| 5 | Roles 1 and 4 | Shared transit and allowance days for `no_arrival` had to be agreed. | Roles 1 and 4 agreed fixed cutoffs of 30, 90 and 365 days instead of transit times; see `CLAUDE.md` section 5, `flags.py`. They are team choices, not legal deadlines. Generated delays of up to 730 days are within the matcher limit. | Role 2 |
| 6 | Role 2 | Uniform 1,000-20,000 kg quantities created an approximately USD 49 billion diamond payment. | Fixed with price-dependent weights from bounded shipment budgets (maximum USD 500,000) and six-decimal quantities. Diamonds remain in the data. Regression covers high-value products; regenerated sample max is USD 437,649.83, full max USD 499,766.14. | Role 1 |
| 7 | Roles 1, 2 and 3 | The first messy cases were too easy. Role 2 made them harder, and `match.py` then missed most declarations with a missing or replaced invoice number. | `match.py` now has a second pass that ignores the invoice and needs the same supplier plus matching goods or amount. On four generated 5,000-payment datasets (demo prices), three of them not used for any earlier check, correct links rose from 84.4% to 99.1%, and honest payments with no match fell from 6.2% to 0.3%. Known limit: a declaration with no usable invoice, different goods and a very different amount stays unmatched. Role 2: `docs/data_sources/matching_check.txt` shows the old matcher and is not in the repo; please re-run and commit it. | Role 1 |
| 8 | Role 2 | Waiting labels and matching diagnostic needed final verification. | Role 3 confirmed the waiting labels. Reran the final BACI sample/full matching diagnostic and added docs/data_sources/matching_check.txt. Regenerated on 2026-12-28 after the supplier-name fix in `match.py`: correct links are 56/56 on the sample and 5,811/5,828 on the full data, with two incorrect assignments. | Role 1 |
| 9 | Roles 3, 4 and 5 | Every row in `matches.csv` is an accepted match, even when `match_score` is below 0.60, so no module may filter by score. | Checked on 2026-12-27: with every score set to 0.01 on 5,000 payments, flags, links, scores, alerts and results were identical. The dashboard only displays the score. | Role 1 |
| 10 | Roles 1 and 4 | `match.py` rejected goods that arrived before an `on_arrival` payment, so an honest importer who paid after delivery would get a `no_arrival` flag. | `match.py` now accepts goods that arrived up to 60 days before an `on_arrival` payment, but only if the supplier name is clearly similar, or the invoice or payment_ref is the same. Advance payments are unchanged. The 60 days is a team assumption, not a legal limit. Known limit, accepted by Role 1: a fake `on_arrival` payment can match a leftover shipment from the same supplier. Asking for the same invoice or payment_ref would stop this, but would also wrongly flag honest payments whose invoice number is missing or was replaced. | Role 4 |
| 11 | Role 2 | On-arrival payments needed dates after delivery. | Dates now range from 0 to 60 days after arrival, capped at the snapshot. Sample/full data regenerated and timing regression added. | Role 1 |
| 12 | Role 1 | A fake `on_arrival` payment could match a leftover shipment from the same supplier with a different invoice, and so avoid `no_arrival`. This can happen when the shipment arrived up to 60 days before the payment, no other payment has claimed it, and the goods or amount agree. | Accepted by Role 1 as a known limit; see issue 10. | Role 4 |
| 13 | Role 2 | The company data is too easy to test `network.py`. Each shell group shares its address, director, bank account and previous name exactly, honest companies share nothing, and every director or previous-name field holds at most one name. | `generate_data.py` now connects the eight shell groups in eight ways, some by one or two items only; types details differently, with some dropped letters; uses other companies' current names as previous names; and puts several names in one field. Some honest companies share a building or a director's name. `;` is confirmed as the separator in `directors` and `previous_names`. Payments, declarations and labels are unchanged, so the matching results still hold. Details are in `docs/DATA.md`; results are in `docs/data_sources/links_check.txt`. | Role 4 |

## Reference: legal time limits for advance payments

Goods must reach Sri Lanka within this time after an advance payment (Special Import License and Payment Regulations No. 1 of 2011, Gazette Extraordinary 1739/3 of 2 January 2012, regulation 8):

| Case | Limit |
| --- | --- |
| Most goods, regulation 8(1) | 180 days |
| Machinery and heavy equipment, regulation 8(1) | 365 days |
| Advance payment combined with a letter of credit, regulation 8(2) | 365 days |
| Longer periods covered by a bank guarantee or standby letter of credit, regulation 8(3) | Until the cover ends or 730 days, whichever is first |

Gazette 2493/39 of 18 June 2026 did not change these limits. It added bank reporting to Customs and importer registration. Sources: [2012 gazette](https://faolex.fao.org/docs/pdf/srl207782.pdf), [2026 gazette](https://media.adaderanaenglish.lk/articles/cmqkcg7im0000356qiz3rmj5s/documents/2493-39_20260619_083356_925.pdf), [Cabinet decision, July 2026](https://www.cabinetoffice.gov.lk/cab/index.php?option=com_content&view=article&id=16&Itemid=49&lang=en&dID=14052).
