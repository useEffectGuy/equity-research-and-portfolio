#!/usr/bin/env python3
"""SAA 查表 + 估值分位约束 + TAA 偏离。用法：

    python saa_taa.py --level R3 --horizon 长期 --valuation 15 --taa "equity=+3,bond=-3"

输出目标权重区间；TAA 单类偏离 <= ±5pp，硬约束：单类 <= 80%、商品 <= 5%。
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
            target["equity"]["max"] = max(target["equity"]["min"], target["equity"]["max"] - 5)
            target["equity"]["min"] = max(0.0, target["equity"]["min"] - 2)
            note = "估值高位：权益上限 -5pp、下限 -2pp"
        elif 80 <= p <= 90:
            note = "估值偏高，不调整，报告需标注"
        else:
            note = "估值中性，不调整"
    return note


def apply_taa(base, deltas):
    """TAA 单类偏离 <= ±5pp；现金吸收差额，保证合计 100%。"""
    adjusted = dict(base)
    applied = {}
    for name, delta in (deltas or {}).items():
        if name not in ASSET_KEYS or name == "cash":
            continue
        value = max(-5.0, min(5.0, float(delta)))
        adjusted[name] = max(0.0, min(ASSET_CAPS[name], adjusted[name] + value))
        applied[name] = value
    cash = 100.0 - sum(adjusted[k] for k in ASSET_KEYS if k != "cash")
    adjusted["cash"] = max(0.0, cash)
    return adjusted, applied


def build(level, horizon, percentile=None, taa=None):
    base = lookup(level, horizon)
    target = _range_of(base)
    valuation_note = apply_valuation(target, percentile)
    taa_base, taa_applied = apply_taa(base, taa)
    return {
        "level": normalize_level(level),
        "horizon": normalize_horizon(horizon),
        "saa_base": base,
        "target": target,
        "valuation_note": valuation_note,
        "taa_base": taa_base,
        "taa_applied": taa_applied,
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
