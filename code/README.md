# Campaign recommendation agent

This is a deterministic Python baseline for the December 2026 Orchestrate dataset. It reads the scored request CSV and the supplied SQLite reports, creates budget recommendations, and writes `output.csv` at the repository root.

## Run

From the repository root:

```bash
python3 code/main.py
python3 code/evaluation/main.py
```

Python 3.10+ is recommended. The implementation uses only the standard library.

## Implementation notes

The generator filters deliveries by campaign, scope, delivery date, and reporting cutoff. It joins qualifying outcome and secondary-metric reports, ranks placements using the requested objective, honors case scope eligibility and current ad spend caps, and leaves budget unallocated when results are pending, limits fail, or spend capacity is insufficient. It also reports completed comparisons when their delivery arms are in the request's eligible scopes and proposes a one-element test when no completed comparison is available.

The evaluator performs deterministic checks for row coverage, JSON validity, budget reconciliation, case-scope eligibility, and scope/ad spend caps. A PASS means those checks found no issue; it does not establish that every recommendation is optimal or that all creative, forecasting, and measurement nuances have been independently reviewed.

The generator makes no model/API calls. Its report therefore records zero model calls and zero run-time model tokens/cost. Coding-session token usage and an Antigravity session trace must be exported by the participant's coding tool if required by the challenge.

## Sample allocation regression checks

Run python3 code/evaluation/samples.py to compare allocations and unallocated budgets against all 37 worked examples. The corrected allocator matches 37/37. This does not test creative content, statistical inference, or test feasibility. The scored generator also writes deterministic decision records to evaluation/scored_traces.jsonl. These are execution records, not coding-session exports.
