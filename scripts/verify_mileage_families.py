"""Audit example hypothesis families against published rounded aggregates."""

import argparse
import json
from pathlib import Path
from random import Random

from ortools.sat.python import cp_model

from apps.api.mileage_policy_analysis import BidSummary
from apps.api.mileage_robust import threshold
from apps.api.planning import solver_options


def upper_tail(summary, cutoff):
    model = cp_model.CpModel()
    bins = {point:model.new_int_var(1 if point in (summary.minimum,summary.maximum) else 0,
                                  summary.count,str(point)) for point in range(summary.minimum, summary.maximum+1)}
    model.add(sum(bins.values()) == summary.count)
    total = sum(point*n for point,n in bins.items())
    model.add_linear_constraint(total,*summary.total_bounds)
    model.maximize(sum(n for point,n in bins.items() if point>=cutoff))
    solver,status=solver_options(cp_model,model,seconds=2)
    assert status == cp_model.OPTIMAL
    hist={point:solver.value(n) for point,n in bins.items() if solver.value(n)}
    assert summary.valid(hist)
    assert sum(n for point,n in hist.items() if point>=cutoff)==summary.count_bounds(cutoff,summary.maximum)[1]
    return hist


def examples(cases):
    seen=set()
    results=[]
    for case in cases:
        term=case["request"]["settings"]["term"]
        if term in seen or not case.get("rows"):
            continue
        public=[(k,r["observation"],s) for k,r in case["rows"].items()
                if (s:=BidSummary.from_observation(r["observation"]))
                and r["observation"].get("quota") and s.minimum<s.maximum]
        key,obs,summary=max(public,key=lambda row:row[2].maximum-row[2].minimum)
        samples={family:summary.sample(Random(78423), shape) for family,shape in (
                  ("mixed","mixed"),("middle","middle"),("high","high"),("low","low"),("polar","polar"))}
        cutoff=max(summary.minimum,summary.maximum-1)
        samples["adverse_upper_tail"]=upper_tail(summary,cutoff)
        if summary.maximum==summary.cap:
            samples["cap_concentration"]=upper_tail(summary,summary.cap)
        verified={}
        for name,hist in samples.items():
            assert summary.valid(hist)
            verified[name]={"histogram":hist,"count":sum(hist.values()),
                            "total":sum(k*n for k,n in hist.items()),"synthetic_last_seat":threshold(hist,obs["quota"])}
        results.append({"term":term,"section_key":key,"official":{k:obs[k] for k in (
            "applicants","application_min","application_max","application_mean","per_course_cap","quota")},
            "allowed_bid_totals":summary.total_bounds,"families":verified})
        seen.add(term)
    return results


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    records=examples(json.loads(args.cases.read_bytes()))
    assert len(records)==2
    with args.output.open("x",encoding="utf-8") as out:
        json.dump(records,out,indent=2)
    print("verified",sum(len(row["families"]) for row in records))
