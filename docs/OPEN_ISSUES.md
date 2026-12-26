# Open issues between modules

Things one module needs another role to know or decide. Add new issues to **Open** with the next free number. When one is settled, move its row to **Done** and say how it was settled; keep its number. If the answer changes a shared decision, update `CLAUDE.md` in the same commit.

## Open

| # | For | Issue | What is needed | Raised by |
| --- | --- | --- | --- | --- |
| 2 | Roles 2 and 4 | `match.py` ignores goods that arrive more than 365 days after payment, so those payments count as unmatched. `DESIGN.md` section 5 says normal delays can legally reach 2 years. | Agree the longest `legitimate_delay` in the data. If it is over 365 days, tell Role 1 to raise `MAX_DAYS_TO_ARRIVE`. | Role 1 |
| 3 | Roles 1, 2 and 4 | Full pipeline verification is pending because `run_pipeline.py` does not exist yet. BACI-based sample and full data are available. | Standalone matching verified against every generated shipment: 58/58 sample declarations and 5,952/5,952 full declarations assigned correctly, with no extra matches. Run `python src/run_pipeline.py --input samples` once Role 4 supplies it. | Role 1 |
| 5 | Roles 1 and 4 | Generator currently uses simulation delays of at most 338 days, within the matcher limit; transit-day assumptions are in `generate_data.py`. | Confirm shared transit and allowance choices before flags integration. This does not establish legal deadlines or resolve issue 2's wider delay coverage. | Role 2 |
| 6 | Role 2 | Some payment amounts are impossible. In the sample, `PAY0000025` is USD 48,997,052,065.82 for diamonds (HS 710239). The generator picks 1,000 to 20,000 kg for every product, and the diamond reference price is about USD 3.4 million per kg. | In `generate_data.py`, drop HS 710239 or choose smaller quantities for expensive products, then regenerate the sample and full data and check the largest amounts. | Role 1 |
| 7 | Role 2 | The messy cases are too easy, so matching results look better than they should. Every supplier typo is "Suplier", every changed invoice only adds "-R", and every invoice is a long random code. Comparing just TIN and invoice already finds 55 of the 58 sample declarations. | Vary the typos (swapped, missing or doubled letters), change digits inside some invoice numbers, use shorter realistic invoice formats, and let some payments have more than one problem. Role 1 will then recheck the matching threshold. | Role 1 |

## Done

| # | For | Issue | How it was settled | Raised by |
| --- | --- | --- | --- | --- |
| 1 | Role 2 | `match.py` only matches goods that arrive on or after the payment date. An `on_arrival` payment dated after its goods arrive will never match, so it will look like a phantom import. | Implemented: generator dates `on_arrival` payments on arrival; covered by data integrity tests. | Role 1 |
| 4 | Role 2 | Reference-price source for the prototype. | BACI HS22 V202601, year 2024, successfully loaded; current datasets use its unit values and matching official product descriptions. Offline illustrative mode remains available. Evaluation is still on generated transactions. See `docs/DATA.md`. | Role 2 |
