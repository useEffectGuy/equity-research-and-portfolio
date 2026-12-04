#!/usr/bin/env python3
"""M0.1 目标压力预检。用法：

    python target_pressure.py --period-target 4 --horizon-days 15 --annual-vol 18 \
        --capital 5000 --roundtrip-cost 15

或（相对目标）：

    python target_pressure.py --period-target 2 --horizon-days 20 --active-vol 10 \
        --capital 100000 --roundtrip-cost 100 --relative

输出 target_pressure 结果，供 scene_result 使用。比率只是目标相对波动的压力指标，
不是达成概率，也不代表预期收益。
"""
import argparse
import json
import math


def compute(period_target_pct, horizon_days, capital, roundtrip_cost,
            annual_vol_pct=None, active_vol_pct=None, annual_target_pct=None,
            goal_type="absolute"):
    """返回目标压力结果。所有场景先扣往返成本；有效目标 <= 0 判 cost_infeasible。"""
    if horizon_days is None or horizon_days <= 0:
        return {"status": "data_insufficient", "note": "缺少有效期限"}
    if capital is None or capital <= 0 or roundtrip_cost is None:
        return {"status": "data_insufficient", "note": "缺少本金或往返成本，无法扣成本"}

    if period_target_pct is not None:
        gross = float(period_target_pct)
        target_basis = "period"
    elif annual_target_pct is not None:
        gross = ((1 + annual_target_pct / 100) ** (horizon_days / 244) - 1) * 100
        target_basis = "annualized"
    else:
        return {"status": "data_insufficient", "note": "缺少收益目标"}

    vol = active_vol_pct if goal_type == "relative" else annual_vol_pct
    if vol is None or vol <= 0:
        return {"status": "data_insufficient", "note": "缺少可用波动率，不计算比率"}

    scale = math.sqrt(horizon_days / 244)
    horizon_vol = vol * scale
    cost_pct = roundtrip_cost / capital * 100
    effective = gross - cost_pct

    result = {
        "status": "calculated",
        "goal_type": goal_type,
        "target_basis": target_basis,
        "gross_target_period_pct": round(gross, 2),
        "all_in_cost_pct": round(cost_pct, 2),
        "effective_target_period_pct": round(effective, 2),
        "horizon_volatility_pct": round(horizon_vol, 2),
        "target_pressure_ratio": None,
        "verdict": None,
        "note": "比率是压力指标，不是达成概率；收益来源须独立核实",
    }
    if effective <= 0:
        result["verdict"] = "cost_infeasible"
        return result

    ratio = effective / horizon_vol
    result["target_pressure_ratio"] = round(ratio, 2)
    if ratio < 1:
        result["verdict"] = "return_source_review"
    elif ratio < 1.5:
        result["verdict"] = "high_pressure"
    else:
        result["verdict"] = "extreme_pressure"
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--period-target", type=float, default=None, help="持有期目标收益 %%")
    p.add_argument("--annual-target", type=float, default=None, help="年化目标收益 %%")
    p.add_argument("--horizon-days", type=int, required=True)
    p.add_argument("--annual-vol", type=float, default=None, help="标的年化波动率 %%")
    p.add_argument("--active-vol", type=float, default=None, help="相对目标主动收益年化波动率 %%")
    p.add_argument("--capital", type=float, required=True)
    p.add_argument("--roundtrip-cost", type=float, required=True, help="估算往返成本（元）")
    p.add_argument("--relative", action="store_true", help="相对收益目标（用主动波动率）")
    args = p.parse_args()
    result = compute(
        period_target_pct=args.period_target,
        horizon_days=args.horizon_days,
        capital=args.capital,
        roundtrip_cost=args.roundtrip_cost,
        annual_vol_pct=args.annual_vol,
        active_vol_pct=args.active_vol,
        annual_target_pct=args.annual_target,
        goal_type="relative" if args.relative else "absolute",
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
