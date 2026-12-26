# Open issues between modules

Things one module needs another role to know or decide. Add new issues to **Open** with the next free number. When one is settled, move its row to **Done** and say how it was settled; keep its number. If the answer changes a shared decision, update `CLAUDE.md` in the same commit.

## Open

| # | For | Issue | What is needed | Raised by |
| --- | --- | --- | --- | --- |
| 3 | Roles 1, 2 and 4 | Full pipeline verification is pending because `run_pipeline.py` does not exist yet. BACI-based sample and full data are available. | `match.py` runs correctly on its own (all 58 sample declarations linked). Run `python src/run_pipeline.py --input samples` once Role 4 supplies it. | Role 1 |
| 5 | Roles 1 and 4 | Generator currently uses simulation delays of at most 338 days, within the matcher limit; transit-day assumptions are in `generate_data.py`. | Confirm shared transit and allowance choices before flags integration. This does not establish legal deadlines or resolve issue 2's wider delay coverage. | Role 2 |
| 8 | Role 2 | The data does not test real delays against phantoms. Every delayed shipment has already arrived by the snapshot, and every phantom is over 400 days old. The simple baseline "flag anything unmatched after 180 days" therefore catches every phantom with no false alarms (250 of 250 in a 5,000-payment test), so our model cannot beat it on phantoms. | In `generate_data.py`, add: (a) honest payments still waiting for goods at the snapshot, some paid 60 to 180 days ago and some more than 180 days ago, mostly machinery, which legally has 365 days; (b) recent phantoms, paid 60 to 180 days ago; (c) a few honest delays of 1 to 2 years. Label the waiting payments as not fraud, and agree with Role 3 whether `is_open` covers them, because `evaluate.py` excludes open payments. See the legal limits below. | Role 1 |
| 9 | Roles 3, 4 and 5 | Every row in `matches.csv` is an accepted match, even when `match_score` is below 0.60. Matches made without a usable invoice number score lower (0.80 at most). | Use every row and do not filter by `match_score`. Filtering would drop real matches and make honest payments look like phantom imports. A payment is unmatched only if it has no row at all. Showing the score on the dashboard is fine. | Role 1 |

## Done

| # | For | Issue | How it was settled | Raised by |
| --- | --- | --- | --- | --- |
| 1 | Role 2 | `match.py` only matches goods that arrive on or after the payment date. An `on_arrival` payment dated after its goods arrive will never match, so it will look like a phantom import. | Implemented: generator dates `on_arrival` payments on arrival; covered by data integrity tests. | Role 1 |
| 2 | Roles 2 and 4 | `match.py` ignored goods that arrived more than 365 days after payment, so those payments counted as unmatched. | Limit raised to 730 days, the longest period the import rules allow. This does not delay `no_arrival` flags, which Role 4 sets separately. | Role 1 |
| 4 | Role 2 | Reference-price source for the prototype. | BACI HS22 V202601, year 2024, successfully loaded; current datasets use its unit values and matching official product descriptions. Offline illustrative mode remains available. Evaluation is still on generated transactions. See `docs/DATA.md`. | Role 2 |
| 6 | Role 2 | Uniform 1,000-20,000 kg quantities created an approximately USD 49 billion diamond payment. | Fixed with price-dependent weights from bounded shipment budgets (maximum USD 500,000) and six-decimal quantities. Diamonds remain in the data. Regression covers high-value products; regenerated sample max is USD 437,649.83, full max USD 499,766.14. | Role 1 |
| 7 | Roles 1, 2 and 3 | The first messy cases were too easy. Role 2 made them harder, and `match.py` then missed most declarations with a missing or replaced invoice number. | `match.py` now has a second pass that ignores the invoice and needs the same supplier plus matching goods or amount. On four generated 5,000-payment datasets (demo prices), three of them not used for any earlier check, correct links rose from 84.4% to 99.1%, and honest payments with no match fell from 6.2% to 0.3%. Known limit: a declaration with no usable invoice, different goods and a very different amount stays unmatched. Role 2: `docs/data_sources/matching_check.txt` shows the old matcher and is not in the repo; please re-run and commit it. | Role 1 |

## Reference: legal time limits for advance payments

Goods must reach Sri Lanka within this time after an advance payment (Special Import License and Payment Regulations No. 1 of 2011, Gazette Extraordinary 1739/3 of 2 January 2012, regulation 8):

| Case | Limit |
| --- | --- |
| Most goods, regulation 8(1) | 180 days |
| Machinery and heavy equipment, regulation 8(1) | 365 days |
| Advance payment combined with a letter of credit, regulation 8(2) | 365 days |
| Longer periods covered by a bank guarantee or standby letter of credit, regulation 8(3) | Until the cover ends or 730 days, whichever is first |

Gazette 2493/39 of 18 June 2026 did not change these limits. It added bank reporting to Customs and importer registration. Sources: [2012 gazette](https://faolex.fao.org/docs/pdf/srl207782.pdf), [2026 gazette](https://media.adaderanaenglish.lk/articles/cmqkcg7im0000356qiz3rmj5s/documents/2493-39_20260619_083356_925.pdf), [Cabinet decision, July 2026](https://www.cabinetoffice.gov.lk/cab/index.php?option=com_content&view=article&id=16&Itemid=49&lang=en&dID=14052).
