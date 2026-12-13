from __future__ import annotations
import csv, json, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dataset"
OUT = ROOT / "output.csv"
REPORT = Path(__file__).with_name("evaluation.md")
EXPECTED = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json", "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]

def load_csv(path):
    with path.open(newline="", encoding="utf-8") as f: return list(csv.DictReader(f))

def main():
    reqs = load_csv(DATA / "marketing_requests.csv")
    out = load_csv(OUT)
    db = sqlite3.connect(":memory:")
    for n in ("case_scopes", "ad_limits"):
        db.execute(f"ATTACH DATABASE ? AS {n}", (str(DATA / f"{n}.sqlite"),))
    verdicts=[]
    if out and list(out[0]) != EXPECTED: raise SystemExit(f"Wrong output header: {list(out[0])}")
    if len(out) != len(reqs): raise SystemExit(f"Expected {len(reqs)} rows; got {len(out)}")
    lookup={r["case_id"]:r for r in reqs}
    if len({r["case_id"] for r in out}) != len(out): raise SystemExit("Duplicate case_id")
    if set(lookup) != {r["case_id"] for r in out}: raise SystemExit("Input/output case IDs differ")
    for row in out:
        req=lookup[row["case_id"]]; issues=[]
        try:
            alloc=json.loads(row["allocations_json"]); metrics=json.loads(row["decision_metrics_json"])
            creatives=json.loads(row["creative_recommendations_json"]); comps=json.loads(row["comparisons_json"]); refs=json.loads(row["evidence_refs_json"])
            if not all(isinstance(x,list) for x in (alloc,metrics,creatives,comps,refs)): issues.append("JSON columns must be arrays")
        except Exception as e:
            issues.append(f"invalid JSON: {e}"); alloc=[]
        budget=float(req["budget_usd"]); total=0.0; scope_totals={}
        for a in alloc:
            try:
                amount=float(a["allocation_usd"]); total+=amount
                scope=a["scope"]["scope_id"]; ad=a["ad_variant_id"]
                scope_totals[scope]=scope_totals.get(scope,0.0)+amount
                eligible=db.execute("SELECT eligible,max_spend_usd FROM case_scopes.case_scopes WHERE case_id=? AND scope_id=?",(row["case_id"],scope)).fetchone()
                if not eligible or eligible[0] != 1: issues.append(f"ineligible/unknown scope {scope}")
                if eligible and eligible[1] is not None and scope_totals[scope] > float(eligible[1])+0.01: issues.append(f"scope cap exceeded {scope}")
                lim=db.execute("SELECT max_spend_usd FROM ad_limits.ad_limits WHERE scope_id=? AND ad_id=? AND effective_on<=? AND reported_on<=? ORDER BY reported_on DESC LIMIT 1",(scope,ad,req["as_of"],req["as_of"])).fetchone()
                if lim and lim[0] is not None and amount > float(lim[0])+0.01: issues.append(f"ad cap exceeded {ad}/{scope}")
                if amount <= 0: issues.append("non-positive allocation")
            except Exception as e: issues.append(f"invalid allocation: {e}")
        unalloc=float(row["unallocated_budget_usd"])
        if abs(total+unalloc-budget)>0.02: issues.append("budget does not reconcile")
        if unalloc < -0.01: issues.append("negative unallocated budget")
        verdict="PASS" if not issues else "REVIEW"
        verdicts.append((row["case_id"], verdict, issues))
    REPORT.write_text("# Evaluation\n\nDeterministic structural and constraint checks for every scored request. A PASS means the checks below found no issue; it is not an independent judgment that the marketing recommendation is optimal.\n\n"+"\n".join(f"- `{cid}`: **{v}**"+(f" — {'; '.join(issues)}" if issues else "") for cid,v,issues in verdicts)+f"\n\nCases: {len(verdicts)}. PASS: {sum(v=='PASS' for _,v,_ in verdicts)}. REVIEW: {sum(v!='PASS' for _,v,_ in verdicts)}.\n",encoding="utf-8")
    print(f"Evaluated {len(verdicts)} cases; PASS={sum(v=='PASS' for _,v,_ in verdicts)} REVIEW={sum(v!='PASS' for _,v,_ in verdicts)}")
if __name__ == "__main__": main()
