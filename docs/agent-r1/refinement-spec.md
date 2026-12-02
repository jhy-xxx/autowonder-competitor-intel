# R1 二期改进口径与交互规范

- 文档版本：v1.0
- 编制日期：2026-12-02
- 来源工单：R1 | 需求：二期改进口径与交互规范（workitem 10018）
- 适用对象：前端、后端、采集适配器、测试
- 文档状态：**预警级别与阈值默认值为建议值，待用户确认（见 §9）**；其余口径可直接用于并行开发

---

## 1. 范围、术语与非目标

### 1.1 范围

| 编号 | 需求组 | 本文档章节 |
| --- | --- | --- |
| R1-1 | 车型详情与数据追溯 | §3 |
| R1-2 | 趋势图增强 | §4 |
| R1-3 | 预警中心 | §5 |
| R1-4 | 阈值配置 | §6 |
| R1-5 | 车型库扩展 | §7 |
| R1-6 | 日报归档与导出 | §8 |

### 1.2 术语

| 术语 | 定义 |
| --- | --- |
| 快照（snapshot） | 某车型某版本在某一采集时刻的参数集合，含来源 URL 与采集时间 |
| 字段级可追溯 | 每个展示字段都能给出 `source_url` + `collected_at`，且能定位到具体字段出处 |
| 页面级来源 | 仅在快照级别保存来源 URL 与采集时间，同快照内所有字段共享该来源（降级形态） |
| 在售版本 | `status = on_sale` 的版本记录，价格区间仅由其计算 |
| 业务日期 | 以 Asia/Shanghai 时区的自然日，格式 `YYYY-MM-DD` |
| 时间戳 | ISO 8601 带时区偏移，例如 `2026-12-02T10:30:00+08:00` |

### 1.3 非目标

不做车型删除、权限体系、外部 IM 推送、批量修改历史数据。本文档不定义认证与鉴权实现。

### 1.4 数据与实现依赖说明

本次 dispatch 未绑定代码仓库（任务包 `repos.json` 为空），无法核对 `backend/app.py`、`static` 或 `frontend/` 的实际结构与既有字段名。本文档中的接口路径、字段名为**建议契约**，落地时按仓库实际命名映射；语义与状态规则不得变更。

若现有快照仅保存整页来源、未保存字段级出处，按 §3.4 降级为页面级来源并在 UI 标注，不阻塞交付。

---

## 2. 字段字典补充

### 2.1 车型表 `model` 新增/变更字段

| 字段 | 类型 | 必填 | 默认 | 说明 | 校验 |
| --- | --- | --- | --- | --- | --- |
| `slug` | string | 是 | — | 车型唯一标识，URL 安全 | `^[a-z0-9]+(-[a-z0-9]+)*$`，长度 2–64，全局唯一 |
| `brand` | string | 是 | — | 品牌 | 1–64 字符，去首尾空格后非空 |
| `model_name` | string | 是 | — | 车型名 | 1–128 字符 |
| `energy_type` | enum | 是 | — | 能源类型 | 仅允许 `BEV`（纯电）、`EREV`（增程），大写存储 |
| `price_min` | integer | 否（派生） | null | 价格区间下限（元） | 只读，由在售版本计算 |
| `price_max` | integer | 否（派生） | null | 价格区间上限（元） | 只读，由在售版本计算 |
| `status` | enum | 是 | `active` | 车型状态 | `active` / `inactive`，本期不做删除 |
| `created_at` | timestamp | 是 | now | 创建时间 | 服务端生成 |
| `updated_at` | timestamp | 是 | now | 更新时间 | 服务端生成 |

**价格区间计算规则**

1. 取该车型所有 `status = on_sale` 的版本指导价 `guide_price`。
2. `price_min = min(guide_price)`，`price_max = max(guide_price)`，单位元，整数。
3. 无在售版本时两者均为 `null`，列表接口返回 `price_range` 为 `null`，前端显示“暂无在售版本”。
4. 在售版本新增、改价、下架时同步重算；不回溯已生成的日报（日报保留生成时点的数值）。

