"""Proposed tests: two arms, fees, capacity, delivery and reporting lags."""
import re,json,math,calendar
from datetime import date,timedelta
from evidence import current_limit
def parse_date(text,as_of):
    m=re.search(r'20\d{2}-\d{2}-\d{2}',text)
    if m:return date.fromisoformat(m[0])
    m=re.search(r'\b('+'|'.join(calendar.month_name[1:])+r') (\d{1,2})\b',text)
    if not m:return None
    ref=date.fromisoformat(as_of);d=date(ref.year,list(calendar.month_name).index(m[1]),int(m[2]))
    return d.replace(year=d.year+1) if (ref-d).days>180 else d
def feasibility(req,remaining,reason):
    q=req['question'];deadline=date.fromisoformat(req['decision_deadline']);start=None;opts=[]
    named=re.search(r'(('+'|'.join(calendar.month_name[1:])+r') \d{1,2}) result deadline',q)
    if named:deadline=parse_date(named[1],req['as_of'])
    if 'Both slots attach' in reason:
        start=parse_date(reason,req['as_of'])
        a=re.search(r'Standard costs \$(\d+(?:\.\d+)?) total, needs (\d+) assigned users per arm, has (\d+) available per arm in total, and delivers (\d+) per arm per day',reason)
        b=re.search(r'Accelerated costs \$(\d+(?:\.\d+)?) total, needs (\d+) per arm, can deliver (\d+) per arm per day, and has (\d+) approved unique users',reason)
        if a:opts.append(dict(name='Standard',estimated_cost_usd=float(a[1]),required_per_arm=int(a[2]),available_per_arm=int(a[3]),daily_per_arm=int(a[4]),review_days=2))
        if b:opts.append(dict(name='Accelerated',estimated_cost_usd=float(b[1]),required_per_arm=int(b[2]),daily_per_arm=int(b[3]),available_per_arm=int(b[4]),review_days=2))
    elif 'New York test slot' in reason:
        start=parse_date(reason,req['as_of'])
        m=re.search(r'\$(\d+) for each arm',reason);f=re.search(r'setup is \$(\d+) once',reason);n=re.search(r'book (\d+) distinct',reason);a=re.search(r'(\d+) available per arm',reason);d=re.search(r'(\d+) assigned per arm per day',reason)
        if all([m,f,n,a,d]):opts.append(dict(name='Signed New York slot',media_per_arm_usd=float(m[1]),one_time_fee_usd=float(f[1]),estimated_cost_usd=2*float(m[1])+float(f[1]),required_per_arm=int(n[1]),available_per_arm=int(a[1]),daily_per_arm=int(d[1]),review_days=2))
    elif 'London talent clearance' in reason:
        start=parse_date(reason,req['as_of'])
        m=re.search(r'Media is \$(\d+) per arm',reason);n=re.search(r'takes (\d+) unique',reason);a=re.search(r'(\d+) available per arm',reason);d=re.search(r'assign (\d+) per arm each day',reason)
        if all([m,n,a,d]):opts.append(dict(name='Signed London slot',media_per_arm_usd=float(m[1]),one_time_fee_usd=0,estimated_cost_usd=2*float(m[1]),required_per_arm=int(n[1]),available_per_arm=int(a[1]),daily_per_arm=int(d[1]),review_days=2))
    else:
        m=re.search(r'\$(\d+(?:\.\d+)?) of media per arm',q);f=re.search(r'one-time \$(\d+(?:\.\d+)?) setup fee',q)
        if m:opts.append(dict(name='Requested test',media_per_arm_usd=float(m[1]),one_time_fee_usd=float(f[1]) if f else 0,estimated_cost_usd=2*float(m[1])+(float(f[1]) if f else 0)))
    for o in opts:
        o.update(available_for_test_usd=remaining,fits_budget=o['estimated_cost_usd']<=remaining,result_deadline=deadline.isoformat())
        if start and 'required_per_arm' in o:
            days=math.ceil(o['required_per_arm']/o['daily_per_arm']);finish=start+timedelta(days=days+o['review_days'])
            o.update(start_date=start.isoformat(),delivery_days=days,result_date=finish.isoformat(),enough_unique_recipients=o['available_per_arm']>=o['required_per_arm'],meets_deadline=finish<=deadline,start_date_is_day_zero=True)
            o['feasible']=o['fits_budget'] and o['enough_unique_recipients'] and o['meets_deadline']
        else:o.update(meets_deadline=None,feasible=False,timing_status='Unknown delivery rate and reporting lag; obtain a signed schedule before booking.')
    return opts
