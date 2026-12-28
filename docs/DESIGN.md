# TradeGuard AI: Design Document

AIconomy International AI Challenge 2026/27, Sri Lanka Edition.
Shared coding context (schema, rules, repo layout) lives in [`CLAUDE.md`](../CLAUDE.md); this document explains what we are building and why.

## 1. Summary

TradeGuard AI follows every import payment that leaves Sri Lanka and flags the ones whose goods never arrive, or arrive looking wrong. It matches bank payment reports to customs declarations, checks values against market prices, links related shell companies, ranks every case by fraud risk and explains each alert in plain language.

## 2. Problem

- Trade misinvoicing is estimated at **USD 4.1 billion a year** for Sri Lanka, average for 2009 to 2017 (Global Financial Integrity). This is the value misinvoiced, not the amount lost.
- About **USD 715 million** was sent abroad between 2023 and 2026 as advance payments for imports that never arrived (CID investigation).
- Investigators found **105 companies** that repeatedly changed names and dissolved within about six months.
- Parliament's Committee on Public Finance found failures by banks, Customs and the Import and Export Control Department in reconciling outward remittances with imports.
- Since **19 June 2026** (Gazette No. 2493/39), banks must report every import payment to Customs, with the importer's TIN, beneficiary details, amount, invoice number and goods description.

## 3. The gap

| | Existing Customs check | TradeGuard |
| --- | --- | --- |
| Triggered by | A customs declaration being filed | A payment being made |
| Question asked | Does the payment listed on this declaration exist? | Did the goods for this payment ever arrive, and do they match? |
| Phantom imports | Never checked: no declaration, no check | Flagged when no matching goods are found within the `no_arrival` cutoff (section 7) |
| Output | Pass or error | Ranked alerts with reasons |

Customs itself said the phantom imports fell outside its remit because it only acts once goods arrive. TradeGuard complements Customs and the Central Bank's Financial Intelligence Unit; it does not replace them.

## 4. Records compared

| | Record A: bank payment report | Record B: customs declaration |
| --- | --- | --- |
| Shows | Money that left Sri Lanka | Goods that arrived |
| Key fields | Importer TIN, supplier, account, amount, date, invoice, goods description | Importer TIN, supplier, HS code, goods, quantity, declared value, invoice, origin, arrival date |

Reference: CEPII BACI HS22 V202601, trade year 2024, supplies USD-per-kg reference ranges, origin countries and official product descriptions. Companies, payments and declarations remain synthetic. Prototype evaluation measures recovery of planted cases, not real-market accuracy. Explicit offline demo mode uses illustrative prices instead.

## 5. Features

| # | Feature | Why it needs AI rather than a lookup |
| --- | --- | --- |
| 1 | Payment tracking | Expected arrival time depends on product and route |
| 2 | Shipment matching | TIN finds the company, but invoices, supplier names and amounts rarely match exactly, and payments and shipments are often many-to-many |
| 3 | Mismatch flags | No arrival, value gap, wrong goods, abnormal price against market norms |
| 4 | Shell-company network | Hidden links through shared owners, addresses, accounts and renames |
| 5 | Risk ranking | Separates normal delays (legally up to 6 months to 2 years) from phantom-import patterns |
| 6 | Plain-language alerts | Turns scores into reasons an investigator can act on |
| 7 | Dashboard | Ranked alerts, detail view, network view |

Example alert: "USD 100,000 paid on 19 June to a supplier in Country X. No matching goods after 220 days. Importer registered 3 weeks before payment and shares an address with 4 other flagged companies."

## 6. Architecture

```
bank payment reports ─┐
                      ├─> 1 match ─> 2 flag ─> 3 link companies ─> 4 rank ─> 5 explain ─> 6 dashboard
customs declarations ─┘        ^
trade price data ──────────────┘ (used by flag)
```

Each step is a separate Python file with fixed CSV inputs and outputs (see `CLAUDE.md` sections 3 to 5), so all five team members build in parallel against sample data.

## 7. Methods

