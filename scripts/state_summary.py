#!/usr/bin/env python3
"""生成一页纸状态摘要。用法：python state_summary.py <cases.json> [--case NAME]"""
import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rebalance_check import load_case, check  # noqa: E402
from drawdown_monitor import monitor  # noqa: E402


def summarize(name, case):
    rb = check(name, case)
    max_drift = max((abs(r["drift_pp"]) for r in rb["assets"] if r["drift_pp"] is not None), default=0.0)
    dd_result = monitor(name, case) if case.get("nav") else None
    dd = dd_result["max_drawdown_pct"] if dd_result else None
    trigger = dd_result["trigger"] if dd_result else "none"
    action_class = dd_result["action_class"] if dd_result else None

    if action_class in ("风险降档", "策略终止"):
        state = "调整"
    elif (rb["status"] == "data_incomplete" or rb["status"] == "rebalance"
          or trigger == "review"
          or any("physical_gold_over_subcap" in w for w in rb["warnings"])):
        state = "观察"
    else:
        state = "维持"

    discipline = dd_result["discipline"] if dd_result else "none"
    line = (f"{name} | 等级 {case.get('level', '?')} | 状态 {state} | "
            f"最大偏离 {round(max_drift, 2)}pp | 最大回撤 {dd if dd is not None else 'NA'}% | "
            f"纪律 {discipline} | 触发 {trigger} | 数据截止 {case.get('data_date', '?')}")
    return {
        "case": name,
        "state": state,
        "max_drift_pp": round(max_drift, 2),
        "max_drawdown_pct": dd,
        "discipline": discipline,
        "drawdown_trigger": trigger,
        "action_class": action_class,
        "recovery_review_allowed": dd_result["recovery_review_allowed"] if dd_result else False,
        "line": line,
        "warnings": rb["warnings"],
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cases")
    p.add_argument("--case", default=None)
    args = p.parse_args()
    name, case = load_case(args.cases, args.case)
    print(json.dumps(summarize(name, case), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
