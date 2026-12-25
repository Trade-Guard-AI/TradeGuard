# TradeGuard AI

Follows every import payment leaving Sri Lanka and flags the ones whose goods never arrive, or arrive looking wrong. AIconomy International AI Challenge 2026/27.

- Team rules, schema and module contracts: [`CLAUDE.md`](CLAUDE.md)
- Full design: [`docs/DESIGN.md`](docs/DESIGN.md)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```bash
python src/run_pipeline.py --input samples       # quick check on sample data (run before every push)
python src/run_pipeline.py --generate 5000       # generate full data into data/ and run
streamlit run src/app.py                          # dashboard (reads outputs/)
```

Run each module on its own the same way, for example `python src/match.py --input samples`.

## Status

`src/` starts empty. Each owner creates their own files from the TODO list in [`CLAUDE.md`](CLAUDE.md) section 5. Role 2 commits the 50-row sample to `samples/`.

| File | Owner |
| --- | --- |
| `src/generate_data.py` | Role 2 |
| `src/match.py` | Role 1 |
| `src/flags.py`, `src/network.py`, `src/run_pipeline.py` | Role 4 |
| `src/rank.py`, `src/evaluate.py` | Role 3 |
| `src/explain.py`, `src/app.py` | Role 5 |