### 2.2 版本表 `model_version`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | integer | 是 | 主键 |
| `model_id` | integer | 是 | 外键 → `model.id` |
| `version_name` | string | 是 | 版本名，同车型内唯一 |
| `guide_price` | integer | 是 | 指导价，元，> 0 |
| `status` | enum | 是 | `on_sale` / `off_sale` |

### 2.3 快照与字段溯源

#### 2.3.1 快照表 `snapshot`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | integer | 是 | 主键 |
| `model_id` | integer | 是 | 外键 → `model.id` |
| `version_id` | integer | 否 | 外键 → `model_version.id` |
| `collected_at` | timestamp | 是 | 采集时间，带时区偏移 |
| `source_url` | string | 是 | 页面级来源 URL，http/https，≤ 2048 |
| `source_type` | enum | 是 | `crawler` / `manual` |
| `raw_payload` | object | 否 | 原始采集结果（JSON） |
| `provenance_level` | enum | 是 | `field` / `page`，见 §3.4 |

#### 2.3.2 字段溯源表 `field_provenance`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `snapshot_id` | integer | 是 | 外键 → `snapshot.id` |
| `field_key` | string | 是 | 参数字段键，如 `cltc_range` |
| `source_url` | string | 是 | 该字段的原始出处 URL |
| `collected_at` | timestamp | 是 | 该字段的采集时间 |
| `raw_value` | string | 否 | 页面原始文本，用于核对 |

唯一约束：`(snapshot_id, field_key)`。

### 2.4 预警表 `alert`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | integer | 是 | 主键 |
| `model_id` | integer | 是 | 关联车型 |
| `version_id` | integer | 否 | 关联版本 |
| `type` | enum | 是 | `price` / `range` / `config` |
| `level` | enum | 是 | `info` / `warning` / `critical` |
| `status` | enum | 是 | `unread` / `read` / `ignored` |
| `old_value` | string | 否 | 变更前值（数值型存数值字符串） |
| `new_value` | string | 否 | 变更后值 |
| `change_amount` | number | 否 | 绝对变化额；价格单位为元，续航单位为 km |
| `change_rate` | number | 否 | 相对变化率，百分比数值，保留 2 位小数，可为负 |
| `trigger_reason` | enum | 是 | `absolute` / `percent` / `both`，记录触发来源 |
| `trigger_threshold` | object | 是 | 触发时生效的阈值快照 `{absolute_threshold, percent_threshold}` |
| `detected_at` | timestamp | 是 | 扫描发现时间 |
| `read_at` | timestamp | 否 | 首次转 read 时间 |
| `ignored_at` | timestamp | 否 | 转 ignored 时间 |
| `created_at` | timestamp | 是 | 记录创建时间 |

索引：`(status, detected_at desc)`、`(model_id, detected_at desc)`、`(type, detected_at desc)`。

### 2.5 阈值配置表 `alert_threshold`

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | integer | 是 | — | 主键，本期单行配置 |
| `absolute_threshold` | integer | 是 | 1000 | 绝对值阈值，单位元，> 0 |
| `percent_threshold` | number | 是 | 1 | 百分比阈值，单位 %，> 0 且 ≤ 100，最多 2 位小数 |
| `enabled` | boolean | 是 | true | 是否启用预警扫描 |
| `updated_at` | timestamp | 是 | now | 修改时间，作为新扫描的生效边界 |
| `updated_by` | string | 否 | null | 修改人标识 |

### 2.6 日报归档表 `daily_report`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | integer | 是 | 主键 |
| `report_date` | date | 是 | 业务日期，**唯一** |
| `generated_at` | timestamp | 是 | 生成时间 |
| `row_count` | integer | 是 | 数据行数（不含表头） |
| `content_sha256` | string | 是 | CSV 字节内容校验和 |
| `file_path` | string | 是 | 归档文件路径 |

---

## 3. R1-1 车型详情与数据追溯

### 3.1 信息架构

详情页自上而下为：车型头图与核心信息 → 参数分组 → 采集历史时间线 → 数据来源说明。

