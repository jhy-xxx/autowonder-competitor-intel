# 采集受阻说明（W1 验收项 2）

## 结论

W1 交付《指标口径与字段字典》已完成，但验收标准「至少给出每款车 1 条示例数据并标注来源与采集时间」**未能在本步骤闭环**。原因如下，且未以任何推测值替代真实数据。

## 环境证据

| 检查项 | 实测结果 | 证据来源 |
| --- | --- | --- |
| 网络访问策略 | `{"allowCommit":false,"allowPush":false,"allowNetwork":false}` | `package/policy.json` |
| 代码仓库 | `{"repos":[]}`，无任何可读仓库 | `package/repos.json` |
| 输入产物 | `artifacts/input/` 为空，无官方页面快照或历史采集数据 | `find artifacts/input -type f` 无输出 |
| 已加载能力 | 仅 `autowonder`、`github` MCP，无浏览器或采集类 skill | 运行时 Capabilities 声明 |
| 工作区 | 空目录，无 `docs/contracts.md` | `ls workspace` |

## 影响范围

1. 无法访问五款车型官方配置器，无法产出带 `source_url` 与 `collected_at` 的真实示例记录。
2. 无法将 §11.2 骨架回填为 `VERIFIED` 数据。
3. 版本清单仅能给出「口径基线版本族」，无法校验当前在售版本命名与年款。

## 已采取的替代措施

1. 在交付文档 §11 提供每车一条**结构完整的待采集骨架**，业务值统一为 `null`，`data_status=PENDING_OFFICIAL_COLLECTION`，避免编造数据。
2. 在 §8 完整定义来源优先级、`source_url`/`collected_at`/`source_type` 必填规则、限频与 robots 合规要求，采集环境具备条件后可直接执行。
3. 在 §13 R-02 登记该验收缺口，并同步至需求跟踪矩阵 RQ-08（状态：未达成）。

## 复核与闭环建议

- 在允许合规网络访问、具备官方页面访问授权的 W2 采集环境中执行：
  1. 逐版本访问官方配置器，按 §8.3 限频采集；
  2. 回填 §11.2 五条样例，更新 `data_status`；
  3. 重新运行 `evidence/validate_dict.py` 的样例校验扩展项；
  4. 将采集结果作为 W1 验收补充证据提交。
- 若业务方接受「口径文档先评审、示例数据随后补」的分批验收方式，需在工单中明确该决定。

> 本文档仅记录环境限制与处置，不含任何凭证或可执行凭据。
