#!/usr/bin/env python3
"""SAA 查表 + 估值分位约束 + TAA 偏离。用法：

    python saa_taa.py --level R3 --horizon 长期 --valuation 15 --taa "equity=+3,bond=-3"

这里 horizon 是**配置期限档**（短期 <3 年 / 中期 3—7 年 / 长期 >7 年），
不是单个策略的“策略期限”（1—3 个月等）。策略期限只决定离场纪律，见 scene-router.md。

输出目标权重区间；TAA 单类偏离 <= ±5pp，硬约束：单类 <= 80%、商品 <= 5%。
冲突顺序为“估值锚点 > TAA”：估值上限压到基准之下时，最终基准会被压回区间内。
`taa_requested` 是请求值（已截断 ±5pp），`taa_applied` 是资金闭合后的实际偏离，
`taa_effective` 是再经估值约束后的最终偏离。
"""
import argparse
import json

ASSET_KEYS = ("equity", "bond", "commodity", "cash")
ASSET_CAPS = {"equity": 80.0, "bond": 80.0, "commodity": 5.0, "cash": 100.0}

# (equity, bond, commodity, cash)，单位 %，来源 assets/matrices/saa-matrix.md
SAA_TABLE = {
    ("R1", "short"): (10, 60, 0, 30), ("R1", "mid"): (20, 65, 0, 15), ("R1", "long"): (30, 65, 0, 5),
    ("R2", "short"): (20, 55, 0, 25), ("R2", "mid"): (35, 55, 5, 5), ("R2", "long"): (45, 50, 3, 2),
    ("R3", "short"): (35, 45, 5, 15), ("R3", "mid"): (50, 40, 5, 5), ("R3", "long"): (60, 35, 3, 2),
    ("R4", "short"): (50, 35, 5, 10), ("R4", "mid"): (65, 25, 5, 5), ("R4", "long"): (75, 20, 3, 2),
    ("R5", "short"): (65, 25, 5, 5), ("R5", "mid"): (80, 15, 3, 2), ("R5", "long"): (80, 15, 3, 2),
}

LEVEL_ALIASES = {"保守": "R1", "稳健": "R2", "平衡": "R3", "成长": "R4", "进取": "R5"}
HORIZON_ALIASES = {"短期": "short", "中期": "mid", "长期": "long"}


def normalize_level(value):
    key = str(value).strip()
    if key in LEVEL_ALIASES:
        return LEVEL_ALIASES[key]
    return key.upper()


def normalize_horizon(value):
    key = str(value).strip()
    return HORIZON_ALIASES.get(key, key.lower())


def lookup(level, horizon):
    """查 SAA 基础权重；等级上限 R2（不可亏损/唯一资产）。"""
    key = (normalize_level(level), normalize_horizon(horizon))
    if key not in SAA_TABLE:
        raise SystemExit(f"unknown level/horizon: {key}")
    values = SAA_TABLE[key]
    return {name: float(v) for name, v in zip(ASSET_KEYS, values)}


def _range_of(base):
    return {
        name: {
            "base": base[name],
            "min": max(0.0, base[name] - 2),
            "max": min(ASSET_CAPS[name], base[name] + 2),
        }
        for name in ASSET_KEYS
    }


def apply_valuation(target, percentile):
    """权益 5 年分位约束：<20% 上限 +5pp；>90% 上限 -5pp、下限 -2pp。"""
    note = "估值分位未提供，未调整"
    if percentile is not None:
        p = float(percentile)
        if p < 20:
            target["equity"]["max"] = min(ASSET_CAPS["equity"], target["equity"]["max"] + 5)
            note = "估值低位：权益上限 +5pp"
        elif p > 90:
            target["equity"]["max"] = max(0.0, target["equity"]["max"] - 5)
            target["equity"]["min"] = max(0.0, target["equity"]["min"] - 2)
            if target["equity"]["min"] > target["equity"]["max"]:
                target["equity"]["min"] = target["equity"]["max"]
            note = "估值高位：权益上限 -5pp、下限 -2pp"
        elif 80 <= p <= 90:
            note = "估值偏高，不调整，报告需标注"
        else:
            note = "估值中性，不调整"
    return note


def apply_taa(base, deltas):
    """TAA 单类偏离 <= ±5pp；只能动用现金和负向偏离腾出的额度，保证合计 100%。"""
    adjusted = dict(base)
    requested = {}
    for name, delta in (deltas or {}).items():
        if name not in ASSET_KEYS or name == "cash":
            continue
        value = max(-5.0, min(5.0, float(delta)))
        requested[name] = value
        adjusted[name] = max(0.0, min(ASSET_CAPS[name], adjusted[name] + value))

    actual = {name: adjusted[name] - base[name] for name in requested}
    funding = base["cash"] + sum(-value for value in actual.values() if value < 0)
    positive = sum(value for value in actual.values() if value > 0)
    if positive > funding + 1e-9 and positive > 0:
        scale = funding / positive
        for name, value in actual.items():
            if value > 0:
                actual[name] = value * scale
                adjusted[name] = base[name] + actual[name]
    cash = 100.0 - sum(adjusted[k] for k in ASSET_KEYS if k != "cash")
    adjusted["cash"] = max(0.0, cash)
    applied = {
        name: round(value, 4)
        for name, value in actual.items()
        if abs(value) > 1e-9
    }
    return adjusted, applied, requested


def _clamp_to_range(target):
    """估值约束可能把上限压到基准之下；最终基准不得越出区间，差额由现金吸收。"""
    for name in ASSET_KEYS:
        if name == "cash":
            continue
        item = target[name]
        item["base"] = max(item["min"], min(item["max"], item["base"]))
    non_cash = sum(target[name]["base"] for name in ASSET_KEYS if name != "cash")
    cash = target["cash"]
    cash["base"] = round(max(0.0, 100.0 - non_cash), 4)
    cash["min"] = max(0.0, cash["base"] - 2)
    cash["max"] = min(100.0, cash["base"] + 2)


def build(level, horizon, percentile=None, taa=None):
    base = lookup(level, horizon)
    taa_base, taa_applied, taa_requested = apply_taa(base, taa)
    target = _range_of(taa_base)
    valuation_note = apply_valuation(target, percentile)
    _clamp_to_range(target)
    taa_effective = {}
    for name in taa_applied:
        delta = round(target[name]["base"] - base[name], 4)
        if abs(delta) > 1e-9:
            taa_effective[name] = delta
    return {
        "level": normalize_level(level),
        "horizon": normalize_horizon(horizon),
        "saa_base": base,
        "target": target,
        "valuation_note": valuation_note,
        "taa_base": taa_base,
        "taa_requested": taa_requested,
        "taa_applied": taa_applied,
        "taa_effective": taa_effective,
        "conflict_order": ["合规", "流动性", "风险预算", "估值锚点", "TAA", "SAA"],
    }


def _parse_taa(text):
    deltas = {}
    if not text:
        return deltas
    for part in text.split(","):
        if not part.strip():
            continue
        name, _, value = part.partition("=")
        deltas[name.strip()] = float(value)
    return deltas


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--level", required=True)
    p.add_argument("--horizon", required=True)
    p.add_argument("--valuation", type=float, default=None, help="权益 5 年估值分位 %%")
    p.add_argument("--taa", default=None, help='如 "equity=+3,bond=-3"')
    args = p.parse_args()
    print(json.dumps(build(args.level, args.horizon, args.valuation, _parse_taa(args.taa)),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
