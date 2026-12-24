#!/usr/bin/env python3
"""金额差额校验（硬规则用，确定性计算，不靠心算）。

用法：
  python check_amounts.py items.csv [--tol 0.01]

items.csv 需包含列：doc_no, apply_amount, invoice_total
输出：每笔的差额与是否命中「金额对不上」。
"""
import argparse
import csv
import sys
from decimal import Decimal, InvalidOperation


def to_dec(v):
    try:
        return Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, AttributeError):
        return None


def main(path, tol="0.01"):
    tol = Decimal(tol)
    rows, bad = [], 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            doc = (r.get("doc_no") or "").strip()
            a = to_dec(r.get("apply_amount"))
            b = to_dec(r.get("invoice_total"))
            if a is None or b is None:
                rows.append((doc, None, "字段缺失/无法解析 → 需人工看"))
                bad += 1
                continue
            diff = a - b
            flag = "命中 R-01 金额对不上" if abs(diff) > tol else "金额一致"
            if abs(diff) > tol:
                bad += 1
            rows.append((doc, f"{diff:,.2f}", flag))
    for doc, diff, flag in rows:
        print(f"{doc}\t{diff or '-'}\t{flag}")
    print(f"合计 {len(rows)} 笔，需复核 {bad} 笔")
    return 0 if bad == 0 else 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("csv_path")
    p.add_argument("--tol", default="0.01")
    args = p.parse_args()
    sys.exit(main(args.csv_path, args.tol))