- **Matching:** filter by importer TIN; score candidate declarations on supplier-name similarity (rapidfuzz, optional embeddings), invoice similarity, HS code agreement, amount closeness and date order; keep matches above a threshold; then a second pass for missing or replaced invoice numbers, which needs a clearly similar supplier plus the same HS code or nearly the same amount; allow one payment to match several declarations.
- **Flags:** `no_arrival`: a payment with no row in `matches.csv` is flagged when its age on the snapshot date is more than 30 days (paid on arrival, all goods), 365 days (advance, machinery) or 90 days (advance, everything else). Machinery means HS chapter 84 except 8415 (air conditioners), 8418 (fridges), 8450 (washing machines) and 8471 (computers), which use 90 days. Payments within the cutoff get no row. The cutoffs are team choices, not legal limits, though the 365-day machinery cutoff was chosen to equal the usual legal limit; `undervalued` when declared value is far below the amount paid; `wrong_goods` when the first 4 digits of the declared and paid HS codes differ, or the first 4 match, the last 2 differ and description similarity is below 80 out of 100 (not checked if a description is blank), on declarations holding at least half of the declared value; `overpriced` when paid USD per kg is above the reference high.
  - `wrong_goods`: Why: HS codes decide the duty, while descriptions are free text and vary for the same product.
  - `wrong_goods`: Known limit: goods misdescribed under the correct HS code are not flagged.
  - `wrong_goods`, optional LLM note (`--llm`, off by default): an LLM (`openai/gpt-oss-120b` on Groq) compares the paid and declared descriptions of payments already flagged, and writes an AI note: "possible typo or misclassification", "descriptions differ" or "unclear", with a short reason. It never adds or removes a flag. Without a key, internet, quota or a valid answer, the rapidfuzz note is used.
    - Hidden instructions in a description are handled in three ways: the prompt says to ignore them, descriptions that look like instructions are not sent, and a reply that gets either of two check pairs wrong is thrown away.
    - Why: rapidfuzz compares spelling, so it misses the same goods in other words, such as an official HS description against a trade name.
    - Test results: on two generated sets of 5,000 payments with trade-style wording and one-digit HS typos added, using only payments flagged `wrong_goods`, it labelled 170 of 193 typos (88%) and 286 of 291 planted wrong goods (98%) correctly. The rapidfuzz note labelled 0 and 291. On 113 separate description pairs the LLM got 112 right, rapidfuzz 63. These figures are for the current prompt (version 2), with all defences against hidden instructions on; they threw away none of the 47 replies in the payment test. The first, less strict prompt got 175 typos, 285 wrong goods and 111 pairs right; repeating its 113 pairs changed 1 answer. We wrote the pairs, the trade wording and the typos ourselves, so these results are likely optimistic and say nothing about real records.
    - Known limits: about 12% of typos were missed, and about 2% of the planted wrong goods were called a typo, all closely related goods, so the note is a hint and never a reason to drop a flag; answers can change slightly between runs, so they are saved; no defence against hidden instructions is complete, so a cleverly written description could still influence a note, but not a flag.
- **Network:** a graph of companies, built with NetworkX.
  - Links: two companies are linked if they share a bank account or a previous name, or if one's previous name is the other's current name. An address and a director link them only when both are shared; one of these alone is not enough, because unrelated firms share buildings and unrelated people share names.
  - Clusters: connected groups of linked companies. Address-and-director links are dropped from a cluster where they would join two groups that each have at least 3 companies linked by accounts or names. Every company gets a row; an unlinked one has a blank `cluster_id` and `link_reasons`, size 1 and count 0. Several `link_reasons`, directors or previous names in one field are separated by `;`.
  - `linked_flagged_count`: other companies in the cluster with at least one `no_arrival` flag, not counting the company itself. Other flag types are not counted, because they say little about risk: in two generated sets of 5,000 payments, about 70% of honest companies had a flag of any type, but only about 19% had a `no_arrival` flag.
  - Known limits: shell companies sharing only an address or only a director are missed, and family firms sharing both are grouped.
- **Risk ranking:** a scikit-learn model (gradient boosting, or Isolation Forest if labels are too few) on features such as days since payment versus expected transit, value ratio, price ratio, company age at payment, cluster size and flagged neighbours.
- **Explanations:** templates filled with the numbers behind each flag; optional LLM rewording without new facts.