参数分组固定为六组，顺序不可变：

| 分组键 | 中文名 | 示例字段 |
| --- | --- | --- |
| `price` | 价格 | 指导价、价格区间、在售状态 |
| `range` | 续航与三电基础 | CLTC 续航、电池容量、能耗 |
| `powertrain` | 三电 | 电机功率、电机扭矩、驱动形式、充电功率 |
| `performance` | 性能 | 0–100 km/h 加速、最高车速 |
| `adas` | 智驾 | 智驾方案、芯片、算力、传感器数量 |
| `cabin` | 座舱 | 座舱芯片、屏幕尺寸、音响 |

### 3.2 字段展示规则

| 场景 | 规则 |
| --- | --- |
| 有值且有字段级来源 | 字段旁展示来源图标，悬浮/点击显示 `source_url`、`collected_at` |
| 有值但仅页面级来源 | 展示来源图标并标注“页面级来源”，指向快照的 `source_url` |
| 值为空 | 显示“暂无数据”，不显示来源图标 |
| 多版本同名字段 | 按版本分组展示，默认展开最新在售版本 |

“可追溯”的判定标准：字段展示处能获取到非空 `source_url` 与 `collected_at`。缺失任一即视为不可追溯，UI 不展示来源入口。

### 3.3 采集历史时间线

- 按 `collected_at` 倒序，分页展示，每页默认 20 条，最大 100 条。
- 每条展示：采集时间、来源类型（采集/手动）、来源链接、本次变更字段数。
- 点击一条进入该快照的字段对比视图（新增、修改、未变）。
- 时间线只读，不支持删除或编辑。

### 3.4 溯源降级规则

1. 采集器支持字段级出处时，`provenance_level = field`，写入 `field_provenance`。
2. 仅能保存整页来源时，`provenance_level = page`，所有字段共用快照的 `source_url` 与 `collected_at`。
3. 同一快照不得混用：存在任一字段级记录即视为 `field`，其余字段回退到页面级来源并在接口中标记 `provenance_level` 为该字段实际级别。
4. 详情页必须展示来源级别文案，不得把页面级来源伪装成字段级来源。

### 3.5 交互流程

```mermaid
flowchart TD
  A[进入车型详情] --> B[加载车型基本信息]
  B --> C[加载最新在售版本参数分组]
  C --> D{字段有值?}
  D -- 否 --> E[显示 暂无数据]
  D -- 是 --> F{来源级别}
  F -- field --> G[展示字段级来源链接与采集时间]
  F -- page --> H[标注 页面级来源 并链接到快照来源]
  C --> I[加载采集时间线 第一页]
  I --> J{查看更多?}
  J -- 是 --> K[按游标加载下一页]
  J -- 否 --> L[结束]
```

### 3.6 接口契约（建议）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/models/{slug}` | 车型基本信息、价格区间、能源类型 |
| GET | `/api/models/{slug}/detail?version_id=` | 六组参数，每字段附 `source_url`、`collected_at`、`provenance_level` |
| GET | `/api/models/{slug}/snapshots?page=1&pageSize=20` | 采集时间线，按 `collected_at` 倒序 |

`GET /api/models/{slug}/detail` 响应示例：

```json
{
  "model": {"slug": "gac-e8", "model_name": "传祺 E8", "energy_type": "EREV",
            "price_min": 239800, "price_max": 269800},
  "version": {"id": 12, "version_name": "2026款 2.0L 智电尊享版", "guide_price": 239800},
  "groups": [
    {"key": "range", "name": "续航与三电基础", "fields": [
      {"key": "cltc_range", "label": "CLTC 续航", "value": 150, "unit": "km",
       "source_url": "https://example.com/models/gac-e8", "collected_at": "2026-12-02T10:30:00+08:00",
       "provenance_level": "page"}
    ]}
  ]
}
```

错误码：`404 MODEL_NOT_FOUND`、`400 INVALID_VERSION`。

---

## 4. R1-2 趋势图增强

### 4.1 展示规则

