# 飞书通知配置（首次调用时引导 + 自检）

## 一、先分清两件事

- **app_id / app_secret 不等于「已绑定机器人」**。它们只是凭证。要真正发出消息，还必须有：应用已创建 → 已添加「机器人」能力 → 已开 `im:message:send_as_bot` → 已发布并通过管理员审批 → 可用范围包含收件人。
- **建应用、勾可用范围、管理员审批这三步只能人在后台操作**，没有接口可代做。Agent 的职责是：指引 + 自检 + 把成功配置落盘，不要承诺「一键绑定」。

## 二、两条通道怎么选

| 通道 | 适用 | 配置成本 | 限制 |
|---|---|---|---|
| **群机器人 webhook** | 往固定群推结果；试运行首选 | 5 分钟，零审核 | 一个 webhook 只绑一个群；无已读回执；按钮不能回调 |
| **应用机器人（自建应用）** | 按人发私信、多人分发、要 @ 到人 | 建应用 + 管理员审批，当天到 1–3 天 | 需维护 open_id 映射；有频率限制 |

多人（张三、李四各自收自己的）**只能走应用机器人**；不想建应用就先「一人一个专属群 + 一个 webhook」。

## 三、问什么（第一轮只问 2 个，都要给「跳过」）

```
第 1 问：审完的结果要不要发到飞书？（要 / 不要 / 先只出文件）
第 2 问：规则文件有了吗？（有 → 要路径；没有 → 我按资料帮你起草）
```

按答案分支：

- 第 1 问答「要」→ 追问一次：**发给谁？**（只发跑批的人 / 按单里的审批人分发给多人）
  - 只发一个人 → 推荐群机器人（最快）
  - 分发给多人 → 走应用机器人，需要 open_id 映射表
- 第 1 问答「不要 / 先出文件」→ 记 `channel: none`，不再追问，留痕照做。
- 第 2 问答「没有」→ 走 `references/rules-template.yaml` 起草，逐条请人确认（不要一次抛 10 条）。

**不要问「这次是试运行还是正式跑」**——由数据判定，见 SKILL.md「模式判定」。

## 四、向导硬约束

1. **最多 3 轮**，超过客户就烦了；每轮最多 3 个问题。
2. 每个问题都能跳过，跳过按默认值走（默认：不发通知、只出文件）。
3. 不要一次把 5 步自检流程讲给客户听，只在他选了「要发飞书」时逐步引导。
4. **永远不要在对话里让用户贴明文 secret**；引导填到环境变量或本地文件，Skill 只读变量名。
5. 已经配好的项不要再问：先读 `config/notify.yaml` 和 `config/state.json`，只补缺的那一项。

## 五、应用机器人自检五步（脚本：`scripts/check_feishu.py`）

```
① 换 tenant_access_token
   失败 → app_id/secret 错，或应用被停用/删除
② 查机器人能力 GET /open-apis/bot/v3/info
   失败 → 去「添加应用能力 → 机器人」启用
③ 试发（可发给自己）
   code 99991672 → 缺权限，去开 im:message:send_as_bot
   code 230013    → 可用范围没包含该用户，或应用未发布/未过审
   code 230001    → open_id 不对（用 user_id 当了 open_id）
   code 99991663  → token 过期，重新换
④ 发布状态：报 230013 且权限齐全，八成是「版本未发布」或「管理员未审批」
⑤ 全过 → 写 config，记 state.notify_checked = true
```

一次性跑完：

```bash
python scripts/check_feishu.py --app-id cli_xxx --to ou_xxx --send-test
```

群机器人只验一条：

```bash
python scripts/check_feishu.py --webhook https://open.feishu.cn/open-apis/bot/v2/hook/xxx --send-test
```

脚本会把 secret 打码，成功返回 `[OK]`，失败给出「下一步该点哪里」。

## 六、open_id 怎么来

```http
POST https://open.feishu.cn/open-apis/contact/v3/users/batch_get_id?user_id_type=open_id
Authorization: Bearer <tenant_access_token>
{"emails":["zhangsan@corp.com","lisi@corp.com"]}
```

需要权限 `contact:user.id:readonly`。拿不到就从通讯录导出，或让对方在开发者后台调试台自查。

映射表用**工号/系统账号**做 key，不要用中文姓名（重名、空格不一致会查不到）：

```yaml
people:
  zhangsan: {name: 张三, open_id: ou_xxx}
  lisi:     {name: 李四, open_id: ou_yyy}
```

## 七、消息发错了怎么办

- 结果里必须有 `owner`（审批人），**按 owner 查表分发**，不要默认发给「发起人」。
- 两人共用一台电脑/一个账号时，「谁发起的」不可靠 → 必须用单据里的审批人字段，或跑前明确指定这批算谁的。
- 单据上没有审批人字段 → **不要按单拆分群发**，汇总成一份发给跑批的人，让他自己分。宁可少发，不能错发。

## 八、安全与频率

- webhook 地址、app_secret 等同于密码：存环境变量或本地配置，不进代码仓、不发群。
- 群机器人限流 100 次/分钟、5 次/秒，避开整点；批量结果合并成一条卡片。
- 应用机器人同样有频控，批量分发时按人合并，一人一天一条为宜。
- 只开 `im:message:send_as_bot` 最小权限，别开读聊天记录。