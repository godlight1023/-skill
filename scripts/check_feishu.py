#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""飞书通知自检：验证凭证、机器人能力、权限与可发送性，并给出「下一步点哪里」。

用法：
  # 应用机器人（自建应用）
  python check_feishu.py --app-id cli_xxx --to ou_xxx --send-test
  python check_feishu.py --app-id cli_xxx --list-scope-info   # 只验证到机器人能力

  # 群机器人 webhook
  python check_feishu.py --webhook https://open.feishu.cn/open-apis/bot/v2/hook/xxx --send-test

凭证来源（按优先级）：命令行参数 > 环境变量
  LARK_APP_ID / LARK_APP_SECRET / LARK_TEST_OPEN_ID
脚本只读不写配置；secret 全程打码，不打印到输出。
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

BASE = "https://open.feishu.cn/open-apis"

HINT = {
    "99991663": "tenant_access_token 无效或过期，重新换一次（检查 app_id/secret 是否同一应用）",
    "99991661": "缺少 tenant_access_token，或 Authorization 头格式不对（应为 Bearer <token>）",
    "99991672": "应用缺权限：去「权限管理」开通 im:message:send_as_bot 后重新发布版本",
    "230013": "收件人不在应用可用范围内，或应用未发布/未过审：去「版本管理与发布」确认已发布，管理员后台确认已审批，并把该用户加入可用范围",
    "230002": "机器人不在该会话中（群场景）：把机器人拉进群",
    "230001": "receive_id 不合法：确认传的是 open_id（ou_ 开头），不是 user_id / email",
    "230006": "机器人被停用：去「添加应用能力 → 机器人」重新启用",
    "19001": "webhook 地址不完整或参数丢失",
    "19021": "群机器人开了签名校验：需要同时提供 secret，或关掉签名校验",
    "19024": "webhook key 不存在：机器人被删了或地址抄错",
    "9499": "触发限流（100 次/分钟、5 次/秒），降低频率后重试",
}


def mask(v, keep=4):
    if not v:
        return "(empty)"
    if len(v) <= keep * 2:
        return v[:2] + "***"
    return v[:keep] + "***" + v[-2:]


def post_json(url, payload, headers=None, timeout=15):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        try:
            return json.loads(body)
        except Exception:
            return {"code": e.code, "msg": body[:300]}


def get_json(url, headers=None, timeout=15):
    req = urllib.request.Request(url, method="GET")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        try:
            return json.loads(body)
        except Exception:
            return {"code": e.code, "msg": body[:300]}


def explain(resp):
    code = str(resp.get("code", ""))
    msg = resp.get("msg") or resp.get("message") or ""
    tip = HINT.get(code)
    if not tip:
        for k, v in HINT.items():
            if k and k in msg:
                tip = v
                break
    return code, msg, tip


def step(n, title, ok, detail="", tip=""):
    flag = "OK  " if ok else "FAIL"
    print(f"[{flag}] {n}. {title}")
    if detail:
        print(f"        {detail}")
    if not ok and tip:
        print(f"        → 下一步：{tip}")
    return ok


def check_webhook(url, send_test):
    print("通道：群机器人 webhook")
    m = re.search(r"/hook/([A-Za-z0-9\-]+)", url or "")
    step(1, "webhook 格式", bool(m), f"key={mask(m.group(1)) if m else '(none)'}",
         "地址应形如 https://open.feishu.cn/open-apis/bot/v2/hook/<key>")
    if not m:
        return 1
    if not send_test:
        print("[SKIP] 2. 试发（未加 --send-test）")
        return 0
    resp = post_json(url, {"msg_type": "text",
                           "content": {"text": "【自检】审批助手通知通道已连通，可忽略本条。"}})
    code = str(resp.get("code", resp.get("StatusCode", 0)))
    ok = code == "0"
    c, msg, tip = explain(resp)
    step(2, "试发一条测试消息", ok, f"code={c} msg={msg}", tip)
    if ok:
        print("\n[OK] 群机器人可用：把 channel 设为 feishu_webhook 并记录群名。")
    return 0 if ok else 1