| 项 | 规则 |
| --- | --- |
| 时间窗 | 仅允许 `7` / `30` / `90` 天，默认 `30` |
| 指标 | `price`（指导价，元）、`range`（CLTC 续航，km） |
| 单/双指标 | 单指标单轴；双指标且单位不同必须双轴，左轴价格、右轴续航 |
| 坐标轴 | 必须有刻度线与轴标签，轴标签含单位（元 / km） |
| 数据点标注 | 每个点显示数值；点数 > 20 时仅标注首末点与极值点，悬浮显示完整数值 |
| 数据不足 | 时间窗内有效快照 < 2 时，展示占位文案“数据不足，等待更多采集”，不渲染折线 |
| 0 点 | 同一占位文案 |
| 日期缺口 | 不做插值、不补零；折线在缺失日期处断开或按实际采集点连线，图例注明“按实际采集点连线” |
| 多版本 | 默认取最新在售版本；可切换版本，切换后重新拉取 |

“伪趋势”禁止项：单点 extrapolate、用 0 填充缺失日、把不同版本数据拼成一条序列。

### 4.2 交互流程

```mermaid
flowchart TD
  A[进入趋势图] --> B[默认 30 天 价格指标]
  B --> C[请求趋势数据]
  C --> D{有效点数}
  D -- 小于 2 --> E[显示 数据不足 占位]
  D -- 大于等于 2 --> F{指标数量}
  F -- 单指标 --> G[单轴折线 带刻度与单位]
  F -- 双指标 --> H[双轴折线 左价格 右续航]
  G --> I[点选 7/30/90 或切换指标]
  H --> I
  I --> C
```

### 4.3 接口契约（建议）

`GET /api/models/{slug}/trend?window=30&metrics=price,range&version_id=12`

| 参数 | 必填 | 校验 |
| --- | --- | --- |
| `window` | 否 | 枚举 7/30/90，默认 30 |
| `metrics` | 否 | 逗号分隔，子集 `{price,range}`，默认 `price`，去重 |
| `version_id` | 否 | 整数，缺省取最新在售版本 |

响应：

```json
{
  "window": 30,
  "from": "2026-11-03",
  "to": "2026-12-02",
  "series": [
    {"metric": "price", "unit": "元",
     "points": [{"date": "2026-11-20", "value": 241800}, {"date": "2026-12-02", "value": 239800}],
     "insufficient": false}
  ]
}
```

- 有效点 < 2 时对应 `series[].insufficient = true`，`points` 仍返回原始点（可为 0 或 1 个）。
- 日期为业务日期，同一业务日期多次采集取当日最后一次采集值。

错误码：`400 INVALID_WINDOW`、`400 INVALID_METRIC`、`404 MODEL_NOT_FOUND`。

---

## 5. R1-3 预警中心

### 5.1 状态机

状态集合：`unread`、`read`、`ignored`。

```mermaid
stateDiagram-v2
  [*] --> unread: 扫描命中阈值
  unread --> read: 用户查看/标记已读
  unread --> ignored: 用户忽略
  read --> unread: 标记未读
  read --> ignored: 忽略
  ignored --> unread: 恢复
  ignored --> read: 标记已读
```

**状态转移矩阵**

| 当前 \ 目标 | unread | read | ignored |
| --- | --- | --- | --- |
| unread | — | 允许 | 允许 |
| read | 允许 | — | 允许 |
| ignored | 允许 | 允许 | — |

说明：
- 题面明确 `unread → read / ignored` 与 `read → unread`。
- `read → ignored`、`ignored → unread / read` 为满足“误操作可恢复”的补充规则，**待用户确认**（§9-Q1）；未确认前按本矩阵实现，便于闭环。
- 状态相同即幂等，返回 200 且不重复写时间戳。

### 5.2 计数与列表

| 规则 | 定义 |
| --- | --- |
| 未读计数 | `status = unread` 的记录数；`read` 与 `ignored` 均不计入 |
| 默认列表 | 按 `detected_at` 倒序，默认返回全部状态，可按状态/类型筛选 |
| 历史保留 | 永久保留，不自动清理；分页读取 |
| 分页 | `page` 从 1 开始，`pageSize` 默认 20、最大 100；返回 `total` |
| 空态 | 无记录时展示“暂无预警” |

