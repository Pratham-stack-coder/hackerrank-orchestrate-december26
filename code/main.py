"""Deterministic campaign decision baseline for the December Orchestrate challenge."""
from __future__ import annotations

import csv
import json
import re
import sqlite3
from creative import enrich
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset"
OUT = ROOT / "output.csv"

def connect():
    db = sqlite3.connect(":memory:")
    for name in ("ads", "case_scopes", "delivery_report", "outcome_reports", "secondary_reports", "ad_limits", "ab_tests", "video_segment_metrics"):
        db.execute(f"ATTACH DATABASE ? AS {name}", (str(DATA / f"{name}.sqlite"),))
    return db

def rows(db, sql, args=()):
    cur = db.execute(sql, args)
    names = [x[0] for x in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]

def json_cell(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

def latest_reports(db, delivery_id, event, as_of):
    return rows(db, """SELECT * FROM outcome_reports.outcome_reports
        WHERE delivery_id=? AND event=? AND reported_on<=?
        ORDER BY reported_on DESC""", (delivery_id, event, as_of))

def choose_latest(records):
    return records[0] if records else None

def value_per_outcome(req, ad_id=None):
    matches = re.findall(r"\$(\d+(?:\.\d+)?) per qualifying unit for (ad_\d+)", req["question"])
    if matches:
        return next((float(v) for v, a in matches if a == ad_id), None)
    if req.get("outcome_value_usd") not in (None, ""):
        return float(req["outcome_value_usd"])
    m = re.search(r"\$(\d+(?:\.\d+)?)\s+per qualifying (?:unit|outcome)", req.get("question", ""), re.I)
    return float(m.group(1)) if m else 0.0

def analyze(db, req):
    cid, cutoff = req["case_id"], req["as_of"]
    scopes = rows(db, "SELECT * FROM case_scopes.case_scopes WHERE case_id=?", (cid,))
    scopes = [s for s in scopes if s["eligible"] == 1]
    candidates = []
    metrics = []
    source_refs = []
    all_delivery_ids = set()
    for s in scopes:
        dels = rows(db, """SELECT d.*, a.ad_source, a.campaign_id FROM delivery_report.delivery_report d
            JOIN ads.ads a ON a.ad_id=d.ad_id WHERE d.scope_id=? AND d.delivery_date<=? AND a.ad_source='campaign' AND a.campaign_id=?""",
                    (s["scope_id"], cutoff, req["campaign_id"]))
        by_ad = defaultdict(list)
        for d in dels:
            all_delivery_ids.add(d["delivery_id"])
            by_ad[d["ad_id"]].append(d)
        for ad_id, ds in by_ad.items():
            spend = sum(float(d["spend_usd"]) for d in ds)
            outcome_n = 0
            settled = True
            out_refs = []
            for d in ds:
                rr = choose_latest(latest_reports(db, d["delivery_id"], req["success_event"], cutoff))
                if not rr or (rr["settles_on"] and rr["settles_on"] > cutoff) or rr["count"] is None:
                    settled = False
                else:
                    outcome_n += rr["count"]
                    out_refs.append(rr["report_id"])
            sec_rows = []
            for d in ds:
                q = rows(db, """SELECT * FROM secondary_reports.secondary_reports
                    WHERE delivery_id=? AND metric=? AND reported_on<=? ORDER BY reported_on DESC LIMIT 1""",
                          (d["delivery_id"], req["secondary_metric"], cutoff))
                if q:
                    sec_rows.append(q[0])
            num = sum(r["numerator"] or 0 for r in sec_rows if not r["settles_on"] or r["settles_on"] <= cutoff)
            den = sum(r["denominator"] or 0 for r in sec_rows if not r["settles_on"] or r["settles_on"] <= cutoff)
            sec_status = "confirmed" if len(sec_rows) == len(ds) and all(r["numerator"] is not None and r["denominator"] and (not r["settles_on"] or r["settles_on"] <= cutoff) for r in sec_rows) and den else ("pending" if sec_rows else "unavailable")
            sec_value = round(100 * num / den, 2) if den else None
            op = req["secondary_operator"]
            limit = float(req["secondary_limit_pct"])
            meets = (sec_value <= limit if op == "<=" else sec_value < limit if op == "<" else sec_value >= limit if op == ">=" else sec_value > limit) if sec_value is not None else None
            if req["objective"] == "net_value":
                unit_value = value_per_outcome(req, ad_id)
                unit = (unit_value or 0) - float(req.get("incentive_cost_usd") or 0)
                primary_value = round(unit * outcome_n - spend, 2) if settled and unit_value is not None else None
                primary_name, primary_unit = "net_value_usd", "USD"
            else:
                primary_value = round(spend / outcome_n, 2) if outcome_n and settled else None
                primary_name, primary_unit = "cost_per_outcome", "USD"
            metric = {"spend_usd": spend, "qualifying_outcomes": outcome_n if settled else None, "ad_variant_id": ad_id, "scope": {"scope_id": s["scope_id"]},
                      "primary": {"name": primary_name, "value": primary_value, "unit": primary_unit,
                                  "status": "confirmed" if settled and primary_value is not None else "pending" if not settled else "unavailable"},
                      "secondary": {"name": req["secondary_metric"], "value": sec_value, "unit": "percent", "status": sec_status,
                                    "operator": op, "limit": limit, "meets_limit": meets}}
            metrics.append(metric)
            source_refs.extend({"source_id": d["delivery_id"], "detail": f"delivery, spend, and eligible scope evidence for {ad_id}"} for d in ds)
            source_refs.extend({"source_id": x, "detail": f"supports {ad_id} outcome count by {cutoff}"} for x in out_refs)
            source_refs.extend({"source_id": r["report_id"], "detail": f"supports {req['secondary_metric']} rate for {ad_id}"} for r in sec_rows)
            minimum = re.search(r"Require at least (\d+) confirmed outcomes", req["question"])
            enough = not minimum or outcome_n >= int(minimum[1])
            if primary_value is not None and meets is True and sec_status == "confirmed" and enough:
                candidates.append({"scope": s, "ad": ad_id, "ds": ds, "metric": metric, "primary": primary_value,
                                   "spend": spend, "outcomes": outcome_n})

    maximize = req["objective"] == "net_value"
    candidates.sort(key=lambda c: (c["primary"] / c["spend"] if maximize and c["spend"] > 0 else c["primary"]), reverse=maximize)
    if req["objective"] == "max_confirmed_outcomes" and "No partial blocks" in req["question"]:
        blocks = []
        for c in candidates:
            quotes = rows(db, "SELECT * FROM ad_limits.ad_limits WHERE scope_id=? AND ad_id=? AND reported_on<=? AND effective_on<=? ORDER BY reported_on DESC", (c["scope"]["scope_id"], c["ad"], cutoff, cutoff))
            if quotes and quotes[0]["max_spend_usd"] is not None and c["spend"] > 0:
                price = float(quotes[0]["max_spend_usd"])
                if price <= float(req["budget_usd"]) and price <= float(c["scope"]["max_spend_usd"] if c["scope"]["max_spend_usd"] is not None else req["budget_usd"]):
                    c["block_price"] = price
                    c["projected_outcomes"] = int(price / c["spend"] * c["outcomes"])
                    c["metric"]["projected_outcomes"] = c["projected_outcomes"]
                    blocks.append(c)
        candidates = sorted(blocks, key=lambda c: (-c["projected_outcomes"], c["block_price"], c["ad"]))[:1]
    shared = re.findall(r"shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$(\d+(?:\.\d+)?)", req["question"])
    shared_limit = next((float(v) for d,v in sorted(shared,reverse=True) if d <= cutoff), float(req["budget_usd"]))
    remaining = float(req["budget_usd"])
    allocations = []
    used = set()
    scope_spent = defaultdict(float)
    for c in candidates:
        if remaining <= 0:
            break
        key = (c["ad"], c["scope"]["scope_id"])
        if key in used:
            continue
        limits = rows(db, """SELECT * FROM ad_limits.ad_limits WHERE scope_id=? AND ad_id=?
            AND effective_on<=? AND reported_on<=? ORDER BY reported_on DESC""", (key[1], key[0], cutoff, cutoff))
        cap = max(0.0, float(c["scope"]["max_spend_usd"] if c["scope"]["max_spend_usd"] is not None else req["budget_usd"]) - scope_spent[key[1]])
        if limits:
            latest = limits[0]
            if latest["max_spend_usd"] is not None:
                cap = min(cap, float(latest["max_spend_usd"]))
            if latest["remaining_capacity"] is not None and c["outcomes"] > 0:
                cap = min(cap, float(latest["remaining_capacity"]) * c["spend"] / c["outcomes"])
        amt = round(min(remaining, cap, max(0, shared_limit - sum(a["allocation_usd"] for a in allocations))), 2)
        if "block_price" in c:
            amt = c["block_price"] if c["block_price"] <= amt else 0
        if amt > 0:
            allocations.append({"ad_variant_id": c["ad"], "scope": {"scope_id": key[1]}, "allocation_usd": round(amt, 2)})
            remaining -= amt
            scope_spent[key[1]] += amt
            used.add(key)

    creatives, comparisons = [], []
    for c in candidates[:1]:
        creatives.append({"ad_variant_id": c["ad"], "element": "current creative", "proposed_change": "Keep this eligible variant for the next spend block; review new results before increasing spend further.", "reference": c["ad"]})
    # Cite completed comparisons that have arms represented in the available case deliveries.
    delivery_ids = all_delivery_ids
    test_rows = rows(db, """SELECT * FROM ab_tests.ab_tests WHERE reported_on<=? ORDER BY comparison_id,arm_id""", (cutoff,))
    grouped = defaultdict(list)
    for t in test_rows:
        if t["delivery_id"] in delivery_ids:
            grouped[t["comparison_id"]].append(t)
    for test_id, arms in grouped.items():
        findings=[]
        for arm_id in sorted({x["arm_id"] for x in arms}):
            arm_deliveries=[x["delivery_id"] for x in arms if x["arm_id"]==arm_id]
            spend=0.0; outcomes=0; complete=True; nums=0; dens=0
            for did in arm_deliveries:
                d=rows(db,"SELECT spend_usd FROM delivery_report.delivery_report WHERE delivery_id=?",(did,))
                if d: spend+=float(d[0]["spend_usd"])
                out=choose_latest(latest_reports(db,did,req["success_event"],cutoff))
                if not out or out["count"] is None or (out["settles_on"] and out["settles_on"]>cutoff): complete=False
                else: outcomes+=out["count"]
                sr=rows(db,"SELECT numerator,denominator,settles_on FROM secondary_reports.secondary_reports WHERE delivery_id=? AND metric=? AND reported_on<=? ORDER BY reported_on DESC LIMIT 1",(did,req["secondary_metric"],cutoff))
                if sr and (not sr[0]["settles_on"] or sr[0]["settles_on"]<=cutoff):
                    nums+=sr[0]["numerator"] or 0; dens+=sr[0]["denominator"] or 0
            cost=f"${spend/outcomes:.2f} per outcome" if complete and outcomes else "outcome result pending or unavailable"
            rate=f", {req['secondary_metric']} {100*nums/dens:.2f}%" if dens else ""
            findings.append(f"{arm_id}: spend ${spend:.2f}, {outcomes if complete else 'pending'} qualifying outcomes, {cost}{rate}")
        comparisons.append({"status": "analyzed", "comparison_id": test_id,
                            "arms": sorted({x["arm_id"] for x in arms}),
                            "varied": sorted({x["changed_element"] for x in arms}),
                            "held_fixed": sorted({x["held_fixed"] for x in arms}),
                            "finding": "; ".join(findings)})
    rationale = (f"Ranked eligible campaign placements using {req['objective']} and checked {req['secondary_metric']} against {op} {limit}%. "
                 f"Allocated ${float(req['budget_usd'])-remaining:.2f} of ${float(req['budget_usd']):.2f}; unsupported or capped budget remains unallocated. "
                 f"Evidence was limited to records reported by {cutoff}.")
    return {"case_id": cid, "allocations_json": json_cell(allocations),
            "unallocated_budget_usd": round(remaining, 2), "decision_metrics_json": json_cell(metrics),
            "creative_recommendations_json": json_cell(creatives), "comparisons_json": json_cell(comparisons),
            "evidence_refs_json": json_cell(source_refs), "rationale": rationale}

def main():
    db = connect()
    with (DATA / "marketing_requests.csv").open(newline="", encoding="utf-8") as f:
        requests = list(csv.DictReader(f))
    ads = {a["ad_id"]: a for a in rows(db, "SELECT * FROM ads.ads")}
    rows_out = [enrich(r, analyze(db, r), ads) for r in requests]
    trace_path = ROOT / "code" / "evaluation" / "scored_traces.jsonl"
    with trace_path.open("w", encoding="utf-8") as trace:
        for request, plan in zip(requests, rows_out):
            trace.write(json.dumps({"case_id": request["case_id"], "request": request,
                "evidence_refs": json.loads(plan["evidence_refs_json"]), "plan": plan,
                "trace_type": "deterministic decision record; not an LLM reasoning trace"},
                ensure_ascii=False) + "\n")
    fields = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json", "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader(); w.writerows(rows_out)
    print(f"Wrote {len(rows_out)} plans to {OUT}")

if __name__ == "__main__":
    main()
