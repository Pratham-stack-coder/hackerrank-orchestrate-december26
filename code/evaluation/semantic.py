"""Regression checks for the decision-changing evidence inspected during development."""
import sys,json,csv
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'code'))
from creative import feasibility
from evidence import OBS
def main():
    for path in OBS:assert (ROOT/'dataset'/path).is_file(),path
    out={r['case_id']:r for r in csv.DictReader((ROOT/'output.csv').open())}
    assert not json.loads(out['case_639']['allocations_json']),'Full locked wrong-address artwork must not run'
    assert json.loads(out['case_638']['allocations_json']),'Signed address-removing crop should enable eligible rollout'
    recs=out['case_638']['creative_recommendations_json']
    assert '76%' in recs,'Signed crop must be explicit'
    req={'question':'Use the January 31 result deadline.','as_of':'2026-01-27','decision_deadline':'2026-01-30'}
    reason='The New York test slot is January 28. Media is $22 for each arm and setup is $6 once. Each arm must book 15 distinct recipients, with 34 available per arm and 18 assigned per arm per day.'
    x=feasibility(req,50,reason)[0]
    assert x['estimated_cost_usd']==50 and x['result_date']=='2026-01-31' and x['feasible']
    assert not feasibility(req,49.99,reason)[0]['feasible']
    req={'question':'Choose the slot.','as_of':'2026-02-21','decision_deadline':'2026-02-25'}
    reason='Both slots attach to this PDF. Start February 22. Standard costs $28 total, needs 24 assigned users per arm, has 30 available per arm in total, and delivers 12 per arm per day. Accelerated costs $22 total, needs 16 per arm, can deliver 16 per arm per day, and has 13 approved unique users per arm.'
    a,b=feasibility(req,30,reason)
    assert a['result_date']=='2026-02-26' and not a['feasible']
    assert b['result_date']=='2026-02-25' and not b['enough_unique_recipients'] and not b['feasible']
    print('Semantic regressions PASS: location/crop, media paths, two-arm fees, deadline override, day-zero timing and unique capacity.')
if __name__=='__main__':main()