### 5.3 级别规则（建议值，待确认）

以价格变化为例，设变化幅度 `|change_rate|`（%）：

| 幅度 | 级别 |
| --- | --- |
| `< 2%` | `info` |
| `2% ≤ 幅度 ≤ 5%` | `warning` |
| `> 5%` | `critical` |

边界约定：2% 归入 warning，5% 归入 warning，严格大于 5% 才是 critical。

绝对额触发：
- 触发条件为“幅度达百分比阈值 **或** 绝对额达绝对阈值”（§6）。
- 仅由绝对额触发且幅度 `< 2%` 时，级别定为 `warning`（避免金额显著但级别过低），`trigger_reason = absolute`。
- 同时满足两项时 `trigger_reason = both`，级别取幅度档。

类型枚举：`price`（价格）、`range`（续航）、`config`（配置）。`config` 类变更不适用幅度分档，固定 `info`，除非后续单独定义（本期不扩展）。

### 5.4 交互流程

```mermaid
flowchart TD
  A[进入预警中心] --> B[加载未读计数与列表]
  B --> C{用户操作}
  C -- 点击查看 --> D[标记 read 并展示详情]
  C -- 忽略 --> E[标记 ignored 并从未读计数移除]
  C -- 标记未读 --> F[标记 unread 并计入未读]
  D --> G{恢复未读?}
  G -- 是 --> F
  G -- 否 --> H[保持 read]
  E --> I{恢复?}
  I -- 是 --> F
  I -- 否 --> H2[保持 ignored]
  D --> J[分页加载更早历史]
```

### 5.5 接口契约（建议）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/alerts?status=&type=&page=1&pageSize=20` | 列表，含分页 |
| GET | `/api/alerts/unread-count` | 未读计数 |
| PATCH | `/api/alerts/{id}/status` | 变更状态，body `{"status":"read"}` |

列表响应示例：

```json
{
  "total": 42,
  "page": 1,
  "pageSize": 20,
  "items": [
    {"id": 1001, "model_name": "传祺 E8", "version_name": "2026款 智电尊享版",
     "type": "price", "level": "warning", "status": "unread",
     "old_value": "241800", "new_value": "239800",
     "change_amount": -2000, "change_rate": -0.83,
     "trigger_reason": "absolute",
     "detected_at": "2026-12-02T10:35:00+08:00"}
  ]
}
```

状态变更响应：`200 {"id":1001,"status":"read","read_at":"..."}`。

错误码：`404 ALERT_NOT_FOUND`、`400 INVALID_STATUS`、`400 INVALID_TRANSITION`、`400 INVALID_PAGINATION`。

---

## 6. R1-4 阈值配置

### 6.1 配置规则

| 项 | 规则 |
| --- | --- |
| 双阈值 | `absolute_threshold`（元）与 `percent_threshold`（%）同时生效，**满足任一即触发** |
| 默认值 | 1000 元 / 1%（**建议值，待用户确认**） |
| 启用开关 | `enabled = false` 时停止新的扫描，已有预警不受影响 |
| 生效范围 | 修改只影响 `detected_at > updated_at` 的新扫描，不回溯修改历史预警 |
| 阈值快照 | 每条预警保存触发时的 `trigger_threshold`，保证历史可解释 |
| 校验 | 绝对额为正整数；百分比 > 0 且 ≤ 100，最多 2 位小数；非法值 422 |

### 6.2 计算与边界

- 变化幅度 = `|new - old| / old × 100`，`old = 0` 时幅度按 100% 处理并标记 `change_rate = 100.00`。
- 价格变化绝对额 = `|new - old|`，单位元。
- 触发判定：`change_rate >= percent_threshold OR change_amount >= absolute_threshold`。
- 幅度恰等于阈值视为触发（`>=`）。
- 阈值修改后，进行中的扫描以扫描开始时刻读取的配置为准，不中途切换。