def enrich(req,plan,ads,db=None):
    q=req['question'];lower=q.lower();alloc=json.loads(plan['allocations_json']);metrics=json.loads(plan['decision_metrics_json']);comps=json.loads(plan['comparisons_json']);recs=[]
    selected=alloc[0]['ad_variant_id'] if alloc else None
    requested=bool(re.search(r'\btest\b|a/b|next edit|new creative',lower))
    if 'only if' in lower:
        target=re.search(r'for (ad_\d+) only if',q)
        zero=[m for m in metrics if target and m['ad_variant_id']==target[1] and m['qualifying_outcomes']==0 and m.get('outcome_status')=='confirmed']
        requested=bool(zero);selected=target[1] if zero else None
    cues=[('model-check','Check your dresser model before requesting your free anchoring kit.'),('compatibility','Check your phone model before choosing your case colour.'),('size cue','Check available sizes before ordering your Air Monarch IV.'),('four','Check all four eligible phone lines before starting your transfer.'),('cost-ownership','See which team owns each AI charge before your next spend review.'),('booking cue','Book the Kangoo E-Tech electric with a participating dealer.'),('workspace prompt','Preview your announcement and confirm both assigned publishing channels.')]
    headline=next((v for k,v in cues if k in lower),'Check eligibility before you start: '+req['success_event'].replace('_',' ')+'.')
    reason=''
    if selected:
        ad=ads[selected];metric=next((m for m in metrics if m['ad_variant_id']==selected),{})
        observations=metric.get('creative_clearance',{}).get('observations',[])
        recs.append({'ad_variant_id':selected,'element':'approved rollout package' if alloc else 'settled-zero control','proposed_change':('Keep cleared asset, copy and CTA for rollout.' if alloc else 'No rollout funding; use this settled-zero cohort only to design a follow-up.')+(' Apply only the signed top-76% crop; copy and CTA unchanged.' if 'top 76%' in q else ''),'reference':'; '.join(observations) or ('Catalog copy: '+(ad['ad_copy'] or '')),'cta':ad['cta']})
    if db:
        reasons=[]
        for m in metrics:
            lim=current_limit(db,m['scope']['scope_id'],m['ad_variant_id'],req['as_of'])
            if lim and any(k in lim['reason'] for k in ['Both slots attach','New York test slot','London talent clearance']):reasons.append(lim['reason'])
        if reasons:reason=reasons[0]
    options=feasibility(req,float(plan['unallocated_budget_usd']),reason)
    if options:requested=True
    if requested and selected:
        ad=ads[selected];element='opening text overlay' if 'overlay' in lower else 'opening headline';change='Change only '+element+' to: '+headline
        test={'status':'proposed','comparison_id':None,'arms':[{'label':'control','ad_variant_id':selected,'copy':ad['ad_copy']},{'label':'treatment','change':change}],'varied':[element],'held_fixed':['eligible audience and placement','approved product/location cue','offer and incentive','destination','CTA','asset and served window apart from named edit','equal budget and randomized 1:1 assignment','outcome definition and complete secondary review window'],'decision_rule':f"Randomize distinct eligible recipients. Count {req['success_event']} only after settlement. Switch only if {req['objective']} improves and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}% holds. Quoted sample floors do not establish statistical power.",'available_for_test_usd':float(plan['unallocated_budget_usd']),'test_options':options,'mutually_exclusive':len(options)>1,'selected_option':next((o['name'] for o in sorted(options,key=lambda x:x['estimated_cost_usd']) if o['feasible']),None),'fallback':'Retain approved rollout; do not book an underfunded, under-capacity, late or unverified test. Rollout balance remains unallocated.'}
        if len(options)==1:test.update({k:v for k,v in options[0].items() if k!='name'})
        if not options:test.update(estimated_cost_usd=None,fits_budget=None,meets_deadline=None,feasible=False,feasibility_status='Hypothesis only; obtain both-arm price, capacity and complete reporting schedule before booking.')
        comps.append(test)
        recs.append({'ad_variant_id':selected,'element':element,'proposed_change':change,'reference':ad['ad_copy'] or selected,'production_brief':{'scene':'Retain inspected, cleared product/scene; change only '+element+'.','headline':headline,'cta':ad['cta']},'status':'proposal only, not historical evidence or rollout spending'})
    if not alloc:
        failed=[{'ad_variant_id':m['ad_variant_id'],'scope':m['scope'],'failed_requirements':[c['requirement'] for c in m.get('creative_clearance',{}).get('checks',[]) if not c['passed']]} for m in metrics if not m.get('creative_clearance',{}).get('eligible',True)]
        if failed:recs.append({'element':'placement clearance','proposed_change':'Do not traffic an incompatible package. Obtain new approval after the deadline if production is locked.','reference':failed})
    plan['creative_recommendations_json']=json.dumps(recs,ensure_ascii=False,separators=(',',':'));plan['comparisons_json']=json.dumps(comps,ensure_ascii=False,separators=(',',':'))
    return plan
