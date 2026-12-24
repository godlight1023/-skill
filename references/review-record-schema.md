# 留痕记录：字段与示例

每笔一行 JSONL，输出为 `review-YYYYMMDD.jsonl`，只追加不修改；每日封存算一次哈希。

## 字段

| 字段 | 说明 |
|---|---|
| `run_id` | 本次跑批唯一 ID（如 20261218-0805） |
| `ts` | 时间 ISO8601 |
| `doc_no` | 单据号 |
| `trigger` | 触发方式：manual / scheduled |
| `operator` | 发起人 |
| `input_snapshot` | 附件清单 + 每个附件的 sha256（不存原文） |
| `rule_version` | rules.yaml 的 version 与哈希 |
| `agent_verdict` | 通过 / 需复核 / 驳回 |
| `hit_rules` | 命中的规则 ID 列表 |
| `evidence` | 依据摘要（字段值 / 原文摘录，脱敏） |
| `human_decision` | 人最终决定：通过 / 改判驳回 / 空（待确认） |
| `human_by` | 拍板人 |
| `human_at` | 拍板时间 |
| `override_reason` | 改判理由（有改判时必填） |
| `action` | 实际动作：仅建议未执行 / 回写成功（回执号） |
| `notified` | 通知渠道、收件人、时间 |

## 示例

```json
{"run_id":"20261218-0805","ts":"2026-12-18T08:05:12+08:00","doc_no":"202612080015","trigger":"scheduled","operator":"system","input_snapshot":{"files":[{"name":"付款申请.pdf","sha256":"ab12…"},{"name":"发票.pdf","sha256":"cd34…"}]},"rule_version":"v3:9f2a","agent_verdict":"需复核","hit_rules":["R-01","R-02"],"evidence":"申请 10,548,761.90；发票合计 2,587,523.81；差额 -7,961,238.09","human_decision":"","human_by":"","human_at":"","override_reason":"","action":"仅建议未执行","notified":"飞书群-财务审批｜08:05｜成功"}
```

## 选装

- 现场演示：导出一份 CSV/Excel 台账 + 一页 HTML 审计页给客户当场翻。
- 防篡改：只读存档 + 追加写 + 每日封存哈希，三样即可。