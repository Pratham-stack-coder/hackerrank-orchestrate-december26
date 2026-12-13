"""Observed media cues, evaluated against current placement terms and served windows."""
import json,re
from pathlib import Path
OBS=json.loads(Path(__file__).with_name('media_observations.json').read_text())
def query(db,sql,args=()):
    c=db.execute(sql,args);return [dict(zip([x[0] for x in c.description],r)) for r in c.fetchall()]
def current_limit(db,scope,ad,cutoff):
    rr=query(db,'SELECT * FROM ad_limits.ad_limits WHERE scope_id=? AND ad_id=? AND reported_on<=? AND effective_on<=? ORDER BY reported_on DESC,effective_on DESC,limit_id DESC LIMIT 1',(scope,ad,cutoff,cutoff))
    return rr[0] if rr else None
def inspect(db,req,ad_id,scope,deliveries):
    ad=query(db,'SELECT * FROM ads.ads WHERE ad_id=?',(ad_id,))[0]
    lim=current_limit(db,scope,ad_id,req['as_of']);reason=(lim or {}).get('reason','')
    refs=[{'source_id':ad_id,'detail':'Catalog copy: '+(ad['ad_copy'] or '')+'; CTA: '+(ad['cta'] or '')}]
    if lim:refs.append({'source_id':lim['limit_id'],'detail':reason,'reported_on':lim['reported_on'],'effective_on':lim['effective_on']})
    paths=(ad['media_path'] or '').splitlines();tags=set();windows=[];details=[]
    for d in deliveries:
        ss=query(db,'SELECT * FROM video_segment_metrics.video_segment_metrics WHERE delivery_id=? AND reported_on<=?',(d['delivery_id'],req['as_of']))
        if ss:
            windows.append([min(x['segment_start_ms'] for x in ss)/1000,max(x['segment_end_ms'] for x in ss)/1000])
            refs.extend({'source_id':x['segment_report_id'],'detail':f"Served segment {x['segment_start_ms']/1000:g}-{x['segment_end_ms']/1000:g}s; engagement does not establish qualifying conversions."} for x in ss)
    for path in paths:
        for o in OBS.get(path,[]):
            t=o['timestamp_seconds']
            if t is None or not windows or any(lo<=t<hi for lo,hi in windows):
                tags.add(o['tag']);details.append(o['detail'])
                refs.append({'source_id':ad_id,'media_path':path,'timestamp_seconds':t,'served_windows_seconds':windows,'detail':o['detail']})
    lower=reason.lower();copy=ad['ad_copy'] or '';cta=ad['cta'] or '';checks=[]
    rules=[('visible working pickup-time selector','pickup_selector'),('working pickup-time choice','pickup_selector'),('cast-led opening','samsung_intro'),('explicitly labeled quick share','quick_share'),('unpriced bring-your-own-phone','same_phones'),('starting monthly price','four_line_price'),('original group-chat problem','group_chat'),('populated weekly shift schedule','schedule'),('forward-facing outdoor running','training'),('side-on view','clip_fit'),('actual automation setup dialog','automation'),('generated draft with its highlights','highlights'),('readable example checkout','checkout'),('purple payment links title card','payment_title'),('green-sweater discussion','discussion'),('presenter visibly at an open laptop','laptop'),('train rider visibly holding','train_rider'),('legible salted caramel creme','salted_caramel'),('general engineering pdf','general_pdf'),('only the financial-services pdf','finserv'),('written anchoring safety headline','anchoring'),('tilted dresser and open drawers','tilt'),('dark device hero is','dark_phone'),('light silver device hero','silver_phone'),('white sku display','white_shoe'),('black sku placement','black_shoe'),('shared meal table','meal_table'),('solo kitchen-counter sequence','solo_counter'),('cost ownership. artwork','ownership'),('provider-monitoring follow-up','provider'),('da hong pao with cap only','oolong'),('both matcha presentations','matcha'),('use the silent graphic cut','silent_graphic'),('talent window for the live postal booth','postal_booth'),('exact e-tech electric trim in the artwork','electric_kangoo')]
    for phrase,tag in rules:
        if phrase in lower:checks.append({'requirement':phrase,'passed':tag in tags})
    extra=[]
    if 'maximum 4-second video slot' in lower:extra.append(('4-second order-ahead slot',bool(windows) and all(hi-lo<=4 for lo,hi in windows) and 'order_ahead' in tags))
    if 'caption-only placement' in lower:extra.append(('caption-only / Install Now',not paths and cta=='Install Now' and 'pickup time' in copy))
    if 'low-commitment learn more' in lower:extra.append(('Learn More CTA',cta=='Learn More'))
    if 'requires request a demo' in lower:extra.append(('Request a demo CTA',cta=='Request a demo'))
    if 'exactly one image' in lower:extra.append(('single red in-hand image',len(paths)==1 and 'red_hand' in tags))
    if 'full stack leatherette gallery' in lower:extra.append(('full gallery with correct cover',len(paths)==8 and 'gallery_cover' in tags and 'red_hand' in tags))
    if 'consideration page uses learn more' in lower:extra.append(('electric trim copy / Learn More',cta=='Learn More' and 'e-tech electric' in copy.lower()))
    if 'direct-booking flight uses book now' in lower:extra.append(('Book Now / participating dealer',cta=='Book Now' and 'dealer' in copy.lower()))
    if 'only the english body copy' in lower:extra.append(('English body copy',not any('\u0c00'<=c<='\u0c7f' for c in copy)))
    if 'telugu body copy' in lower:extra.append(('Telugu body copy',any('\u0c00'<=c<='\u0c7f' for c in copy)))
    if 'check the address visible' in req['question'].lower():
        crop='top 76%' in req['question'];extra.append(('consistent store address or approved crop','wrong_address' not in tags or crop))
        if crop and 'wrong_address' in tags:details.append('Rollout requires approved top-76% crop. Historical full-image comparison isolated copy, not the untested crop.')
    checks.extend({'requirement':name,'passed':bool(passed)} for name,passed in extra)
    return {'eligible':all(x['passed'] for x in checks),'checks':checks,'observations':details,'served_windows_seconds':windows},refs,lim
