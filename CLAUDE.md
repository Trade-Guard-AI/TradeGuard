# CLAUDE.md: TradeGuard AI

Shared context for every team member and for Claude Code. Read this before writing code or text.
The full design is in `docs/DESIGN.md`. If this file and the design disagree, this file wins for code; tell the team so both get fixed.

## 1. What we are building

TradeGuard AI follows every import payment that leaves Sri Lanka and flags the ones whose goods never arrive, or arrive looking wrong.

- **Problem:** Trade misinvoicing is estimated at USD 4.1 billion a year for Sri Lanka, average for 2009 to 2017 (Global Financial Integrity). This is the value misinvoiced, so do not write "lost". About USD 715 million was sent abroad between 2023 and 2026 as advance payments for imports that never arrived, often through 105 short-lived companies that kept changing names.
- **Blind spot:** Customs checks a payment only when a customs declaration is filed for a shipment. If goods never arrive, no declaration exists, so nothing is checked.
- **Our approach:** start from the payment and ask: did the goods arrive, and do they match what was paid for?
- **Competition:** AIconomy International AI Challenge 2026/27 (Sri Lanka Edition). Deliverables: working prototype, 3 to 5 page concept paper, video of at most 10 minutes.

## 2. Data

Real bank and customs records are confidential. We use **synthetic companies, payments and declarations**, with fraud cases planted so we can measure accuracy on the simulation. Current samples and full data use reference unit values, origin countries and product descriptions from CEPII BACI HS22, release V202601, trade year 2024. Always disclose this distinction in the paper and video: real trade references do not make the generated transactions real or establish real-world detection accuracy.

- **Snapshot date:** `2026-12-01`. All "days since payment" are counted to this date.
- **Payment window:** `2024-01-01` to `2026-12-01`.
- **Split:** by company (each importer TIN is entirely in one group), 70% training, 15% validation, 15% test. The model learns from training, the alert cutoff is chosen on validation, and results are reported on test. Never split payments randomly. `split_by_company` in `rank.py` makes the split.
- **Size parameter:** `generate_data.py --payments N` (default 5000; sample run uses 50).
- **Reference source:** use `--baci PATH --countries PATH --products PATH` with matching annual trade, country-code and product-code files. The current source is BACI HS22 V202601, trade year 2024. `--demo-prices` remains an explicit offline alternative with illustrative prices. See `docs/DATA.md` for commands and limitations. Keep synthetic-data disclosure in documentation; generated CSV values use neutral names and IDs. Evaluation measures performance on planted cases, not real-market accuracy.
- **Current simulation timing:** `on_arrival` payments are dated 0–60 days after arrival, bounded by the snapshot date. Most completed delays are 120–338 days. A smaller group arrives after 366–730 days, within the matcher's 730-day limit. These are simulation assumptions, not legal deadlines or verified route times.

### Target sizes (full run)

