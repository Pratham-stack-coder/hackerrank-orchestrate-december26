"""Compare allocations with supplied worked examples; this is not a full semantic judge."""
import csv,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main

def allocations(row):
    return sorted((a['ad_variant_id'],a['scope']['scope_id'],round(float(a['allocation_usd']),2)) for a in json.loads(row['allocations_json']))

def run():
    expected={r['case_id']:r for r in csv.DictReader(open(main.DATA/'sample_output.csv'))}
    db=main.connect();results=[]
    for req in csv.DictReader(open(main.DATA/'sample_marketing_requests.csv')):
        got=main.analyze(db,req);want=expected[req['case_id']]
        ok=allocations(got)==allocations(want) and abs(float(got['unallocated_budget_usd'])-float(want['unallocated_budget_usd']))<0.01
        results.append({'case_id':req['case_id'],'allocation_match':ok,'actual':allocations(got),'expected':allocations(want)})
    target=Path(__file__).with_name('sample_results.json')
    target.write_text(json.dumps(results,indent=2))
    print(f"Allocation matches: {sum(r['allocation_match'] for r in results)}/{len(results)}")
    for r in results:
        if not r['allocation_match']: print(r)
if __name__=='__main__':run()
