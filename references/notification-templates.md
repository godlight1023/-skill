# 通知模板与消息格式

## 三段式

1. **结果摘要**：共 N 笔 — 通过 X / 需复核 Y / 驳回 Z
2. **异常明细**：列出最关键几笔 + 异常原因 + 金额差
3. **下一步**：点哪里处理 / 找谁确认 / 截止时间

## 飞书群机器人卡片（示例）

```json
{
  "msg_type": "interactive",
  "card": {
    "config": {"wide_screen_mode": true},
    "header": {"title": {"tag": "plain_text", "content": "审批结果 · 08:05 跑批完成"}, "template": "blue"},
    "elements": [
      {"tag": "div", "text": {"tag": "lark_md", "content": "**通过** 7 笔 ｜ **需复核** 2 笔 ｜ **驳回** 1 笔\n异常：202612080015 金额差 -7,961,238.09"}},
      {"tag": "action", "actions": [{"tag": "button", "text": {"tag": "plain_text", "content": "去处理"}, "type": "primary", "url": "https://你的系统/审批列表"}]}
    ]
  }
}
```

## 注意

- 群机器人限流 100 次/分钟、5 次/秒，避开整点；请求体 ≤ 20 KB。
- 卡片按钮只能跳链接，不能回调写回系统。
- 群机器人没有已读回执，留痕里只记「已发送」。