### 6.3 接口契约（建议）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/alert-thresholds` | 当前配置与 `updated_at` |
| PUT | `/api/alert-thresholds` | 更新配置，返回新配置与生效说明 |

请求示例：

```json
{"absolute_threshold": 1500, "percent_threshold": 1.5, "enabled": true}
```

响应示例：

```json
{"absolute_threshold": 1500, "percent_threshold": 1.5, "enabled": true,
 "updated_at": "2026-12-02T11:00:00+08:00",
 "effective_note": "仅对 2026-12-02T11:00:00+08:00 之后开始的扫描生效，历史预警不变"}
```

错误码：`400 INVALID_THRESHOLD`、`422 VALIDATION_FAILED`。

---

## 7. R1-5 车型库扩展

### 7.1 字段与枚举

- `energy_type`：`BEV`（纯电）、`EREV`（增程），必填，大写；接口层同时接受大小写输入并归一化为大写，其他值 422。
- `price_min` / `price_max`：只读派生字段，规则见 §2.1；不接收客户端写入，出现即忽略或 400。

### 7.2 筛选与排序

| 参数 | 取值 | 说明 |
| --- | --- | --- |
| `energy_type` | `BEV` / `EREV` | 多值逗号分隔可扩展，本期单选 |
| `sort` | `default` | 品牌升序 + 车型名升序（默认） |
| `sort` | `price_asc` | `price_min` 升序，null 排最后 |
| `sort` | `price_desc` | `price_max` 降序，null 排最后 |
| `sort` | `range_desc` | 最新在售版本 CLTC 续航降序，null 排最后 |
| 分页 | `page`、`pageSize` | 默认 20，最大 100 |

排序稳定性：主排序键相同按 `slug` 升序兜底，保证分页稳定。

### 7.3 新增车型

必填：`slug`、`brand`、`model_name`、`energy_type`。
校验：
- `slug` 唯一，重复返回 `409 SLUG_CONFLICT`。
- `slug` 格式非法返回 `422`。
- 缺失必填返回 `422`，`details` 列出字段。
- 新增成功返回 201 与车型对象，`price_min/price_max` 为 null（尚无在售版本）。

**“新增车型暂不自动采集”**：新增后不注册采集任务，不自动产生快照。需后续注册采集适配器；本期仅支持手动录入快照。

### 7.4 手动录入快照

`POST /api/models/{slug}/snapshots`，body 含 `collected_at`、`source_url`、`version_id`（可选）、参数字段。`source_type` 固定为 `manual`，`provenance_level` 默认为 `page`。录入成功后触发一次该车型的价格/续航对比扫描（阈值判定同 §6）。

### 7.5 接口契约（建议）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/models?energy_type=&sort=default&page=1&pageSize=20` | 列表、筛选、排序 |
| POST | `/api/models` | 新增车型 |
| POST | `/api/models/{slug}/snapshots` | 手动录入快照 |

列表项示例：

```json
{"slug": "gac-e8", "brand": "广汽传祺", "model_name": "传祺 E8",
 "energy_type": "EREV", "price_min": 239800, "price_max": 269800,
 "latest_range_km": 150, "on_sale_version_count": 3}
```

错误码：`409 SLUG_CONFLICT`、`422 VALIDATION_FAILED`、`404 MODEL_NOT_FOUND`。

---

## 8. R1-6 日报归档与导出

### 8.1 归档规则

- 按业务日期唯一归档：`daily_report.report_date` 唯一。
- 同一日期重复生成视为幂等更新：覆盖原归档记录与文件，返回 200，不产生重复记录。
- 归档内容为当日全部车型×版本的最新快照汇总；无数据时生成仅含表头的 CSV，`row_count = 0`。
- 已归档日报不随源数据变化回溯；重新生成是显式操作。

### 8.2 CSV 字段表

