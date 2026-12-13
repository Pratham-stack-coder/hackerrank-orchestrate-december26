# Campaign decision agent

Python 3.10+; standard library only. From the challenge repository root with the supplied dataset directory:

```bash
python3 code/build_submission.py
```

This generates output.csv through the agent API, runs the scored evaluator and sample allocation regression, builds code.zip and chat_transcript.zip, then extracts code.zip into a temporary directory and verifies byte-identical regeneration with the supplied dataset.

For individual steps:

```bash
python3 code/main.py
python3 code/evaluation/main.py
python3 code/evaluation/samples.py
```

The agent retrieves campaign briefs, eligible scopes, cutoff-visible outcome and secondary reports, current signed limits, completed comparisons and requested benchmark extracts. Media observations are recorded in media_observations.json from direct static-image inspection and timestamped video frames. Served windows come from video_segment_metrics, so a feature elsewhere in a master video does not qualify a shorter cut.

Funding requires settled qualifying outcomes, the secondary constraint and current placement clearance. Scope, ad and local fulfillment caps apply. Full-booking forecasts round projected outcomes down; signed contribution terms override generic values for the relevant reservation. Proposed test costs include both arms and setup; capacity, delivery and reporting time determine whether a quoted slot is feasible. Test estimates do not reduce rollout balance.

Completed comparisons report both arms and avoid assigning causal credit beyond the documented isolated change. The independent evaluator recomputes counts, rates, settlement, caps, capacity, test arithmetic and execution-record consistency. Passing these checks does not guarantee official acceptance, optimal marketing performance or statistical significance.

Runtime model calls, tokens and model cost are zero. Development used assistant tools and visual inspection; development token usage is unavailable. Scored execution records are not coding-session exports.

## Transcript limitation

The local coding environment disconnected before the final build. Complete native coding-session exports and the earlier local log are unavailable to a remote build. The packager preserves any existing local log, adds an explicitly labeled build summary, and includes an honest missing-export disclosure. It does not invent a transcript. If you can export the completed coding sessions, stage their public prompts/responses/tool activity and replace the disclosure before final submission. Exclude private reasoning, credentials and unrelated history.

The verification workflow does not upload generated files or session artifacts. Generated submissions and logs remain outside version control.
