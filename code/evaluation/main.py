"""Independent recomputation of scored metrics, allocations, cutoffs and test arithmetic."""
import csv,json,sqlite3,math,operator,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OPS={'<=':operator.le,'<':operator.lt,'>=':operator.ge,'>':operator.gt}
HEADER=['case_id','allocations_json','unallocated_budget_usd','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json','rationale']
def read_csv(p):
    with p.open(newline='',encoding='utf-8') as f:return list(csv.DictReader(f))
def main():
    reqs=read_csv(ROOT/'dataset/marketing_requests.csv');out=read_csv(ROOT/'output.csv')
    assert out and list(out[0])==HEADER,'Wrong header'
    lookup={r['case_id']:r for r in reqs}
    assert len(out)==len(reqs) and {r['case_id'] for r in out}==set(lookup),'Case coverage mismatch'
    assert len({r['case_id'] for r in out})==len(out),'Duplicate cases'
    db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
    for n in ['ads','case_scopes','delivery_report','outcome_reports','secondary_reports','ad_limits','ab_tests','video_segment_metrics']:
        db.execute(f'ATTACH DATABASE ? AS {n}',(str(ROOT/'dataset'/f'{n}.sqlite'),))
    def rows(sql,args=()):return [dict(x) for x in db.execute(sql,args)]
    verdicts=[]
    traces=[json.loads(line) for line in (ROOT/'code/evaluation/scored_traces.jsonl').read_text().splitlines()]
    trace_map={t['case_id']:t for t in traces}
    for record in out:
        req=lookup[record['case_id']];issues=[];checks=0
        def check(ok,msg):
            nonlocal checks
            checks+=1
            if not ok:issues.append(msg)
        cells={}
        for col in HEADER:
            if col.endswith('_json'):
                cells[col]=json.loads(record[col])
                check(isinstance(cells[col],list) and all(isinstance(x,dict) for x in cells[col]),col+' must contain objects')
        metrics=cells['decision_metrics_json'];alloc=cells['allocations_json'];scopes={};total=0
        for m in metrics:
            ds=rows('SELECT * FROM delivery_report.delivery_report WHERE scope_id=? AND ad_id=? AND delivery_date<=?',(m['scope']['scope_id'],m['ad_variant_id'],req['as_of']))
            spend=sum(d['spend_usd'] for d in ds);count=0;settled=True;num=den=0;sec_ok=True
            for d in ds:
                rr=rows('SELECT * FROM outcome_reports.outcome_reports WHERE delivery_id=? AND event=? AND reported_on<=? ORDER BY reported_on DESC LIMIT 1',(d['delivery_id'],req['success_event'],req['as_of']))
                if not rr or rr[0]['count'] is None or (rr[0]['settles_on'] and rr[0]['settles_on']>req['as_of']):settled=False
                else:count+=rr[0]['count']
                sr=rows('SELECT * FROM secondary_reports.secondary_reports WHERE delivery_id=? AND metric=? AND reported_on<=? ORDER BY reported_on DESC LIMIT 1',(d['delivery_id'],req['secondary_metric'],req['as_of']))
                if not sr or sr[0]['numerator'] is None or not sr[0]['denominator'] or (sr[0]['settles_on'] and sr[0]['settles_on']>req['as_of']):sec_ok=False
                else:num+=sr[0]['numerator'];den+=sr[0]['denominator']
            check(abs(m['spend_usd']-spend)<1e-7,'historical spend mismatch')
            check(m['qualifying_outcomes']==(count if settled else None),'outcome settlement/count mismatch')
            rate=100*num/den if sec_ok and den else None
            check(m['secondary']['value']==rate,'secondary denominator, cutoff or precision mismatch')
            meets=OPS[req['secondary_operator']](rate,float(req['secondary_limit_pct'])) if rate is not None else None
            check(m['secondary']['meets_limit']==meets,'secondary limit mismatch')
            if req['objective']!='net_value':
                value=round(spend/count,2) if settled and count else None
                check(m['primary']['value']==value,'cost per outcome mismatch')
            if 'projected_outcomes' in m and 'reservation_price_usd' in m:
                projected=math.floor(m['reservation_price_usd']*count/spend+1e-10)
                check(m['projected_outcomes']==projected,'projected whole outcome mismatch')
        for a in alloc:
            amount=a['allocation_usd'];total+=amount;sid=a['scope']['scope_id'];ad=a['ad_variant_id'];scopes[sid]=scopes.get(sid,0)+amount
            scope=rows('SELECT * FROM case_scopes.case_scopes WHERE scope_id=? AND case_id=?',(sid,req['case_id']))
            check(bool(scope) and scope[0]['eligible']==1,'ineligible scope')
            if scope and scope[0]['max_spend_usd'] is not None:check(scopes[sid]<=scope[0]['max_spend_usd']+1e-7,'scope cap')
            meta=rows('SELECT * FROM ads.ads WHERE ad_id=?',(ad,))
            check(bool(meta) and meta[0]['ad_source']=='campaign' and meta[0]['campaign_id']==req['campaign_id'],'wrong campaign or peer funding')
            check(math.isfinite(amount) and amount>0,'nonpositive/nonfinite amount')
            matching=[m for m in metrics if m['scope']['scope_id']==sid and m['ad_variant_id']==ad]
            check(len(matching)==1,'missing/duplicate funding metric')
            if matching:
                m=matching[0];check(m['primary']['status']=='confirmed' and m['secondary']['status']=='confirmed' and m['secondary']['meets_limit'] is True,'funded unsettled/failing metric')
                check(m.get('creative_clearance',{}).get('eligible') is True,'funded incompatible creative')
            lim=rows('SELECT * FROM ad_limits.ad_limits WHERE scope_id=? AND ad_id=? AND reported_on<=? AND effective_on<=? ORDER BY reported_on DESC,effective_on DESC,limit_id DESC LIMIT 1',(sid,ad,req['as_of'],req['as_of']))
            if lim:
                l=lim[0]
                if l['max_spend_usd'] is not None:check(amount<=l['max_spend_usd']+1e-7,'ad cap')
                if l['remaining_capacity'] is not None and matching and 'full-budget alternatives' not in req['question'] and 'No partial blocks' not in req['question']:
                    check(amount*m['qualifying_outcomes']/m['spend_usd']<=l['remaining_capacity']+1e-6,'local fulfillment capacity')
        check(abs(total+float(record['unallocated_budget_usd'])-float(req['budget_usd']))<.005,'budget mismatch')
        check(float(record['unallocated_budget_usd'])>=0,'negative balance')
        for c in cells['comparisons_json']:
            if c['status']=='proposed':
                for o in c.get('test_options',[]):
                    check(o['fits_budget']==(o['estimated_cost_usd']<=float(record['unallocated_budget_usd'])),'test affordability')
                    if 'media_per_arm_usd' in o:check(abs(o['estimated_cost_usd']-2*o['media_per_arm_usd']-o['one_time_fee_usd'])<1e-7,'two-arm cost')
                    if 'required_per_arm' in o:
                        from datetime import date,timedelta
                        days=math.ceil(o['required_per_arm']/o['daily_per_arm'])
                        check(o['delivery_days']==days,'test delivery days')
                        check(o['result_date']==(date.fromisoformat(o['start_date'])+timedelta(days=days+o['review_days'])).isoformat(),'test result date')
                        check(o['enough_unique_recipients']==(o['available_per_arm']>=o['required_per_arm']),'unique capacity')
                        check(o['feasible']==(o['fits_budget'] and o['enough_unique_recipients'] and o['meets_deadline']),'test feasibility')
            elif c.get('comparison_id'):
                check(len(c.get('arm_results',[]))>=2,'completed comparison missing arm')
        t=trace_map.get(req['case_id']);check(bool(t),'missing execution record')
        if t:check(all(str(t['plan'][k])==str(record[k]) for k in HEADER),'trace/output mismatch')
        verdicts.append((req['case_id'],issues,checks))
    report='# Evaluation\n\nIndependent database recomputation checks counts, settlement, secondary rates, eligible funding, caps, capacity, test arithmetic and execution-record consistency. PASS means these checks passed; it does not establish optimal marketing performance, statistical significance or official acceptance. Visual observations were inspected during development and cached; the evaluator checks their application, not independent visual recognition.\n\n'
    report+=''.join(f"- {cid}: **{'REVIEW' if errors else 'PASS'}** — {n} checks; "+('; '.join(errors) if errors else 'retrieved reports, comparisons and allocation reconciled.')+'\n' for cid,errors,n in verdicts)
    bad=sum(bool(e) for _,e,_ in verdicts);report+=f'\nCases: {len(verdicts)}. PASS: {len(verdicts)-bad}. REVIEW: {bad}.\n'
    (ROOT/'code/evaluation/evaluation.md').write_text(report)
    print(f'Evaluated {len(verdicts)} cases: {len(verdicts)-bad} PASS, {bad} REVIEW')
    if bad:raise SystemExit(1)
if __name__=='__main__':main()