| Table | Rows |
| --- | --- |
| companies | ~500 (about 40 shell companies in about 8 linked groups, each connected differently; some honest companies share a building or a director's name; see `docs/DATA.md`) |
| payments | ~5,000 |
| declarations | ~6,000 |
| reference_prices | 30 to 50 HS codes |

### Planted cases (share of payments)

| Case | Share | Rule |
| --- | --- | --- |
| normal | ~76% | Goods arrive within expected transit time; value and goods match |
| legitimate_delay | ~6% | Goods arrive late but genuinely (long route, partial shipments) |
| waiting | ~2% | Honest outstanding advances aged 60–180 or 181–364 days. Most in the older group are machinery. Evaluation labels, confirmed by Role 3: fraud_type=none, is_legitimate_delay=True, is_open=False. |
| phantom | ~5% | Payment made, no declaration ever; often a new company linked to others |
| undervalued | ~4% | Declared value far below amount paid |
| wrong_goods | ~3% | Declared HS code differs from what was paid for |
| overpriced | ~3% | Paid USD per kg far above the reference range |
| open | small | Paid shortly before the snapshot; still legitimately in transit; NOT fraud |

About 20% of payments with arriving goods are **messy**: varied supplier-name edits, OCR errors, missing or replacement invoices, and unequal split consignments with delivery-note references. Invoices use short business-style formats, not long random unique codes. This is a simulation challenge, not a validated description of real data quality. Current matching limits and an exact-invoice baseline are recorded in `docs/data_sources/matching_check.txt`.

Shipment simulation bounds: draw a USD 5,000-500,000 target budget, then derive quantity from the paid unit price, capped at 50,000 kg. A weight cap can make the final value smaller than the target budget. Preserve six decimal places in weights for high-value products such as diamonds. These are demo assumptions, not observed shipment distributions; planted overpriced cases remain above their reference range while staying inside the payment cap.

## 3. Schema (frozen; change only through the Data role)

### Input tables (`data/`)

| File | Columns |
| --- | --- |
| `payments.csv` | payment_id, importer_tin, supplier_name, supplier_country, supplier_account, amount_usd, payment_date, payment_terms (advance / on_arrival), invoice_no, goods_description, hs_code |
| `declarations.csv` | cusdec_id, importer_tin, supplier_name, origin_country, hs_code, goods_description, quantity_kg, declared_value_usd, invoice_no, arrival_date, payment_ref (may be empty or messy) |
| `companies.csv` | tin, company_name, registration_date, address, directors, bank_account, previous_names |
| `reference_prices.csv` | hs_code, median_usd_per_kg, low_usd_per_kg, high_usd_per_kg, usual_origin_countries |
| `labels.csv` | payment_id, fraud_type (none / phantom / undervalued / wrong_goods / overpriced), is_legitimate_delay, is_open |

In `companies.csv`, several names in `directors` or `previous_names` are separated by `;`.

`labels.csv` is for training and evaluation only. **Only `evaluate.py` and `rank.py` may read it, and `rank.py` may use the labels of training companies only.**

### Intermediate files (`outputs/`)

| File | Written by | Columns |
| --- | --- | --- |
| `matches.csv` | match.py | payment_id, cusdec_id, match_score (0 to 1), match_method (tin_exact / fuzzy / embedding). Several rows per payment allowed; unmatched payments have none. Every row is an accepted match: do not filter by match_score |
| `flags.csv` | flags.py | payment_id, flag_type (no_arrival / undervalued / wrong_goods / overpriced), days_since_payment, detail |
| `company_links.csv` | network.py | tin, cluster_id, cluster_size, linked_flagged_count, link_reasons (shared_address / shared_director / shared_account / renamed) |
| `scores.csv` | rank.py | payment_id, risk_score (0 to 1), rank |
| `alerts.csv` | explain.py | payment_id, importer_tin, amount_usd, risk_score, rank, reason |
| `results.csv` | evaluate.py | method (ours / baseline_180_days / baseline_no_match), precision, recall, false_positive_rate |

Conventions: dates as `YYYY-MM-DD`; money in USD as floats; IDs as strings; CSV with a header row, UTF-8, comma separated.

## 4. Repo structure

The repo starts with this file, `README.md`, `requirements.txt`, `.gitignore`, `docs/DESIGN.md` and empty `src/`, `samples/`, `data/` and `outputs/` folders. Each owner creates their own files in `src/` from the TODO list in section 5.

```
tradeguard/
  CLAUDE.md              # this file
  docs/DESIGN.md         # full design
  docs/DATA.md           # how the data is made
  docs/DECISIONS.md      # problems found and how they were settled; legal time limits
  README.md              # public overview for judges: problem, method, results, setup, data and limits; pictures in docs/images/
  requirements.txt
  .env.example           # copy to .env and add a Groq key; only needed for --llm
  .gitignore             # ignores .env, data/*.csv, outputs/*.csv, outputs/llm_cache.json, __pycache__/, .venv/
  src/
    generate_data.py     # Role 2
    match.py             # Role 1
    flags.py             # Role 4
    llm_check.py         # Role 4; used by flags.py only with --llm
    network.py           # Role 4
    rank.py              # Role 3
    evaluate.py          # Role 3
    explain.py           # Role 5
    app.py               # Role 5 (Streamlit)
    run_pipeline.py      # Role 4
  samples/               # Role 2 commits: 50-row sample of every input table
  data/                  # created by generate_data.py (not committed)
  outputs/               # created by the pipeline (not committed)
```

## 5. File-by-file TODO

Shared rules for every script in `src/`:

- A `main()` that reads its input CSVs and writes its output CSV with exactly the columns in section 3, in that order.
- Two arguments: `--input` (default `data`) and `--outputs` (default `outputs`), so it also runs with `--input samples`.
- Runnable on its own from the repo root, for example `python src/match.py --input samples`.

Run order: generate_data, match, flags, network, rank, explain, evaluate, then `streamlit run src/app.py`.

### `src/generate_data.py` (Role 2)
Reads: annual BACI trade data and matching country/product dictionaries (or explicit offline demo prices). Writes: `data/` payments, declarations, companies, reference_prices, labels.
- [x] Arguments `--payments N` (default 5000), `--seed 42`, `--out data`; choose `--demo-prices` or `--baci PATH --countries PATH --products PATH`
- [x] Companies, including about 40 shell companies in about 8 linked groups (shared address, director, bank account or previous name)
- [x] BACI-derived reference prices for 30 to 50 HS codes, with official product descriptions
- [x] Payments 2024-01-01 to 2026-12-01 with realistic amounts, products and origins
- [x] Declarations with realistic transit times per origin
- [x] All planted cases in section 2, with labels
- [x] About 20% messy matches (supplier-name typos, changed invoice numbers, split shipments)
- [x] Commit the 50-payment sample and related input tables to `samples/` tonight (use the BACI command in `docs/DATA.md`)

Done when: a full run finishes in seconds and every case type appears in the sample.

### `src/match.py` (Role 1)
Reads: payments, declarations, companies. Writes: `outputs/matches.csv`.
- [x] Candidate declarations = same importer_tin
- [x] Score each candidate: supplier-name similarity (rapidfuzz), invoice similarity, HS code agreement, amount closeness, arrival after payment
- [x] Keep candidates above a threshold; allow several declarations per payment
- [ ] Optional: embedding similarity for goods descriptions
- [x] Report how many messy matches are recovered on the sample (all 56 declarations, clean and messy, are linked on the current sample; supplier names are also compared as written, so a misplaced space no longer breaks a match)

Done when: genuine messy matches are found and phantom payments get no match.

### `src/flags.py` (Role 4)
Reads: payments, declarations, matches, reference_prices. Writes: `outputs/flags.csv`.
- [x] `no_arrival`: a payment with no row in `matches.csv` is flagged when its age on the snapshot date is more than 30 days (paid on arrival, all goods), 365 days (advance, machinery) or 90 days (advance, everything else). Machinery means HS chapter 84 except 8415 (air conditioners), 8418 (fridges), 8450 (washing machines) and 8471 (computers), which use 90 days. Payments within the cutoff get no row. The cutoffs are team choices, not legal limits, though the 365-day machinery cutoff was chosen to equal the usual legal limit
- [x] `undervalued`: declared value far below amount paid
- [x] `wrong_goods`: the first 4 digits of the declared and paid HS codes differ, or the first 4 match, the last 2 differ and description similarity is below 80 out of 100 (not checked if a description is blank), on declarations holding at least half of the declared value
  - Why: HS codes decide the duty, while descriptions are free text and vary for the same product.
  - Known limit: goods misdescribed under the correct HS code are not flagged.
- [x] `overpriced`: paid USD per kg more than 1.5 times the reference high
- [x] `detail` text includes the numbers behind the flag

Done when: each flag type fires on its planted cases in the sample.

### `src/llm_check.py` (Role 4)
Optional and off by default. Used only by `flags.py --llm`, or `run_pipeline.py --llm`, which passes it on.
- [x] What it does: for payments already flagged `wrong_goods`, an LLM (`openai/gpt-oss-120b` on Groq) compares the paid and declared descriptions. Its answer replaces the rapidfuzz note in `detail`: `AI note: possible typo or misclassification`, `descriptions differ` or `unclear`, with a short reason in brackets. It never adds or removes a flag. Anyone showing `detail` must keep the words "AI note".
- [x] What it sends: only goods descriptions and HS codes. **Never use `--llm` on real bank or customs records without permission from the data owner, because the descriptions go to an outside company.**
- [x] Setup: copy `.env.example` to `.env` and add your own key. Never commit `.env`. Answers are saved in `outputs/llm_cache.json`, so nothing is sent twice. A set of 5,000 payments needs about 25 requests of the 100 allowed each day.
- [x] If the key, internet, daily limit or a valid answer is missing, the rapidfuzz note is used, one warning is printed and the pipeline carries on.
- [x] Hidden instructions: with the first prompt, a test description telling the LLM what to answer changed every answer in its request. Now the prompt says to ignore such text, descriptions that look like instructions are not sent, and each request has two check pairs with known answers; if either is wrong, the whole reply is thrown away. With the new prompt, five test attacks changed nothing. Change `PROMPT_VERSION` whenever the prompt changes.
- Test results: on two generated sets of 5,000 payments with trade-style wording and one-digit HS typos added, using only payments flagged `wrong_goods`, it labelled 170 of 193 typos (88%) and 286 of 291 planted wrong goods (98%) correctly. The rapidfuzz note labelled 0 and 291. On 113 separate description pairs the LLM got 112 right, rapidfuzz 63. These figures are for the current prompt (version 2), with all defences against hidden instructions on; they threw away none of the 47 replies in the payment test. The first, less strict prompt got 175 typos, 285 wrong goods and 111 pairs right; repeating its 113 pairs changed 1 answer. We wrote the pairs, the trade wording and the typos ourselves, so these results are likely optimistic and say nothing about real records.
- Known limits: about 12% of typos were missed, and about 2% of the planted wrong goods were called a typo, all closely related goods, so the note is a hint and never a reason to drop a flag; answers can change slightly between runs, so they are saved; no defence against hidden instructions is complete, so a cleverly written description could still influence a note, but not a flag. The generated data has no trade-style wording or HS typos yet, so there the note adds little.

### `src/network.py` (Role 4)
Reads: companies, payments, flags. Writes: `outputs/company_links.csv`.
- [x] Links: two companies are linked if they share a bank account or a previous name, or if one's previous name is the other's current name. An address and a director link them only when both are shared; one of these alone is not enough, because unrelated firms share buildings and unrelated people share names.
- [x] Clusters: connected groups of linked companies. Address-and-director links are dropped from a cluster where they would join two groups that each have at least 3 companies linked by accounts or names. Every company gets a row; an unlinked one has a blank `cluster_id` and `link_reasons`, size 1 and count 0. Several `link_reasons`, directors or previous names in one field are separated by `;`.
- [x] `linked_flagged_count`: other companies in the cluster with at least one `no_arrival` flag, not counting the company itself. Other flag types are not counted, because they say little about risk: in two generated sets of 5,000 payments, about 70% of honest companies had a flag of any type, but only about 19% had a `no_arrival` flag.
  - Known limits: shell companies sharing only an address or only a director are missed, and family firms sharing both are grouped.

Done when: the planted shell-company groups come out as clusters.

### `src/rank.py` (Role 3)
Reads: payments, declarations, companies, reference_prices, matches, flags, company_links, labels (training companies only). Writes: `outputs/scores.csv`.
- [x] Features: days since payment vs expected transit, value ratio, price ratio, company age at payment, cluster size, flagged neighbours
- [x] Train a scikit-learn model on training companies only (split by TIN, 70/15/15)
- [x] risk_score 0 to 1 and rank for every payment

Done when: legitimate delays score clearly lower than phantom imports.

### `src/evaluate.py` (Role 3)
Reads: payments, matches, flags, scores, labels (all companies). Writes: `outputs/results.csv` and `outputs/results_by_type.csv` (case, payments, then the share flagged by each method, including `flags_only`: alerting on every flag without the model).
With `--repeats 20` (full data only, for the paper) it also reads the other inputs of `rank.py`, retrains on 20 random splits and writes `outputs/results_repeated.csv`: mean, min and max of each measure, split by company and by company cluster. Its `delays_below_fraud` and `waiting_below_phantom` columns give the share of pairs in which the honest payment has the lower risk score.
- [x] Choose the cutoff on validation companies, flagging at most 1% of their honest payments (`MAX_FALSE_POSITIVE_RATE`, a team choice); report test companies only; exclude open-window payments
- [x] Our model vs baseline_180_days vs baseline_no_match
- [x] Precision, recall, false-positive rate; recall at a fixed false-positive rate; results per fraud type
- [x] Honest waiting payments reported apart from completed delays; `flags_only` shown to measure what the model adds
- [x] Repeated splits, also with linked shell companies kept together (companies with a blank `cluster_id` are split one by one)
- [x] How often honest delays rank below fraud, for paper sections 6 and 7
- [x] Results table ready for paper section 6

### `src/explain.py` (Role 5)
Reads: payments, companies (for company age), matches, scores, flags, company_links. Writes: `outputs/alerts.csv`.
- [x] One plain-language reason per flagged payment, built from templates per flag type
- [x] Use real numbers: amount, days, value gap, price ratio, company age, linked flagged companies
  - The value gap, goods and price ratio are read from the `detail` text in `flags.csv`. If that wording changes, `tests/test_explain.py` fails and the detail text is shown as it is.
- [x] Payments to watch, as agreed by the team: no flag, no matched goods and a `risk_score` of 0.4 or more. They are extra rows in `alerts.csv`; a row is a payment to watch when its payment_id is not in `flags.csv`
- [x] Risk levels for reading: High from 0.8, Medium from 0.4, Low below that. Team choices; `evaluate.py` does not use them. Check them again on the BACI price run
- [ ] Optional LLM rewording, never adding facts

### `src/app.py` (Role 5)
Reads: outputs (alerts, flags, matches, company_links) and inputs (payments, declarations, companies).
- [x] Ranked alert list with filters (flag type, amount)
- [x] Alert detail: payment next to its declaration(s), reason, risk score
- [x] Network view of the importer's cluster
- [x] Watch list tab, kept apart from the alerts and their totals
- [ ] Demo flow for the video
- Until every module exists, `python tests/preview_dashboard.py` opens it with stand-in data. Never quote those numbers.

### `src/run_pipeline.py` (Role 4)
- [x] Runs every step above in order with shared `--input` and `--outputs`
- [x] `--generate N` option to rebuild `data/` first (`generate_data.py` also writes `docs/data_sources/data.txt`)
- [x] Prints row counts per step and fails loudly on a missing column

Done when: `python src/run_pipeline.py --input samples` finishes without errors.

## 6. Rules for everyone (and for Claude Code)

1. **Edit only your own module** unless the owner agrees.
2. **Never change a column name or file name** without telling the Data role and every reader of that file; update section 3 in the same commit.
3. **Run `python src/run_pipeline.py --input samples/` before every push.** Never push code that breaks it.
4. **No data leakage:** only `evaluate.py` and `rank.py` read `labels.csv`, and `rank.py` uses training companies only.
5. **No new dependency** without adding it to `requirements.txt` and telling the group. Test-only tools (such as pytest) just need adding; no need to tell anyone.
6. Keep code simple and readable; every teammate must be able to explain any file to judges.
7. Use AI tools freely, but understand every line, and note the use for the generative AI disclosure in the paper.
8. Facts in the paper, video and alerts come only from verified sources (see the proposal doc's Additional notes). Do not invent figures.

## 7. Stack

Python 3.11, pandas, rapidfuzz, sentence-transformers (optional), scikit-learn, NetworkX, Streamlit. Optional: Groq API for `--llm` (no extra package).

## 8. Scope

- **Must have:** synthetic data, matching, flags, risk ranking, explanations, dashboard (alert list and detail), evaluation vs both baselines.
- **Nice to have:** network view in the dashboard, embedding matching, LLM-written explanations, LLM note on `wrong_goods` flags (built, off by default).
- **Out of scope:** real bank or customs data, ASYCUDA connection, user accounts, production deployment.

## 9. Keeping this file current

- Anyone who changes a shared decision (schema, file names, run commands, thresholds others depend on) updates this file **in the same commit**.
- Add a line to the change log below with the date and what changed.
- Read the change log after every `git pull`.

### Change log

| Date | Change | By |
| --- | --- | --- |
| 2026-12-25 | First version | Role 1 |
| 2026-12-25 | Repo starts empty; file structure and per-file TODOs added (sections 4 and 5) | Role 1 |
| 2026-12-25 | Rule 5: test-only tools go in `requirements.txt` without telling the group | Role 1 |
| 2026-12-26 | Added Role 2 generator, explicit demo/BACI source selection, sample provenance and simulation timing assumptions | Role 2 |
| 2026-12-26 | Removed synthetic-data markers from CSV values and moved run provenance into docs/data_sources | Role 2 |
| 2026-12-26 | User chose illustrative reference prices for the prototype; real BACI data is optional future work | Role 2 |
| 2026-12-26 | Following the BACI trial, adopted downloaded HS22 V202601 (trade year 2024) references and official product descriptions; offline demo mode retained | Role 2 |
| 2026-12-26 | Fixed unrealistic high-value shipment sizes; diversified messy cases; replaced invoice-derived test truth with in-memory links and reported actual matcher limits against an exact-invoice baseline | Role 2 |
| 2026-12-26 | `match.py` arrival limit raised from 365 to 730 days, the longest period allowed by Gazette 1739/3, regulation 8(3) | Role 1 |
| 2026-12-26 | Issue 8: added waiting advances, younger phantoms and long completed delays. Role 3 confirmation of waiting labels pending. | Role 2 |
| 2026-12-26 | `match.py` has a second pass for missing or replaced invoices. These rows have `match_method` fuzzy and `match_score` of at most 0.80, and can be below 0.60, so do not filter matches by score | Role 1 |
| 2026-12-26 | Split is now 70% training, 15% validation, 15% test; `rank.py` may read labels of training companies only; `rank.py` input list completed; `evaluate.py` also writes `results_by_type.csv` | Role 3 |
| 2026-12-26 | `evaluate.py` also reads `flags.csv`; `results_by_type.csv` has a new `waiting` row and `flags_only` column; new `--repeats N` option writes `results_repeated.csv`. `results.csv` is unchanged. The limit on honest payments flagged by mistake, used to choose the cutoff, is now 1% instead of 2%. Labels for waiting payments confirmed | Role 3 |
| 2026-12-26 | Concept paper is written in `docs/CONCEPT_PAPER.md`: each role fills in its own section; Role 1 checks duplicates and mismatches, then makes the PDF | Role 1 |
| 2026-12-26 | `wrong_goods` rule changed: a different HS family (first 4 digits) is always flagged; within a family, only when the descriptions also differ; the same HS code is never flagged. See section 5, `flags.py` | Role 4 |
| 2026-12-26 | `match.py` now also matches goods that arrived up to 60 days before an `on_arrival` payment, if the supplier, invoice or payment_ref agrees. Advance payments are unchanged. The 60 days is a team assumption | Role 1 |
| 2026-12-26 | `no_arrival` rule changed: fixed cutoffs of 30, 90 and 365 days replace expected transit time plus an allowance. They are team choices, not legal limits, though the 365 days for machinery was chosen to equal the usual legal limit. See section 5, `flags.py` | Role 4 |
| 2026-12-26 | Added `network.py`. An address or a director alone no longer links companies, and `linked_flagged_count` counts only companies with a `no_arrival` flag. See section 5, `network.py` | Role 4 |
| 2026-12-26 | Added `llm_check.py` and the `--llm` option of `flags.py` and `run_pipeline.py`, as agreed by the team. An LLM writes the note on `wrong_goods` flags. Off by default; flags, columns and scores do not change. Real records need permission first. See section 5, `llm_check.py` | Role 4 |
| 2026-12-26 | Added `explain.py` and `app.py`. `explain.py` also reads companies; `app.py` also reads flags and matches. No columns changed. `requirements.txt` now needs streamlit 1.65 or later | Role 5 |
| 2026-12-27 | `alerts.csv` also lists payments to watch: no flag, no matched goods, `risk_score` of 0.4 or more. Columns are unchanged; to count alerts only, keep payment_ids that are in `flags.csv`. `explain.py` also reads matches. The dashboard has a Watch list tab and shows risk as High, Medium or Low | Role 5 |
| 2026-12-27 | Fixed `evaluate.py --repeats`: companies with a blank `cluster_id` were kept together as one group, so the `by_cluster` figures measured before this were wrong. `scores.csv` and `results.csv` are not affected. `results_repeated.csv` also reports how often honest delays rank below fraud | Role 3 |
| 2026-12-28 | Issue 11: on-arrival payment dates now vary from 0 to 60 days after delivery and never exceed the snapshot. Sample/full BACI data and issue 8 matching report regenerated. | Role 2 |
| 2026-12-28 | `match.py` also compares supplier names as written, so a misplaced space ("Indi aSummit") no longer causes a missed match. Columns are unchanged. Paper figures and `docs/data_sources/matching_check.txt` measured again, also after issue 13 | Role 1 |
| 2026-12-28 | Issue 13: shell groups are connected in eight different ways, company details are typed differently, and some honest companies share a building or a director's name. Only `companies.csv` changes; regenerate `data/`. `network.py` no longer finds every group; see `docs/data_sources/links_check.txt` | Role 5, for Role 2 |
| 2026-12-28 | `app.py` compares company details with the cleaning rules of `network.py`, so details typed differently are still joined by a line | Role 5 |
| 2026-12-28 | Paper: section 6 now states that no simulated phantom payment is 181 to 399 days old, and what changes when that gap is filled (issue 15). No code, data or columns changed | Role 1 |
| 2026-12-28 | The concept paper is no longer in the repo. The team edits one shared Word file, which Role 1 shares. `docs/CONCEPT_PAPER.md` and `docs/VIDEO_ROLE1.md` were removed; the last versions are in the Git history | Role 1 |
| 2026-12-28 | `README.md`, `docs/DESIGN.md`, `docs/DATA.md` and `docs/OPEN_ISSUES.md` (now `docs/DECISIONS.md`) rewritten for judges, with pictures in `docs/images/`. Roles, schedule and other teamwork notes were taken out of `docs/`; the old versions are in the Git history. If a result, rule or run command changes, update these files too. "Issue N" in this log means number N in `docs/DECISIONS.md`; report new problems in GitHub Issues. No code, data or columns changed | Role 1 |
