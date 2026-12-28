# TradeGuard AI

Follows every import payment leaving Sri Lanka and flags the ones whose goods never arrive, or arrive looking wrong. AIconomy International AI Challenge 2026/27.

- Team rules, schema and module contracts: [`CLAUDE.md`](CLAUDE.md)
- Full design: [`docs/DESIGN.md`](docs/DESIGN.md)
- Concept paper: [`docs/CONCEPT_PAPER.md`](docs/CONCEPT_PAPER.md)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```bash
python src/run_pipeline.py --input samples       # quick check on sample data (run before every push)
python src/run_pipeline.py --generate 5000       # generate full data (demo prices) into data/ and run
streamlit run src/app.py -- --input samples       # dashboard after the sample run
streamlit run src/app.py                          # dashboard after the full run
```

For real BACI reference prices, see [`docs/DATA.md`](docs/DATA.md).

Run each module on its own the same way, for example `python src/match.py --input samples`.

## Status

All modules are built, and the full pipeline runs. Issues between modules, and how they were settled, are in [`docs/OPEN_ISSUES.md`](docs/OPEN_ISSUES.md).

| File | Owner |
| --- | --- |
| `src/generate_data.py` | Role 2 |
| `src/match.py` | Role 1 |
| `src/flags.py`, `src/llm_check.py`, `src/network.py`, `src/run_pipeline.py` | Role 4 |
| `src/rank.py`, `src/evaluate.py` | Role 3 |
| `src/explain.py`, `src/app.py` | Role 5 |
