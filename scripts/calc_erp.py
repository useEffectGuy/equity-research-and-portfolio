#!/usr/bin/env python3
"""ERP 计算：ERP = 盈利收益率 - 10Y 国债收益率。国债收益率缺失时不输出数值。"""
import argparse
import json


def calc(pe, bond_yield):
    if pe is None or pe <= 0:
        return {"earnings_yield_pct": None, "erp_pct": None,
                "note": "PE 无效（<=0 或缺失），不计算"}
    ey = 1.0 / pe * 100
    if bond_yield is None:
        return {"earnings_yield_pct": round(ey, 2), "erp_pct": None,
                "note": "缺少 10Y 国债收益率（FTShare 无该接口），ERP 未计算"}
    return {"earnings_yield_pct": round(ey, 2), "erp_pct": round(ey - bond_yield, 2),
            "note": "使用用户提供的国债收益率，口径为当日 10Y"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pe", type=float, required=True)
    p.add_argument("--bond-yield", type=float, default=None, help="10Y 国债收益率，单位 %")
    args = p.parse_args()
    print(json.dumps(calc(args.pe, args.bond_yield), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
