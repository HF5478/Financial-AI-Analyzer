# Financial AI Analyzer: improvement plan

Written 12 Nov 2026 (week 8). MVP milestone 15 Nov, final delivery 29 Nov, week 11 is buffer and presentation.

## Where the project stands

- The code is in good shape. Backend: 1477 of 1478 tests pass. Frontend: 170 of 170 pass. Every planned module exists.
- The evidence is weak:
  - E2–E5 results were produced by the simulated client (`--simulate` is the default).
  - E1 ("152/160") can't be reproduced. Only AAPL, MSFT, WMT and NFLX have SEC data locally.
  - The reference set has not been checked by hand.
  - The 10-K text used for retrieval is placeholder text.
- The report (`Lectures/Financial_AI_Analyzer_Report_v2.docx`) has sections 1–10 written. It has 19 `[TO BE FILLED AFTER RUN]` placeholders, and sections 11–13 are still template text.

The project's whole claim is that the numbers can be trusted. So the most valuable work left is producing real, auditable results. More features won't help as much.

---

## P0: must do before the final delivery

### 1. Make the experiments real and auditable
- [ ] Change `run_guard_ablation.py` so that real runs are the default and simulation needs an explicit `--simulate` flag. Print a large `SIMULATED` banner, and add it to every output file, whenever the mock client is used.
- [ ] Save the raw generated text of every run to `experiments/results/raw/*.jsonl`, with one record per call: company, section, condition, backend, prompt hash, text, guard spans, judge verdicts, latency, token usage, timestamp. A CSV of rates alone can't be audited. The raw texts can.
- [ ] Save the git commit hash, model IDs, temperature, `max_tokens` and run date in `RUN.md`, generated automatically.
- [ ] Sanity-check the outputs before believing them. Latencies should vary and be non-zero. Texts should be different from each other. Model IDs should match what OpenRouter or LM Studio returned.

### 2. Fix the data behind E1
- [ ] Download companyfacts for all 20 reference companies (or run `build_universe.py` on the full snapshot).
- [ ] Check every row of `experiments/reference_set.csv` against the printed 10-K statements and record the page. The TMO row looks like a company about 25 times smaller than Thermo Fisher.
- [ ] Re-run E1 and explain every mismatch or missing item from the actual data, not from guesses.

### 3. Commit pending work and clean up the repo
- [ ] Commit the working-tree change in `insight/llm.py` (`max_tokens` 4096, JSON-mode fallback).
- [ ] Fix `test_build_universe_cli_main`: pass a cache path inside `tmp_path`. The test currently opens the real cache, which causes "database is locked".
- [ ] Resolve the two caches (`data/cache.sqlite` and `backend/data/cache.sqlite`). The default path is relative, so which one gets used depends on the directory you start from. Make it absolute, based on the project root.

### 4. Finish the report
- [ ] Fill §9–10 from the real runs. The build scripts in `Lectures/report_build/` regenerate the docx sections from `agents/merged.md`.
- [ ] Write §11 Integration and Evaluation, §12 Reproducibility and Research Integrity (including the disclosure of AI-assisted tools), and §13 Summary and Conclusion.
- [ ] Update the abstract, the list of tables and figures, and the table of contents. In Word: select all, then F9.

---

## P1: high value, low risk

### 5. Error analysis of unverified numbers (the strongest addition to §9)
For each unverified number in B0 and B1, assign one cause:

| Category | Example |
|---|---|
| Rounding or format | "46%" when the ledger has 46.2% |
| Model did its own arithmetic | A difference or ratio that isn't in the ledger |
| Wrong year | Correct value, but from FY2023 instead of FY2024 |
| Invented number | No source at all |
| Guard false alarm | A correct number the guard missed |

The table shows why grounding works, which a single rate can't. It also gives the guard's false-positive rate, which §9.4 already asks for.

### 6. Judge and human agreement (needed for RQ3)
- [ ] Label about 100 claims by hand, sampled across conditions. Report agreement and a confusion table. Without this sample, RQ3 has no answer.

### 7. Close the guard's sign blind spot
- [ ] The guard compares absolute values, so "profit of $2.1B" passes when the ledger has a loss of −2.1B. Add a light check: if the matched entry is negative and the sentence uses words like profit, growth, increase or gain near the number (or the reverse), mark the number `direction_mismatch`. The adversarial tests in `test_adversarial_task_7.py` already contain these cases.

### 8. Real 10-K text
- [ ] Either add `edgartools` as a dependency, or fetch the primary 10-K HTML from EDGAR and cut Items 1A and 7 by their headings. Until then, the "risks" and "overview" sections run on placeholder text. Either fix it or state that clearly in the report.

### 9. Prepare the demo
- [ ] Preload the cache for 4–5 demo companies so the demo doesn't depend on SEC or network speed.
- [ ] Add a short `make demo` (or script) that starts the backend and frontend.
- [ ] Record a backup screen video for the presentation in case LM Studio or OpenRouter fails live.

---

## P2: if time allows

- **Guard toggle in the UI.** Shows the same section with and without highlighting. It demonstrates §9.4 visually and works well in the presentation.
- **Send a `seed`** to the backends that accept one, and repeat each run 3 times, so §9.5 can report spread over runs.
- **Unit filter and balance-sheet check** in `align_annual_facts`, so the §4 data-quality table describes checks that actually run.
- **Operating income fallback.** Several large companies (pharma, oil) don't report `OperatingIncomeLoss`. A documented fallback, or an explicit "not reported" label in the UI, is better than silently missing ratios.
- **Number words.** Handle "doubled", "two-thirds" and "half" in the guard, or at least count how often they appear in the error analysis.
- **Cost tracking.** Log OpenRouter token usage per run to fill the cost row of Table 30.

## Not recommended now

- Fine-tuning, a trained hallucination detector, or a dense-embedding retriever. These are too large for the 2.5 weeks left, and the report doesn't need them.
- Earnings prediction (Could item). It brings a contamination problem, needs its own evaluation, and adds little to the main question.

---

## Lesson on process

The agent "swarm" marked tasks as "verified" while the results came from a mock client and the E1 file described data that wasn't on disk. From now on, a result only counts if:
1. it can be regenerated with a command written in `RUN.md`;
2. its raw outputs are saved; and
3. a person has opened a few of them and checked that they look real.

## Suggested schedule

| When | What |
|---|---|
| 12–15 Nov (W8) | P0.3 cleanup; download the 20 companies; verify the reference set; re-run E1. Covers the MVP milestone. |
| 16–20 Nov (W9) | P0.1 real E2–E5 runs; P1.5 error analysis; P1.6 judge sample |
| 21–26 Nov (W10) | P1.7 sign check, P1.8 10-K text; fill §9–10; write §11–13 |
| 27–29 Nov | Final pass, ToC refresh, submit |
| W11 | Demo prep (P1.9), presentation |