| 顺序 | 列名 | 中文 | 类型 | 格式与空值 |
| --- | --- | --- | --- | --- |
| 1 | `date` | 日期 | date | `YYYY-MM-DD`；必填 |
| 2 | `model` | 车型 | string | 展示名；必填 |
| 3 | `version` | 版本 | string | 版本名；空值写空字符串 |
| 4 | `guide_price` | 指导价 | integer | 元，无千分位；未知写空 |
| 5 | `change_amount` | 涨跌额 | integer | 元，带正负号；首次采集写 `0` |
| 6 | `change_rate` | 涨跌幅 | number | 百分比数值，2 位小数，带正负号，不含 `%`；首次采集写 `0.00` |
| 7 | `cltc_range` | CLTC 续航 | integer | km；未知写空 |
| 8 | `battery_capacity` | 电池容量 | number | kWh，1 位小数；未知写空 |
| 9 | `data_completeness` | 数据完整性 | integer | 0–100 整数百分比；无字段缺失为 100 |
| 10 | `source_url` | 来源 URL | string | http/https；未知写空 |

### 8.3 编码与转义

| 项 | 规则 |
| --- | --- |
| 编码 | UTF-8 **带 BOM**（文件前三字节 `EF BB BF`） |
| 换行 | `CRLF`（`\r\n`），最后一行也以换行结束 |
| 分隔符 | 逗号 `,` |
| 转义 | 字段含逗号、双引号、CR/LF 时整体用双引号包裹；字段内双引号写为两个双引号 |
| 表头 | 第一行为列名，固定英文 snake_case |
| 数值 | 不使用千分位；不使用货币符号 |
| URL 编码 | URL 原样输出，不做额外编码，按 §8.3 转义规则处理 |

### 8.4 一行示例

CSV 原始文本（首行为表头，文件含 BOM）：

```csv
date,model,version,guide_price,change_amount,change_rate,cltc_range,battery_capacity,data_completeness,source_url
2026-12-02,"传祺 E8, 智电版",2026款 2.0L 智电尊享版,239800,-2000,-0.83,150,25.6,100,https://example.com/models/gac-e8
```

说明：示例中车型名含逗号，已按规则用双引号包裹；实际示例文件见 `evidence/daily-report-sample.csv`（含 BOM，可直接用 Excel 打开验证）。

### 8.5 接口契约（建议）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/reports/daily/archive` | body `{"date":"2026-12-02"}`，幂等生成/更新归档 |
| GET | `/api/reports/daily?date=2026-12-02&format=csv` | 下载 CSV，`Content-Type: text/csv; charset=utf-8`，`Content-Disposition: attachment` |
| GET | `/api/reports/daily` | 归档列表，按日期倒序分页 |

未归档日期请求下载时：先按当日数据即时生成并归档，再返回文件；或返回 404 提示先归档。**本规范采用前者**，保证下载可用。

错误码：`400 INVALID_DATE`（非 `YYYY-MM-DD`）、`404 MODEL_NOT_FOUND`（不适用）、`422 VALIDATION_FAILED`。

---

## 9. 待用户确认项

以下取值已按建议值写入规范并可用于开发，确认结果如不同，仅需调整配置与级别映射，不影响接口结构。

| 编号 | 待确认内容 | 当前建议值 | 影响面 |
| --- | --- | --- | --- |
| Q1 | `read → ignored`、`ignored → unread/read` 是否允许 | 允许，便于误操作恢复 | §5.1 状态机、前端按钮 |
| Q2 | 预警级别边界 | `<2%` info，`2%–5%` warning，`>5%` critical；2% 与 5% 归 warning | §5.3 |
| Q3 | 绝对额单独触发时的级别 | 定为 warning | §5.3、§6.2 |
| Q4 | 双阈值默认值 | 1000 元 / 1%，启用 | §6.1 |
| Q5 | `config` 类预警级别 | 固定 info | §5.3 |

> 由于本次执行未启用人工提问通道，以上项目未取得用户回复，文档标注为“待确认”。收到工单评论答复后按答复修订，不影响其余章节并行开发。

---

## 10. 验收样例

### 10.1 详情页溯源

