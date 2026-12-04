# AI-agent summary benchmark

## What it evaluates

This is the project's one official benchmark. It evaluates whether the existing smolagents agent's generated explanation communicates evidence from its CDC analysis. The same 20-question deterministic checker is applied to 20 distinct filter scenarios. The cases cover all five mental-health questions, locations, demographic groups, year ranges, sparse coverage, and a valid scenario with no numeric estimates. The fixed inputs are in [`benchmark/cases.json`](benchmark/cases.json).

Each question receives pass/fail credit. The questions check the selected question, unit, estimate, filters, years, counts, missingness, annual values, and trend language. The exact criteria and per-question results are in [`evaluation.py`](evaluation.py) and [`benchmark/results.json`](benchmark/results.json). The agent instructions and API source are in [the existing backend repository](https://github.com/Faleeqwesa/530_Midtermproject_FatimaAleem/blob/main/backend/main.py). There is no LLM judge.

The filters-only baseline receives 9/20 for each scenario: it is credited only for information available from the filters and receives no credit for evidence-dependent summary checks. This is the same baseline used by the checker in Streamlit.

## Actual results

The latest run evaluated 20 scenarios with 20 checks per scenario (400 checks total).

| Measure | AI-agent summaries | Filters-only baseline |
|---|---:|---:|
| Checks passed | 265/400 (66.25%) | 180/400 (45%) |
| Mean per scenario | 13.25/20 | 9/20 |
| Response time | Median 1.211s; p95 9.365s; maximum 23.066s | — |

The lowest-scoring case was A05, with 1/20 checks passed. These results show that the agent summary provides more information than the filters-only baseline, but still misses information that the checker expects.

The committed `benchmark/results.json` and `benchmark/summary.svg` are from the earlier November 22 run (319/400), not this latest run. They should not be used as the raw results or chart for the 265/400 run. The latest run's per-scenario results still need to be added to the repository to make this exact run fully reproducible.

## What I learned

The benchmark showed that a summary can look correct but still miss details checked by the evaluation questions. A05 was the lowest-scoring case, so it needs to be reviewed before making claims about summary accuracy. The next step is to review the failed checks, improve the summary where needed, and rerun the same 20 scenarios.
 
## Limits and reproduction

The deterministic checker looks for evidence in the explanation; it can miss a correct paraphrase or fail to identify a contradiction. Expected facts come from the agent's structured response, so this benchmark evaluates explanation quality, not independent CDC source accuracy. Results measure these 20 cases and do not establish clinical accuracy, safety, or health outcomes.

Install the dependencies and run the non-network preflight:

```bash
python -m pip install -r requirements.txt
python benchmark/run.py --dry-run
```

Run the 20 scenarios against the existing Render API to generate a fresh result file and chart:

```bash
python benchmark/run.py
```

Each completed response is saved as the run proceeds. The currently committed `benchmark/results.json` is the earlier November 22 run; replace it with the latest run output before treating it as the raw results for the 265/400 score. The Streamlit app also offers the same optional 20-question check for one generated summary; this portfolio presents only the 20-scenario evaluation above.
