# Open issues between modules

Things one module needs another role to know or decide. Add a row when you find one; change its status to Done when it is settled. If the answer changes a shared decision, update `CLAUDE.md` in the same commit.

| # | For | Issue | What is needed | Raised by | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Role 2 | `match.py` only matches goods that arrive on or after the payment date. An `on_arrival` payment dated after its goods arrive will never match, so it will look like a phantom import. | In `generate_data.py`, date `on_arrival` payments on or before the arrival date. If they should be later, tell Role 1 so the matching rule can change. | Role 1 | Open |
| 2 | Roles 2 and 4 | `match.py` ignores goods that arrive more than 365 days after payment, so those payments count as unmatched. `DESIGN.md` section 5 says normal delays can legally reach 2 years. | Agree the longest `legitimate_delay` in the data. If it is over 365 days, tell Role 1 to raise `MAX_DAYS_TO_ARRIVE`. | Role 1 | Open |
| 3 | Roles 1, 2 and 4 | `match.py` passes its own tests but has not been run in the full pipeline, because `run_pipeline.py` and the sample data do not exist yet. | Once both exist, run `python src/run_pipeline.py --input samples` and check the matches. | Role 1 | Open |

## Dependencies added

- `pytest` (Role 1), for running the tests: `python -m pytest`. Run `pip install -r requirements.txt` again to get it.
