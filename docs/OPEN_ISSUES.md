# Open issues between modules

Things one module needs another role to know or decide. Add a row when you find one; change its status to Done when it is settled. If the answer changes a shared decision, update `CLAUDE.md` in the same commit.

| # | For | Issue | What is needed | Raised by | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Role 2 | `match.py` only matches goods that arrive on or after the payment date. An `on_arrival` payment dated after its goods arrive will never match, so it will look like a phantom import. | Implemented: generator dates `on_arrival` payments on arrival; covered by data integrity tests. | Role 1 | Done |
| 2 | Roles 2 and 4 | `match.py` ignores goods that arrive more than 365 days after payment, so those payments count as unmatched. `DESIGN.md` section 5 says normal delays can legally reach 2 years. | Agree the longest `legitimate_delay` in the data. If it is over 365 days, tell Role 1 to raise `MAX_DAYS_TO_ARRIVE`. | Role 1 | Open |
| 3 | Roles 1, 2 and 4 | Full pipeline verification is pending because `run_pipeline.py` does not exist yet. BACI-based sample and full data are available. | Standalone matching verified against every generated shipment: 58/58 sample declarations and 5,952/5,952 full declarations assigned correctly, with no extra matches. Run `python src/run_pipeline.py --input samples` once Role 4 supplies it. | Role 1 | Open |
| 4 | Role 2 | Reference-price source for the prototype. | BACI HS22 V202601, year 2024, successfully loaded; current datasets use its unit values and matching official product descriptions. Offline illustrative mode remains available. Evaluation is still on generated transactions. See `docs/DATA.md`. | Role 2 | Done |
| 5 | Roles 1 and 4 | Generator currently uses simulation delays of at most 338 days, within the matcher limit; transit-day assumptions are in `generate_data.py`. | Confirm shared transit and allowance choices before flags integration. This does not establish legal deadlines or resolve issue 2's wider delay coverage. | Role 2 | Open |
