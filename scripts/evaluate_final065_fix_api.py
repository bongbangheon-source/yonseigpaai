"""Run FIX language against the same real FastAPI and Supabase profile contract."""

import argparse
import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_final065_api as base
from scripts.check_phase03_http import LocalApi
from scripts.final065_supabase import environment, settings

PROMPTS = base.prompts
FRAMES = (
    "다른 조건은 그대로 두세요.",
    "지금 진로 계획이 좀 바뀌었는데요.",
    "검토할 사항 하나 있어.",
    "정정할게.",
)


def rewrite(group,index):
    message, primary, expected, options = PROMPTS(group,index)
    if group in {"credits","graduation","rules","courses","roadmap","registration","dialogue"}:
        message=f"{FRAMES[index % len(FRAMES)]} {message}"
    elif group=="refinement":
        message=f"다른 조건은 그대로 두세요. {message}"
    return message,primary,expected,options


def trace_conditions(config):
    from apps.api import academic_chat
    from apps.api.agent import parse_intent
    from apps.api.agent_intents import analyze_request
    from scripts.evaluate_final04b_counseling import setup_student

    with base.account(config) as (owner,token,_):
        profile=setup_student(owner)
        workspace=base.activate(owner,profile)
        api=LocalApi(config)
        before=base.snapshot(api,token,profile)
        message="검토할 사항 하나 있어. 2026-2 정확히 6학점 시간표. ECO1101 반드시 포함. 11시 이전 수업은 잡지 마."
        intents,context=analyze_request(message,parse_intent(message),academic_chat.Context())
        with patch.object(academic_chat,"preview",wraps=academic_chat.preview) as live:
            response=base.data(base.request(owner,profile,message),200)
        assert live.call_count==1
        solver=live.call_args.args[1].model_dump(mode="json")
        assert context.term=="2026-2" and response["primary_intent"]==intents.primary=="timetable"
        assert context.earliest_start==660 and solver["hours"]["start"]==660
        actual = {"required": solver["required"], "minimum": solver["minimum"],
                  "maximum": solver["maximum"], "target": solver["target"]}
        assert actual["required"] == ["ECO1101"], actual
        assert all(Decimal(actual[key]) == 6 for key in ("minimum", "maximum", "target")), actual
        assert any(row["tool"]=="generate_timetable" and row["output_valid"] for row in response["trace"]["tasks"])
        hypothetical=base.data(base.request(owner,profile,"ECO4104를 제외하면 졸업이 늦어지는지만 확인해 줘. 확정은 다음에 할게."),200)
        assert hypothetical["request_mode"]=="hypothetical" and not hypothetical.get("save_draft")
        assert hypothetical["primary_intent"]=="roadmap_refine"
        after=base.snapshot(api,token,profile)
        revision=base.data(owner.get(workspace+"/workspace"),200)["revision"]
        assert before==after and revision==1
    return {"synthetic":True,"real_product":True,"solver_called":True,"term":solver["term"],"required":solver["required"],
            "minimum":solver["minimum"],"maximum":solver["maximum"],"target":solver["target"],"hours":solver["hours"],
            "hypothetical_writes":False,"state_unchanged":True,"revision":revision,"external_calls":0}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--smoke",action="store_true")
    parser.add_argument("--only-trace",action="store_true")
    args=parser.parse_args()
    with environment("dev") as (workdir,project):
        config=settings(workdir,project)
        trace=trace_conditions(config)
        trace_path=args.output.parent/"actual-condition-trace.json"
        trace_path.write_text(json.dumps(trace,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        if not args.only_trace:
            with patch.object(base,"prompts",rewrite):
                base.run(config,args.output,args.smoke)


if __name__=="__main__":
    main()