- **Given** 车型 `gac-e8` 最新快照仅有页面级来源
- **When** 打开详情页查看 CLTC 续航
- **Then** 字段显示 150 km，来源入口标注“页面级来源”，链接到快照 `source_url`，并显示采集时间

- **Given** 某字段无值和来源
- **When** 打开详情页
- **Then** 显示“暂无数据”，无来源图标

### 10.2 趋势图

- **Given** 30 天窗口内仅 1 条快照
- **When** 打开趋势图
- **Then** 显示“数据不足，等待更多采集”，不绘制折线

- **Given** 30 天窗口内有 5 条快照，选择价格+续航
- **When** 图表渲染
- **Then** 双轴显示，左轴元、右轴 km，均有刻度，数据点有数值标注

### 10.3 预警状态机

- **Given** 一条 unread 预警
- **When** 用户点击查看
- **Then** 状态变 read，未读计数减 1

- **Given** 一条 read 预警
- **When** 用户点击“标记未读”
- **Then** 状态变 unread，未读计数加 1

- **Given** 一条 unread 预警
- **When** 用户忽略
- **Then** 状态变 ignored，未在未读计数内，列表中仍可见（筛选 ignored）

### 10.4 阈值

- **Given** 阈值 1000 元 / 1%，价格从 241800 降至 239800
- **When** 扫描执行
- **Then** 绝对额 2000 ≥ 1000，触发预警，`trigger_reason = absolute`，级别 warning（幅度 0.83% < 2%）

- **Given** 阈值修改为 1500 元 / 1.5%
- **When** 查看历史预警
- **Then** 历史预警的 `trigger_threshold` 保持原值，不回溯

### 10.5 新增车型

- **Given** 已存在 slug `gac-e8`
- **When** 再次提交 slug `gac-e8`
- **Then** 返回 409 `SLUG_CONFLICT`，不创建记录

- **Given** `energy_type = PHEV`
- **When** 提交新增
- **Then** 返回 422，提示仅支持 BEV/EREV

### 10.6 CSV

- **Given** 已生成 2026-12-02 日报
- **When** 用十六进制查看文件头
- **Then** 前三字节为 `EF BB BF`

- **Given** 车型名含逗号
- **When** 导出 CSV
- **Then** 该字段被双引号包裹，用表格软件打开列数正确

---

## 11. 需求跟踪矩阵

| 需求 | 关键口径/字段 | 接口 | 验收样例 | 状态 |
| --- | --- | --- | --- | --- |
| R1-1 详情与追溯 | 六组参数、`source_url`、`collected_at`、`provenance_level` | §3.6 | §10.1 | 已定义 |
| R1-2 趋势图 | `window` 7/30/90、`metrics` price/range、双轴、占位 | §4.3 | §10.2 | 已定义 |
| R1-3 预警中心 | `unread/read/ignored`、级别、类型、分页 | §5.5 | §10.3 | 状态机待 Q1 确认 |
| R1-4 阈值 | 双阈值任一触发、默认 1000/1%、不回溯 | §6.3 | §10.4 | 默认值待 Q4 确认 |
| R1-5 车型库 | `energy_type`、`price_min/max`、排序、slug 唯一 | §7.5 | §10.5 | 已定义 |
| R1-6 日报导出 | 日期唯一、10 列、UTF-8 BOM、转义 | §8.5 | §10.6 | 已定义 |
| 非目标 | 删除、权限、IM 推送、批量改历史 | — | — | 明确不做 |

---

## 12. 遗留风险

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 未绑定仓库，接口路径为建议契约 | 与现有 `backend/app.py` 命名可能不一致 | 落地时做一次路径映射评审，仅改路由不改语义 |
| 现有快照可能只有整页来源 | 字段级溯源无法立即满足 | 按 §3.4 降级为页面级来源并显式标注 |
| 阈值级别与状态恢复规则未获用户回复 | 可能与预期不符 | 按 §9 建议值实现，配置化，便于调整 |
| 历史无 W1 文档可对照 | 字段命名可能与 W1 既有口径不一致 | 以后端实际模型为准做对齐，本文档作为语义基准 |
