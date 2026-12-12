"""Evidence-linked copy tests and explicit test-price calculations."""
import re

def enrich(req, plan, ads):
    import json
    q=req['question']; lower=q.lower()
    allocations=json.loads(plan['allocations_json'])
    comparisons=json.loads(plan['comparisons_json'])
    refs=json.loads(plan['evidence_refs_json'])
    recommendations=[]
    requested=bool(re.search(r'\btests?\b', lower))
    # Proposals express hypotheses, never unobserved image/video facts.
    cues=[
        ('compatibility','Lead with the eligible phone-model requirement.'),
        ('size cue','Lead with a size-selection cue.'),
        ('four eligible','Lead with the requirement for four eligible phone lines.'),
        ('cost-ownership','Lead with a concrete cost-ownership example.'),
        ('booking cue','Lead with the eligible vehicle and participating-dealer booking requirement.'),
        ('workspace prompt','Lead with the requirement to publish to both assigned channels.'),
    ]
    change=next((v for k,v in cues if k in lower),'Lead with the qualifying action stated in the request: '+req['success_event'].replace('_',' ')+'.')
    if allocations and requested and 'only if' not in lower:
        ad_id=allocations[0]['ad_variant_id']; ad=ads.get(ad_id,{})
        copy=ad.get('ad_copy') or ''
        if copy:
            recommendations.append({'ad_variant_id':ad_id,'element':'copy opening','proposed_change':change,
                                    'reference':copy})
            refs.append({'source_id':ad_id,'detail':'Catalog copy used as the control: '+copy})
        # Replace the previous generic test; retain completed comparisons.
        comparisons=[c for c in comparisons if c.get('status')!='proposed']
        test={'status':'proposed','comparison_id':None,
              'arms':['Current approved copy','Proposed copy: '+change],
              'varied':['copy opening'],'held_fixed':['approved product and eligibility cues','audience','placement','offer','destination','CTA','media budget per arm'],
              'decision_rule':f"Switch only after the full outcome and secondary observation windows settle, if {req['objective']} improves and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%.",
              'available_for_test_usd':float(plan['unallocated_budget_usd'])}
        price=re.search(r'\$(\d+(?:\.\d+)?) of media per arm',q)
        fee=re.search(r'one-time \$(\d+(?:\.\d+)?) setup fee',q)
        if price:
            cost=2*float(price[1])+(float(fee[1]) if fee else 0)
            test.update(estimated_cost_usd=cost,fits_budget=cost<=float(plan['unallocated_budget_usd']),
                        media_per_arm_usd=float(price[1]),one_time_fee_usd=float(fee[1]) if fee else 0)
        comparisons.append(test)
    plan['creative_recommendations_json']=json.dumps(recommendations,ensure_ascii=False,separators=(',',':'))
    plan['comparisons_json']=json.dumps(comparisons,ensure_ascii=False,separators=(',',':'))
    plan['evidence_refs_json']=json.dumps(refs,ensure_ascii=False,separators=(',',':'))
    return plan