def check_app(app_id, app_secret, to, send_test):
    print(f"通道：应用机器人  app_id={mask(app_id)}  secret={mask(app_secret)}")
    if not app_id or not app_secret:
        step(1, "凭证", False, "缺 app_id 或 app_secret",
             "去开发者后台 → 凭证与基础信息取 App ID / App Secret，填到环境变量 LARK_APP_ID / LARK_APP_SECRET")
        return 1

    resp = post_json(f"{BASE}/auth/v3/tenant_access_token/internal",
                     {"app_id": app_id, "app_secret": app_secret})
    token = resp.get("tenant_access_token")
    ok1 = bool(token) and str(resp.get("code", 0)) == "0"
    c, msg, tip = explain(resp)
    step(1, "换 tenant_access_token", ok1, f"code={c} msg={msg}",
         tip or "app_id/secret 不对，或应用已停用")
    if not ok1:
        return 1

    h = {"Authorization": f"Bearer {token}"}
    info = get_json(f"{BASE}/bot/v3/info", h)
    bot = info.get("bot") or {}
    ok2 = str(info.get("code", 0)) == "0" and bool(bot)
    c, msg, tip = explain(info)
    step(2, "机器人能力", ok2,
         f"app_name={bot.get('app_name')} activate_status={bot.get('activate_status')}",
         tip or "去「添加应用能力」启用机器人")
    if not ok2:
        return 1

    if not send_test:
        print("[SKIP] 3. 试发（未加 --send-test）")
        print("\n[OK] 凭证与机器人能力正常；加 --send-test --to ou_xxx 验证能否送达。")
        return 0

    if not to:
        to = os.environ.get("LARK_TEST_OPEN_ID", "")
    if not to:
        step(3, "试发", False, "未指定收件人", "加 --to ou_xxx（或设 LARK_TEST_OPEN_ID）")
        return 1

    card = {
        "config": {"wide_screen_mode": True},
        "header": {"title": {"tag": "plain_text", "content": "【自检】审批助手已连通"}, "template": "green"},
        "elements": [{"tag": "div", "text": {"tag": "lark_md",
                     "content": "这是一条配置自检消息，收到即表示通知通道可用，可忽略。"}}],
    }
    send = post_json(f"{BASE}/im/v1/messages?receive_id_type=open_id",
                     {"receive_id": to, "msg_type": "interactive",
                      "content": json.dumps(card, ensure_ascii=False)}, h)
    ok3 = str(send.get("code", 0)) == "0"
    c, msg, tip = explain(send)
    step(3, f"试发到 {mask(to)}", ok3, f"code={c} msg={msg}", tip)
    if ok3:
        print("\n[OK] 应用机器人可用：把 channel 设为 feishu_app，记录 people 映射。")
    return 0 if ok3 else 1


def main():
    p = argparse.ArgumentParser(description="飞书通知自检")
    p.add_argument("--app-id", default=os.environ.get("LARK_APP_ID", ""))
    p.add_argument("--app-secret", default=os.environ.get("LARK_APP_SECRET", ""))
    p.add_argument("--to", default="", help="测试收件人 open_id（ou_ 开头）")
    p.add_argument("--webhook", default="", help="群机器人 webhook 地址")
    p.add_argument("--send-test", action="store_true", help="真的发一条测试消息")
    p.add_argument("--list-scope-info", action="store_true", help="只验证凭证与机器人能力")
    a = p.parse_args()

    if a.webhook:
        return check_webhook(a.webhook, a.send_test)
    if a.app_id or a.app_secret:
        return check_app(a.app_id, a.app_secret, a.to, a.send_test and not a.list_scope_info)
    p.print_help()
    print("\n需要至少提供 --webhook 或 --app-id/--app-secret")
    return 1


if __name__ == "__main__":
    sys.exit(main())