## 8. Data

Synthetic, because real records are confidential. Sizes, planted cases, snapshot date and split rules are fixed in `CLAUDE.md` section 2. Key points:

- About 5,000 payments over 2024 to 2026, about 15% fraud across four types, about 6% legitimate delays.
- About 20% of genuine matches are deliberately messy.
- Train/test split by company, so the model cannot memorise a shell company.

## 9. Evaluation

- **Metrics:** recall on fraud cases at a fixed false-positive rate; precision; results per fraud type.
- **Baselines:** (a) flag any payment unmatched after 180 days; (b) flag any unmatched payment.
- **Success:** catches most planted fraud with few false alarms on legitimate delays, and clearly beats both baselines.
- **Honesty:** results are on synthetic data; real-world accuracy needs a pilot with real records.

## 10. Responsible AI and limitations

- Decision support for investigators, never an automatic accusation; every alert shows its reasons.
- Synthetic data cannot capture every real fraud pattern; fraudsters adapt.
- Deployment needs Customs or the Central Bank, who hold the real data.
- The optional LLM note sends goods descriptions and HS codes to an outside company (Groq); names, TINs and amounts are never sent. With real records this needs permission from the data owner first, or a model run on their own computers. Every AI note is marked as one, and it never decides a flag.
- Based on publicly available information; government agencies may have internal tools we cannot see.

## 11. Deliverables

| Deliverable | Content |
| --- | --- |
| Prototype | Pipeline plus Streamlit dashboard, runnable from `run_pipeline.py` |
| Concept paper (3 to 5 pages) | 1 Problem; 2 Existing systems and gap; 3 Solution and architecture; 4 Dataset; 5a Flags and network method; 5b Risk-ranking method; 6 Results; 7 Impact; 8 Responsible AI and generative AI disclosure; 9 Next steps |
| Video (max 10 min) | Problem, solution, data, demo, results, impact, team; each person edits their own clip, Role 3 stitches |

## 12. Roles

| Role | Code | Paper | Video |
| --- | --- | --- | --- |
| 1. Matching | match.py, repo, submission | 3, 9 | 1:30 to 3:30 |
| 2. Data | generate_data.py | 2, 4 | 3:30 to 5:15 |
| 3. Ranking and evaluation | rank.py, evaluate.py | 5b, 6 | 7:15 to 9:00, stitching |
| 4. Flags, network, integration | flags.py, network.py, run_pipeline.py | 5a, 8 | 5:15 to 7:15 |
| 5. Dashboard and explanations | app.py, explain.py | 1, 7, formatting | 0:00 to 1:30, 9:00 to 9:30 |

## 13. Schedule

- **Tonight:** pick roles; freeze schema and intermediate files; commit the walking skeleton (all nine stubs run end to end); share samples.
- **Day 1:** build modules on samples; full dataset at 2 pm; feature freeze and evaluation results at 8 pm; draft paper sections at night.
- **Day 2:** bug fixes only; paper draft at 12 pm; clips due at 3 pm; final video and paper at 6 pm; submit in the evening.

## 14. Risks

| Risk | Fallback |
| --- | --- |
| Schema not agreed tonight | Role 1 decides at 11 pm; `CLAUDE.md` schema is the default |
| Full dataset late | Continue on samples; evaluate on whatever exists at 6 pm |
| Embedding matching slow or weak | Fuzzy matching only |
| LLM note unavailable (no key, internet or quota) | The rapidfuzz note is used automatically |
| Dashboard not connected by 8 pm | Notebook output plus static screenshots |
| Paper over 5 pages | Cut sections 2 and 7 first |

## 15. Maintaining CLAUDE.md

`CLAUDE.md` is the single source of shared context for the team and for Claude Code.

- It holds: project summary, data rules, frozen schema, repo layout, module contracts, team rules, stack, scope and a change log.
- Whoever changes a shared decision (schema, file names, run commands, thresholds others rely on) updates `CLAUDE.md` in the **same commit** and adds a change-log line.
- Everyone reads the change log after each `git pull`.
- This design document explains the why; `CLAUDE.md` is the rulebook for code. If they disagree, fix both and tell the group.
