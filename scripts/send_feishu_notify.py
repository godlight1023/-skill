#!/usr/bin/env python3
"""审批结果 → 飞书通知（按单据审批人分发）

用法：
  py -3 send_feishu_notify.py --input results.jsonl              # 真发
  py -3 send_feishu_notify.py --input results.jsonl --dry-run    # 只看路由和消息内容
  py -3 send_feishu_notify.py --input results.csv --to ou_xxx    # 全部汇总给一个人

输入（JSONL 每行一笔，或 CSV 带表头）：
  {"doc_no":"202612080015","conclusion":"需复核","owner":"62399a1a",
   "amount":"128,000.00","reason":"发票金额差 7,961,238.09；缺合同附件"}
  conclusion 认 通过 / 需复核 / 驳回，其它值按「需复核」处理
  owner 用工号/系统账号（对应 notify.yaml 的 people key），也可直接给 ou_xxx

通道由 config/notify.yaml 的 channel 决定：
  lark_cli_user（默认，复用已登录的 lark-cli 用户身份）
  feishu_app（自建应用机器人，需 app_id + 环境变量 LARK_APP_SECRET）
  feishu_webhook（群机器人，只支持单人/单群，不支持按人分发）
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / "config" / "notify.yaml"
LEVELS = ("通过", "需复核", "驳回")


def load_config() -> dict:
    if not CONFIG.exists():
        sys.exit(f"[X] 没找到 {CONFIG}，先跑首次配置")
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}


def load_records(path: str) -> list[dict]:
    p = Path(path)
    if not p.exists():
        sys.exit(f"[X] 输入文件不存在：{p}")
    if p.suffix.lower() == ".csv":
        with p.open(encoding="utf-8-sig", newline="") as f:
            return [dict(r) for r in csv.DictReader(f)]
    rows = []
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    if not rows:
        sys.exit("[X] 输入是空的")
    return rows


def lark_cli_bin(cfg: dict) -> list[str]:
    raw = (cfg.get("lark_cli") or {}).get("path") or shutil.which("lark-cli") or ""
    if not raw:
        sys.exit("[X] 找不到 lark-cli，检查 notify.yaml 的 lark_cli.path")
    return [raw] if Path(raw).exists() else raw.split()


def search_open_id(name: str, cfg: dict) -> str:
    """按姓名/工号模糊查人，拿第一个 open_id；查不到返回空串。

    注意：这是 best-effort，接口有频控（code 9499）。正式跑之前请把审批人
    一次性填进 notify.yaml 的 route.people（key 用工号），别依赖运行时查名。
    """
    try:
        out = subprocess.run(
            lark_cli_bin(cfg) + ["contact", "+search-user", "--query", name, "--as", "user"],
            capture_output=True, text=True, timeout=30,
        ).stdout
        data = json.loads(out).get("data") or {}
        for key in ("users", "items"):
            for u in data.get(key) or []:
                if u.get("open_id"):
                    return u["open_id"]
    except Exception:
        pass
    return ""


def resolve(owner: str, cfg: dict, cache: dict) -> tuple[str, str]:
    """返回 (open_id, 是否兜底)"""
    route = cfg.get("route") or {}
    people = route.get("people") or {}
    default = route.get("default_open_id") or ""
    key = (owner or "").strip()

    if not key:
        return default, True
    if key.startswith("ou_"):
        return key, False
    if key in people and people[key].get("open_id"):
        return people[key]["open_id"], False
    if key in cache:
        return cache[key], not cache[key]
    found = search_open_id(key, cfg)
    cache[key] = found
    if found:
        return found, False
    if route.get("fallback_to_default", True) and default:
        return default, True
    sys.exit(f"[X] 审批人「{key}」查不到 open_id，且没配兜底收件人")


def build_message(rows: list[dict], stamped: str) -> str:
    counts = {lv: sum(1 for r in rows if norm(r) == lv) for lv in LEVELS}
    todo = [r for r in rows if norm(r) != "通过"]
    lines = [
        f"**审批结果 · {stamped} · 共 {len(rows)} 笔**",
        f"通过 {counts['通过']} ｜ 需复核 {counts['需复核']} ｜ 驳回 {counts['驳回']}",
        "",
    ]
    if todo:
        lines.append("**待你处理**")
        shown = todo[: int((cfg_policy or {}).get("max_items_in_card", 5))]
        for r in shown:
            bits = [f"`{r.get('doc_no', '-')}`", norm(r)]
            if r.get("amount"):
                bits.append(f"金额 {r['amount']}")
            if r.get("reason") or r.get("summary"):
                bits.append(str(r.get("reason") or r.get("summary")))
            lines.append("- " + " ｜ ".join(bits))
        if len(todo) > len(shown):
            lines.append(f"- …另有 {len(todo) - len(shown)} 笔异常，见结果表")
        lines.append("")
    lines.append("**下一步**：在飞书审批里点开对应单号处理；有疑问找跑批人确认。")
    return "\n".join(lines)


def norm(rec: dict) -> str:
    v = str(rec.get("conclusion") or "").strip()
    return v if v in LEVELS else "需复核"


def in_quiet_hours(spec: str, now: datetime) -> bool:
    try:
        a, b = [x.strip() for x in spec.split("-")]
        start = int(a[:2]) * 60 + int(a[3:5])
        end = int(b[:2]) * 60 + int(b[3:5])
    except Exception:
        return False
    cur = now.hour * 60 + now.minute
    return start <= cur < end if start <= end else (cur >= start or cur < end)


def send_via_lark_cli(open_id: str, text: str, cfg: dict) -> tuple[bool, str]:
    cmd = lark_cli_bin(cfg) + ["im", "+messages-send", "--user-id", open_id,
                               "--markdown", text, "--as", "user"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    try:
        j = json.loads(r.stdout)
    except Exception:
        return False, (r.stdout or r.stderr).strip()[:200]
    if j.get("ok"):
        return True, (j.get("data") or {}).get("message_id", "")
    return False, json.dumps(j.get("error") or j, ensure_ascii=False)[:200]


def send_via_app(open_id: str, text: str, cfg: dict) -> tuple[bool, str]:
    import requests
    app = cfg.get("feishu_app") or {}
    app_id = app.get("app_id") or ""
    secret = os.environ.get(app.get("secret_env") or "LARK_APP_SECRET", "")
    if not app_id or not secret:
        return False, "缺 app_id 或环境变量 LARK_APP_SECRET"
    domain = (app.get("domain") or "https://open.feishu.cn").rstrip("/")
    tok = requests.post(f"{domain}/open-apis/auth/v3/tenant_access_token/internal",
                        json={"app_id": app_id, "app_secret": secret}, timeout=15).json()
    if tok.get("code") != 0:
        return False, f"换 token 失败 code={tok.get('code')} {tok.get('msg')}"
    card = {"config": {"wide_screen_mode": True},
            "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": text}}]}
    resp = requests.post(
        f"{domain}/open-apis/im/v1/messages", params={"receive_id_type": "open_id"},
        headers={"Authorization": f"Bearer {tok['tenant_access_token']}"},
        json={"receive_id": open_id, "msg_type": "interactive",
              "content": json.dumps(card, ensure_ascii=False)}, timeout=15).json()
    if resp.get("code") == 0:
        return True, (resp.get("data") or {}).get("message_id", "")
    return False, f"code={resp.get('code')} {resp.get('msg')}"


def send_via_webhook(text: str, cfg: dict) -> tuple[bool, str]:
    import requests
    hook = os.environ.get((cfg.get("feishu_webhook") or {}).get("url_env") or "LARK_WEBHOOK_URL", "")
    if not hook:
        return False, "缺环境变量 LARK_WEBHOOK_URL"
    resp = requests.post(hook, json={"msg_type": "text", "content": {"text": text}}, timeout=15).json()
    return (resp.get("code", 0) == 0 or resp.get("StatusCode") == 0), json.dumps(resp, ensure_ascii=False)[:200]


cfg_policy: dict = {}


def main() -> None:
    global cfg_policy
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="结果文件：JSONL 或 CSV")
    ap.add_argument("--to", help="强制全部发给某个 open_id（忽略 owner）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    cfg_policy = cfg.get("policy") or {}
    if not cfg.get("enabled", False):
        sys.exit("[!] notify.yaml 里 enabled: false，通知未开启")
    channel = cfg.get("channel") or "none"
    if channel == "none":
        sys.exit("[!] channel: none —— 当前配置为不发送")

    rows = load_records(args.input)
    stamped = datetime.now().strftime("%m-%d %H:%M")
    only_on = cfg_policy.get("only_on", "always")
    if only_on == "has_exception" and all(norm(r) == "通过" for r in rows):
        print("[skip] only_on=has_exception，本批全部通过，不发消息")
        return
    if only_on == "all_pass" and any(norm(r) != "通过" for r in rows):
        print("[skip] only_on=all_pass，本批有异常，不发消息")
        return

    merge = bool(cfg_policy.get("merge_per_person", True))
    merged: list[tuple[str, list[dict]]] = []
    cache: dict = {}
    fallbacks: set[str] = set()
    index: dict[str, int] = {}
    for r in rows:
        open_id = args.to
        if not open_id:
            open_id, is_fallback = resolve(r.get("owner", ""), cfg, cache)
            if is_fallback:
                fallbacks.add(str(r.get("owner") or "(空)"))
        if merge and open_id in index:
            merged[index[open_id]][1].append(r)
        else:
            index[open_id] = len(merged)
            merged.append((open_id, [r]))

    quiet = in_quiet_hours(cfg_policy.get("quiet_hours", ""), datetime.now())
    print(f"通道 {channel} ｜ 收件人 {len(merged)} 人 ｜ 共 {len(rows)} 笔"
          + (" ｜ 静默时段，只落文件" if quiet else ""))

    outbox = HERE.parent / "logs"
    outbox.mkdir(exist_ok=True)
    (outbox / f"notify-{datetime.now():%Y%m%d-%H%M%S}.json").write_text(
        json.dumps({"to": {k: len(v) for k, v in merged}, "records": rows},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    for open_id, items in merged:
        text = build_message(items, stamped)
        if args.dry_run:
            print(f"\n--- {open_id}（{len(items)} 笔）---\n{text}")
            continue
        if quiet:
            print(f"[hold] {open_id}：静默时段，已落文件待发")
            continue
        if channel == "lark_cli_user":
            ok, info = send_via_lark_cli(open_id, text, cfg)
        elif channel == "feishu_app":
            ok, info = send_via_app(open_id, text, cfg)
        elif channel == "feishu_webhook":
            ok, info = send_via_webhook(text, cfg)
        else:
            sys.exit(f"[X] 未知通道：{channel}")
        print(f"[{'OK' if ok else 'X'}] {open_id}：{info}")
        if not ok:
            sys.exit(3)

    if fallbacks:
        print(f"[!] 未匹配到审批人、已兜底发给跑批人：{', '.join(sorted(fallbacks))}")


if __name__ == "__main__":
    main()