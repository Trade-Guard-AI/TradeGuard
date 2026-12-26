# Open issues between modules

Things one module needs another role to know or decide. Add new issues to **Open** with the next free number. When one is settled, move its row to **Done** and say how it was settled; keep its number. If the answer changes a shared decision, update `CLAUDE.md` in the same commit.

## Open

| # | For | Issue | What is needed | Raised by |
| --- | --- | --- | --- | --- |
| 5 | Roles 1 and 4 | Generator now includes delays of up to 730 days, within the matcher limit; transit-day assumptions are in `generate_data.py`. | Confirm shared transit and allowance choices before flags integration. This does not establish legal deadlines or resolve issue 2's wider delay coverage. **`no_arrival` part settled (Role 4):** it uses fixed cutoffs of 30, 90 and 365 days, not transit times; see `CLAUDE.md` section 5, `flags.py`. | Role 2 |
| 8 | Roles 2 and 3 | The generator now includes honest outstanding advances, phantoms aged 60–180 days and completed delays of 366–730 days. | **Pasandi (Role 3)**, please confirm whether older honest waits should count as negatives (fraud_type=none, is_legitimate_delay=True, is_open=False). After the agreed labels are in place, rerun `tests/check_generated_matches.py` using the command in `docs/DATA.md`, review the 180-day results, and commit the regenerated `docs/data_sources/matching_check.txt`. | Role 1 |
| 9 | Roles 3, 4 and 5 | Every row in `matches.csv` is an accepted match, even when `match_score` is below 0.60. Matches made without a usable invoice number score lower (0.80 at most). | Use every row and do not filter by `match_score`. Filtering would drop real matches and make honest payments look like phantom imports. A payment is unmatched only if it has no row at all. Showing the score on the dashboard is fine. | Role 1 |
| 11 | Role 2 | The data has no `on_arrival` payment dated after its goods arrive: every one is dated on the arrival date. The fix for issue 10 is therefore only covered by the tests in `tests/test_match.py`, not by the sample or full data. | In `generate_data.py`, date `on_arrival` payments 0 to 60 days after arrival, and never after the snapshot date. | Role 1 |
| 12 | Role 1 | A fake `on_arrival` payment could match a leftover shipment from the same supplier with a different invoice, and so avoid `no_arrival`. This can happen when the shipment arrived up to 60 days before the payment, no other payment has claimed it, and the goods or amount agree. | Decide whether matching goods that arrived before the payment should need more than a similar supplier name, such as the same invoice or payment_ref, or note this as a known limit. | Role 4 |
| 13 | Role 2 | The company data is too easy to test `network.py`. Each shell group shares its address, director, bank account and previous name exactly, honest companies share nothing, and every director or previous-name field holds at most one name. | In `generate_data.py`, add shell groups that share only one or two items, details typed differently within a group, previous names that are another company's current name, several names in one field, and honest companies that share a building or a director's name. Confirm that `;` separates several names in `directors` and `previous_names`; `network.py` assumes it. | Role 4 |

## Done

| # | For | Issue | How it was settled | Raised by |
| --- | --- | --- | --- | --- |
| 1 | Role 2 | `match.py` only matches goods that arrive on or after the payment date. An `on_arrival` payment dated after its goods arrive will never match, so it will look like a phantom import. | Implemented: generator dates `on_arrival` payments on arrival; covered by data integrity tests. | Role 1 |
| 2 | Roles 2 and 4 | `match.py` ignored goods that arrived more than 365 days after payment, so those payments counted as unmatched. | Limit raised to 730 days, the longest period the import rules allow. This does not delay `no_arrival` flags, which Role 4 sets separately. | Role 1 |
| 3 | Roles 1, 2 and 4 | Pipeline check was pending until `run_pipeline.py` existed. | `python src/run_pipeline.py --input samples` runs without errors on the issue 8 sample. `match.py` and `flags.py` run; the other four modules are skipped because they do not exist yet. Each owner runs it again when adding their module (`CLAUDE.md` section 6, rule 3). | Role 1 |
| 4 | Role 2 | Reference-price source for the prototype. | BACI HS22 V202601, year 2024, successfully loaded; current datasets use its unit values and matching official product descriptions. Offline illustrative mode remains available. Evaluation is still on generated transactions. See `docs/DATA.md`. | Role 2 |
| 6 | Role 2 | Uniform 1,000-20,000 kg quantities created an approximately USD 49 billion diamond payment. | Fixed with price-dependent weights from bounded shipment budgets (maximum USD 500,000) and six-decimal quantities. Diamonds remain in the data. Regression covers high-value products; regenerated sample max is USD 437,649.83, full max USD 499,766.14. | Role 1 |
| 7 | Roles 1, 2 and 3 | The first messy cases were too easy. Role 2 made them harder, and `match.py` then missed most declarations with a missing or replaced invoice number. | `match.py` now has a second pass that ignores the invoice and needs the same supplier plus matching goods or amount. On four generated 5,000-payment datasets (demo prices), three of them not used for any earlier check, correct links rose from 84.4% to 99.1%, and honest payments with no match fell from 6.2% to 0.3%. Known limit: a declaration with no usable invoice, different goods and a very different amount stays unmatched. Role 2: `docs/data_sources/matching_check.txt` shows the old matcher and is not in the repo; please re-run and commit it. | Role 1 |
| 10 | Roles 1 and 4 | `match.py` rejected goods that arrived before an `on_arrival` payment, so an honest importer who paid after delivery would get a `no_arrival` flag. | `match.py` now accepts goods that arrived up to 60 days before an `on_arrival` payment, but only if the supplier name is clearly similar, or the invoice or payment_ref is the same. Advance payments are unchanged. The 60 days is a team assumption, not a legal limit. Known limit, accepted by Role 1: a fake `on_arrival` payment can match a leftover shipment from the same supplier. Asking for the same invoice or payment_ref would stop this, but would also wrongly flag honest payments whose invoice number is missing or was replaced. | Role 4 |

## Reference: legal time limits for advance payments

Goods must reach Sri Lanka within this time after an advance payment (Special Import License and Payment Regulations No. 1 of 2011, Gazette Extraordinary 1739/3 of 2 January 2012, regulation 8):

| Case | Limit |
| --- | --- |
| Most goods, regulation 8(1) | 180 days |
| Machinery and heavy equipment, regulation 8(1) | 365 days |
| Advance payment combined with a letter of credit, regulation 8(2) | 365 days |
| Longer periods covered by a bank guarantee or standby letter of credit, regulation 8(3) | Until the cover ends or 730 days, whichever is first |

Gazette 2493/39 of 18 June 2026 did not change these limits. It added bank reporting to Customs and importer registration. Sources: [2012 gazette](https://faolex.fao.org/docs/pdf/srl207782.pdf), [2026 gazette](https://media.adaderanaenglish.lk/articles/cmqkcg7im0000356qiz3rmj5s/documents/2493-39_20260619_083356_925.pdf), [Cabinet decision, July 2026](https://www.cabinetoffice.gov.lk/cab/index.php?option=com_content&view=article&id=16&Itemid=49&lang=en&dID=14052).
