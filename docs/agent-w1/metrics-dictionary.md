# 指标口径与字段字典（竞品情报系统一期）

| 项目 | 内容 |
| --- | --- |
| 文档编号 | W1-METRICS-DICT |
| 版本 | v0.1（初稿，待跨角色确认） |
| 状态 | DRAFT → 待采集/后端/前端/QA 确认 |
| 适用车型 | Tesla Model Y、Xiaomi SU7、NIO ES6、Li Auto L6、AITO M7 |
| 基线日期 | 2026-12-02 |
| 维护角色 | 需求分析（BA） |
| 上游依赖 | W0 契约 `docs/contracts.md`（本工单未随包下发，见 §13 遗留项 R-01） |
| 下游使用方 | 采集、后端、前端、QA |

> **本版关键约束**
> 1. 所有字段采用 `snake_case`；数值与单位分离存储，单位只在字段字典中定义，页面展示时统一格式化。
> 2. 缺失值一律存 `null`，展示为 `—`；**禁止**用 `0`、空字符串、`N/A`、`暂无`、`未配置` 填充缺失。
> 3. 任何一条业务数据都必须能通过 `source_ref_id` 追溯到来源 URL 与采集时间；无来源的数据不得入库。
> 4. 官方未披露的配置写 `null` 并在 `data_status` 标记为 `NOT_DISCLOSED`，**不得推测填充**。
> 5. 本环境（W1 步骤）网络策略为 `allowNetwork=false`，未执行真实采集；验收样例见 §11，采集为空的字段均显式标注 `PENDING_OFFICIAL_COLLECTION`，不提供编造数值。

## 变更记录

| 版本 | 日期 | 变更内容 | 影响面 |
| --- | --- | --- | --- |
| v0.1 | 2026-12-02 | 首版：定义主数据、价格、续航、配置、来源、对比六类口径 | 采集任务模板、后端表结构、前端对比页、QA 用例 |

---

## 1. 通用约定

### 1.1 命名与类型

| 约定项 | 规则 |
| --- | --- |
| 字段命名 | 全小写 `snake_case`，英文语义名，不使用拼音与缩写（海关/监管标准缩写除外） |
| 主键 | `<实体>_id`，字符串，前缀 `品牌_车系[_版本]`，例：`tesla_model_y`、`tesla_model_y_lr_awd_2026` |
| 枚举 | 大写下划线，例：`RWD`、`OFFICIAL_CONFIGURATOR`；枚举值只增不改，废弃用 `_DEPRECATED` 后缀并保留 6 个月 |
| 数值 | 原始值 + 独立单位字段；金额存储单位为「元」，展示按 §9 换算 |
| 布尔 | `true` / `false` / `null`（`null` 表示未披露），禁止 `0/1`、`Y/N` |
| 时间 | ISO 8601：日期 `YYYY-MM-DD`，时间戳 `YYYY-MM-DDThh:mm:ss+08:00`（统一东八区） |
| 文本长度 | `*_name` ≤ 64 字符；`*_note` ≤ 512 字符；超出截断并保留原文到来源快照 |
| 多值 | 用数组 `list<T>`，禁止用逗号拼接字符串 |
| 缺失 | `null`；页面显示 `—`；参与排序/聚合时排除，不参与均值计算 |
| 数据状态 | 每条记录必带 `data_status`：`VERIFIED` / `SINGLE_SOURCE` / `NOT_DISCLOSED` / `PENDING_OFFICIAL_COLLECTION` / `DISPUTED` |

### 1.2 必填性标记

- **M（必填）**：缺失则该记录不能入库，采集任务失败重试。
- **C（条件必填）**：满足条件时必填，否则必须为 `null` 并说明条件。
- **O（选填）**：可得则填，不得为凑字段编造。

### 1.3 单位规范

| 维度 | 存储单位 | 展示单位 | 精度 |
| --- | --- | --- | --- |
| 价格 | 元（CNY） | 万元（保留 2 位，如 `24.99 万`） | 存储整数元或 2 位小数 |
| 续航 | km | km | 整数 |
| 电池容量 | kWh | kWh | 1 位小数 |
| 能耗 | kWh/100km | kWh/100km | 1 位小数 |
| 功率 | kW | kW | 整数（充电）/ 1 位（电机） |
| 加速 | s（0–100 km/h） | s | 1 位小数 |
| 扭矩 | N·m | N·m | 整数 |
| 尺寸 | mm | mm | 整数 |

---

## 2. 数据模型总览

```
car_model 1 ── n car_version 1 ── n price_snapshot
                              ├── n range_spec
                              └── n config_spec
source_ref 1 ── n 上述任一记录（通过 source_ref_id 追溯）
```

| 实体 | 中文名 | 说明 | 粒度 |
| --- | --- | --- | --- |
| `car_model` | 车型主数据 | 品牌/车系层面的稳定属性 | 一个车系一行 |
| `car_version` | 年款/版本 | 可购买的具体版本（含年款） | 一个在售版本一行 |
| `price_snapshot` | 价格快照 | 某时点的价格，按类型分记录 | 版本 × 价格类型 × 生效时间 |
| `range_spec` | 续航规格 | 按测试标准拆分的续航记录 | 版本 × 测试标准 × 续航类型 |
| `config_spec` | 配置项 | 归一化后的配置键值 | 版本 × 配置键 |
| `source_ref` | 来源引用 | 统一来源登记，含合规字段 | 一次页面抓取/一份公告 |

> 设计理由：价格、续航、配置均会随时间与来源变化，采用「快照 + 来源」模型保留历史，支持对比页显示「数据截至」与版本差异提示，避免覆盖式更新丢失证据。

---

## 3. 车型主数据 `car_model`

| 字段名 | 中文名 | 类型 | 单位 | 枚举 / 约束 | 必填 | 来源优先级 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `model_id` | 车型 ID | string | — | 全局唯一，`^[a-z0-9_]+$` | M | 系统生成 | 主键，不随改款变化 |
| `brand_code` | 品牌代码 | enum | — | `TESLA` / `XIAOMI` / `NIO` / `LI_AUTO` / `AITO` | M | 系统维护 | 枚举随新品牌扩展 |
| `brand_name` | 品牌名称 | string | — | — | M | 官方 | 中文官方名，如「特斯拉」 |
| `series_code` | 车系代码 | string | — | 同品牌内唯一 | M | 系统维护 | 如 `model_y`、`su7`、`es6`、`l6`、`m7` |
| `series_name` | 车系名称 | string | — | — | M | 官方 | 官方中文名 |
| `body_style` | 车身形式 | enum | — | `SUV` / `SEDAN` / `MPV` / `HATCHBACK` / `CROSSOVER` / `WAGON` | M | 官方 | 以官方车型定位为准 |
| `seat_count` | 座位数 | int | 个 | 4–7 | M | 官方配置器 | 主销布局座位数；多布局见 §7 `seat_layout` |
| `energy_type` | 能源类型 | enum | — | `BEV`（纯电）/ `EREV`（增程）/ `PHEV` / `HEV` / `ICE` | M | 官方 | 决定续航口径（§6） |
| `vehicle_class` | 级别 | enum | — | `A0` / `A` / `B` / `C` / `D` / `E` / `F` + 车身形式，如 `C_SUV` | O | 官方/公告 | 缺省时按轴距与车长规则标注，并在 note 说明 |
| `length_mm` / `width_mm` / `height_mm` | 长/宽/高 | int | mm | >0 | O | 官方 | 不含后视镜，需注明口径 |
| `wheelbase_mm` | 轴距 | int | mm | >0 | O | 官方 | — |
| `price_min_cny` | 指导价下限 | decimal | 元 | ≥0 | C | 官方 | 由 `price_snapshot` 聚合，必须有 ≥1 条 `MSRP` |
| `price_max_cny` | 指导价上限 | decimal | 元 | ≥ price_min | C | 官方 | 同上 |
| `price_range_currency` | 价格币种 | enum | — | `CNY` | M | 官方 | 一期仅人民币 |
| `model_year_latest` | 最新年款 | int | 年 | ≥2020 | O | 官方 | 便于快速筛选 |
| `data_status` | 数据状态 | enum | — | 见 §1.1 | M | 系统 | — |
| `source_ref_id` | 来源引用 | string | — | 外键 `source_ref` | M | — | 主数据来源 |

**唯一性约束**：`(brand_code, series_code)` 唯一。

---

## 4. 年款/版本 `car_version`

| 字段名 | 中文名 | 类型 | 单位 | 枚举 / 约束 | 必填 | 来源优先级 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `version_id` | 版本 ID | string | — | 全局唯一 | M | 系统生成 | 建议 `<model_id>_<trim>_<model_year>` |
| `model_id` | 车型 ID | string | — | 外键 | M | — | — |
| `model_year` | 年款 | int | 年 | 2020–2030 | M | 官方 | 官方年款；无年款概念的品牌用上市年份 |
| `version_name` | 版本名称 | string | — | ≤64 字符 | M | 官方 | 必须与官方命名一致，不自创「低配/高配」 |
| `trim_code` | 版本代码 | string | — | `^[a-z0-9_]+$` | M | 系统生成 | 用于稳定 ID，如 `rwd`、`long_range_awd`、`pro`、`max` |
| `version_status` | 销售状态 | enum | — | `ON_SALE` / `UPCOMING` / `DISCONTINUED` / `UNKNOWN` | M | 官方 | 停售版本保留用于历史对比 |
| `launch_date` | 上市日期 | date | — | — | O | 官方公告 | — |
| `energy_type` | 能源类型 | enum | — | 同 `car_model.energy_type` | M | 官方 | 与车型一致，插混/增程需区分 |
| `drive_form` | 驱动形式 | enum | — | `RWD`（后驱）/ `FWD`（前驱）/ `AWD`（四驱）/ `4WD`（分时四驱，燃油车） | M | 官方配置器 | 纯电/增程用 `AWD` 表示双电机四驱 |
| `motor_layout` | 电机布局 | enum | — | `REAR` / `FRONT` / `DUAL` / `TRIPLE` / `QUAD` | O | 官方 | 与 `drive_form` 互补，不替代 |
| `power_kw` | 综合最大功率 | decimal | kW | >0 | M | 官方 | 多电机取合计功率，note 注明 |
| `torque_nm` | 综合最大扭矩 | decimal | N·m | >0 | O | 官方 | 多电机合计 |
| `zero_to_hundred_s` | 零百加速 | decimal | s | >0 | M | 官方 | 官方公布值，注明是否含起步控制/弹射 |
| `battery_kwh` | 电池容量 | decimal | kWh | >0 | M | 官方/公告 | 标称可用容量；若官方只给「kWh 版本名」按版本名 |
| `battery_type` | 电池类型 | enum | — | `LFP`（磷酸铁锂）/ `NMC`（三元锂）/ `NCA` / `OTHER` | O | 官方/公告 | 供应商不强制采集 |
| `battery_supplier` | 电池供应商 | string | — | — | O | 公告/官方 | 未披露填 `null`，不得推测 |
| `range_cltc_ev_km` | CLTC 纯电续航 | int | km | >0 | C | 官方/公告 | **BEV 必填**；EREV/PHEV 表示纯电续航 |
| `range_cltc_combined_km` | CLTC 综合续航 | int | km | >0 | C | 官方/公告 | **EREV/PHEV 必填**；BEV 必须为 `null` |
| `consumption_kwh_100km` | 综合能耗 | decimal | kWh/100km | >0 | O | 官方/公告 | 注明测试标准，默认 CLTC |
| `charge_dc_max_kw` | 最大直流快充功率 | decimal | kW | >0 | O | 官方 | 峰值功率，注明 SOC 区间 |
| `charge_dc_time_min` | 直流快充时间 | int | min | >0 | O | 官方 | 必须同时给出 SOC 区间（如 30%→80%） |
| `charge_ac_max_kw` | 最大交流慢充功率 | decimal | kW | >0 | O | 官方 | — |
| `v2l_supported` | 是否支持 V2L | bool | — | `true` / `false` / `null` | O | 官方配置器 | 对外放电 |
| `v2l_power_kw` | V2L 放电功率 | decimal | kW | >0 | C | 官方 | `v2l_supported=true` 时必填 |
| `seat_layout` | 座位布局 | enum | — | `2+3` / `2+2+2` / `2+2+3` / `2+3+2` / `2+2` | C | 官方 | 多布局车型按版本记录 |
| `adas_solution` | 智驾方案 | string | — | 官方方案名（如品牌自研方案名） | M | 官方 | 不自行归类为 L2/L3，方案名保留原文；能力等级另存 `adas_level` |
| `adas_level` | 智驾能力等级 | enum | — | `L0` / `L1` / `L2` / `L2_PLUS` / `L2_PLUS_NAV` / `L3` / `UNKNOWN` | O | 官方/法规 | 按官方宣传与法规口径，存疑填 `UNKNOWN` |
| `adas_chip` | 智驾芯片 | string | — | 官方芯片型号原文 | O | 官方 | 未披露 `null` |
| `adas_chip_count` | 智驾芯片数量 | int | 颗 | ≥1 | O | 官方 | 多芯片方案必填 |
| `adas_sensor_note` | 传感器配置摘要 | string | — | ≤512 字符 | O | 官方 | 激光雷达/摄像头/毫米波数量，原文摘要 |
| `cockpit_chip` | 座舱芯片 | string | — | 官方型号原文 | O | 官方 | 如未披露 `null` |
| `screen_setup` | 屏幕配置 | string | — | 原文摘要（尺寸/数量/形态） | O | 官方 | 保留官方表述，不归一为数值以免失真 |
| `suspension_front` | 前悬架 | enum | — | `MACPHERSON`（麦弗逊）/ `DOUBLE_WISHBONE`（双叉臂）/ `MULTI_LINK` / `AIR` / `OTHER` | O | 官方 | `AIR` 表示空气悬架，独立记录 |
| `suspension_rear` | 后悬架 | enum | — | `MULTI_LINK` / `TORSION_BEAM` / `DOUBLE_WISHBONE` / `AIR` / `OTHER` | O | 官方 | — |
| `air_suspension` | 空气悬架 | bool | — | `true` / `false` / `null` | O | 官方配置器 | 与前后悬架枚举不冲突 |
| `data_status` | 数据状态 | enum | — | 见 §1.1 | M | 系统 | — |
| `source_ref_id` | 来源引用 | string | — | 外键 | M | — | — |
| `collected_at` | 采集时间 | datetime | — | ISO 8601 | M | 系统 | 冗余存储便于查询，权威值在 `source_ref` |

**唯一性约束**：`(model_id, model_year, trim_code)` 唯一。
**版本差异说明字段**：`version_note`（string，≤512，O）用于记录年款改款差异（如电池供应商变更、配置增删），对比页跨年款时直接引用。

---

## 5. 价格口径 `price_snapshot`

| 字段名 | 中文名 | 类型 | 单位 | 枚举 / 约束 | 必填 | 来源优先级 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `price_id` | 价格记录 ID | string | — | 全局唯一 | M | 系统生成 | — |
| `version_id` | 版本 ID | string | — | 外键 | M | — | — |
| `price_type` | 价格类型 | enum | — | `MSRP`（官方指导价）/ `OPTIONED_REF`（选装后参考价）/ `DEALER_DISCOUNT`（终端优惠）/ `PROMO`（官方限时权益折后价） | M | 见优先级 | 同一版本可多条并存，**不得相互覆盖** |
| `amount_cny` | 金额 | decimal | 元 | ≥0 | M | 见优先级 | 原始金额，不做四舍五入 |
| `currency` | 币种 | enum | — | `CNY` | M | — | 一期仅人民币 |
| `tax_included` | 是否含税 | bool | — | `true` / `false` / `null` | M | 官方 | 中国终端指导价通常含增值税，需官方确认 |
| `tax_note` | 含税说明 | string | — | ≤256 字符 | C | — | `tax_included` 为 `null` 时必填说明 |
| `price_scope` | 价格适用范围 | enum | — | `NATIONAL`（全国统一）/ `REGIONAL`（区域）/ `CITY`（城市） | M | 官方 | 终端优惠通常为 `REGIONAL`/`CITY` |
| `region_code` | 区域代码 | string | — | 行政区划代码 | C | — | `price_scope≠NATIONAL` 时必填 |
| `effective_from` | 生效日期 | date | — | — | M | 官方 | 价格生效起点 |
| `effective_to` | 失效日期 | date | — | ≥ effective_from 或 `null` | O | 官方 | `null` 表示当前有效 |
| `option_package` | 选装包说明 | string | — | ≤256 字符 | C | 官方 | `OPTIONED_REF` 必填，列明选装内容 |
| `is_official` | 是否官方口径 | bool | — | — | M | — | 官方指导价/权益为 `true`，第三方终端价为 `false` |
| `data_status` | 数据状态 | enum | — | 见 §1.1 | M | 系统 | — |
| `source_ref_id` | 来源引用 | string | — | 外键 | M | — | — |
| `collected_at` | 采集时间 | datetime | — | ISO 8601 | M | 系统 | — |

**口径规则**
1. 「指导价」只认官方配置器/官网的 `MSRP`，不得把终端成交价当作指导价。
2. 「选装后参考价」= 指导价 + 官方选装包价格，必须给出选装清单。
3. 「终端优惠」仅作参考展示，默认折叠，标注区域与日期，不参与车型排名的价格排序。
4. 价格展示必须同时显示 `effective_from`（「价格截至/生效于」）；超过 90 天未更新的价格标注「数据可能过期」。
5. 同一 `version_id` 的 `MSRP` 在同一时点只能有一条有效记录（`effective_to is null`），更新采用新增记录并关闭旧记录。

---

## 6. 续航口径 `range_spec`

| 字段名 | 中文名 | 类型 | 单位 | 枚举 / 约束 | 必填 | 来源优先级 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `range_id` | 续航记录 ID | string | — | 全局唯一 | M | 系统生成 | — |
| `version_id` | 版本 ID | string | — | 外键 | M | — | — |
| `test_standard` | 测试标准 | enum | — | `CLTC` / `WLTC` / `NEDC` / `EPA` / `UNKNOWN` | M | 官方/公告 | 中国在售车型默认 `CLTC` |
| `range_type` | 续航类型 | enum | — | `EV_ONLY`（纯电续航）/ `COMBINED`（综合续航） | M | 官方/公告 | BEV 只有 `EV_ONLY`；EREV/PHEV 两者都要 |
| `range_km` | 续航里程 | int | km | >0 | M | 官方/公告 | — |
| `battery_kwh` | 对应电池容量 | decimal | kWh | >0 | M | — | 与 `car_version.battery_kwh` 一致，不一致视为冲突告警 |
| `consumption_kwh_100km` | 对应能耗 | decimal | kWh/100km | >0 | O | 官方/公告 | 与续航同源的能耗值 |
| `test_condition_note` | 测试条件说明 | string | — | ≤256 字符 | O | — | 温度/轮毂/空调等影响条件的原文 |
| `is_primary` | 是否主口径 | bool | — | — | M | — | 每个版本每个 `range_type` 仅一条 `true`，用于对比页默认展示 |
| `data_status` | 数据状态 | enum | — | 见 §1.1 | M | 系统 | — |
| `source_ref_id` | 来源引用 | string | — | 外键 | M | — | — |
| `collected_at` | 采集时间 | datetime | — | ISO 8601 | M | 系统 | — |

**口径规则**
1. 一期内所有续航**只采用 CLTC** 作为对比口径；其他标准（WLTC/EPA）仅存档，标记 `is_primary=false`，不得与 CLTC 混排。
2. 增程车型必须区分 `EV_ONLY` 与 `COMBINED`，对比页不得用综合续航直接对比纯电车型续航。
3. 电池容量与续航必须同源或可交叉验证；若官方续航对应「大电池包」，`battery_kwh` 取该电池包容量。
4. 版本差异（年款、电池供应商、轮毂尺寸）导致续航变化时，在 `test_condition_note` 与 `version_note` 同时记录，跨版本对比触发 §9 提示。

---

## 7. 配置口径 `config_spec`

采用归一化键值模型，`config_key` 为受控枚举，避免各车型字段结构不一致导致前端无法对齐。

| 字段名 | 中文名 | 类型 | 单位 | 枚举 / 约束 | 必填 | 来源优先级 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `config_id` | 配置记录 ID | string | — | 全局唯一 | M | 系统生成 | — |
| `version_id` | 版本 ID | string | — | 外键 | M | — | — |
| `config_key` | 配置键 | enum | — | 见下表 7.1 | M | — | 受控枚举，新增需评审 |
| `config_value` | 配置值 | string | 见键定义 | 由 `config_key` 决定 | M | 见优先级 | 文本/枚举/数值统一以字符串存储，按类型解析 |
| `unit` | 单位 | string | — | 由 `config_key` 决定 | C | — | 数值型配置必填 |
| `is_standard` | 是否标配 | bool | — | `true`（标配）/ `false`（选装或不可得）/ `null`（未披露） | M | 官方配置器 | 不可得与未披露必须区分 |
| `option_price_cny` | 选装价格 | decimal | 元 | ≥0 或 `null` | O | 官方配置器 | 仅选装且官方标价时填 |
| `data_status` | 数据状态 | enum | — | 见 §1.1 | M | 系统 | — |
| `source_ref_id` | 来源引用 | string | — | 外键 | M | — | — |

### 7.1 配置键与枚举（一期必采）

| `config_key` | 中文名 | 值类型 | 枚举 / 约束 | 必填性 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `drive_form` | 驱动形式 | enum | `RWD` / `FWD` / `AWD` / `4WD` | M | 与 `car_version.drive_form` 必须一致，冲突告警 |
| `zero_to_hundred_s` | 零百加速 | decimal | >0 s | M | 与 `car_version` 一致 |
| `adas_solution` | 智驾方案 | string | 官方方案名 | M | 与 `car_version` 一致 |
| `adas_chip` | 智驾芯片 | string | 官方型号原文 | O | 未披露 `null` |
| `cockpit_chip` | 座舱芯片 | string | 官方型号原文 | O | 未披露 `null` |
| `suspension_front` | 前悬架 | enum | `MACPHERSON` / `DOUBLE_WISHBONE` / `MULTI_LINK` / `AIR` / `OTHER` | O | — |
| `suspension_rear` | 后悬架 | enum | `MULTI_LINK` / `TORSION_BEAM` / `DOUBLE_WISHBONE` / `AIR` / `OTHER` | O | — |
| `air_suspension` | 空气悬架 | bool | `true` / `false` / `null` | O | — |
| `charge_dc_max_kw` | 最大快充功率 | decimal | >0 kW | O | 峰值 |
| `v2l_supported` | V2L | bool | `true` / `false` / `null` | O | — |
| `v2l_power_kw` | V2L 功率 | decimal | >0 kW | C | V2L 支持时必填 |
| `seat_layout` | 座位布局 | enum | `2+3` / `2+2+2` / `2+2+3` / `2+3+2` / `2+2` | C | 多布局车型必填 |
| `screen_setup` | 屏幕配置 | string | 官方原文摘要 | O | — |
| `hud` | HUD 抬头显示 | bool | `true` / `false` / `null` | O | — |
| `heat_pump` | 热泵空调 | bool | `true` / `false` / `null` | O | — |
| `wireless_charge` | 无线充电 | bool | `true` / `false` / `null` | O | — |
| `lidar` | 激光雷达 | bool | `true` / `false` / `null` | O | 智驾方案的关键区分项 |
| `lidar_count` | 激光雷达数量 | int | ≥1 颗 | C | 有激光雷达时必填 |

**标注词表（统一替换口语化表述）**

| 官方/口语表述 | 归一值 |
| --- | --- |
| 标配 / 全系标配 / 标准配置 | `is_standard=true` |
| 选装 / 可选装 / 加装包 | `is_standard=false`，`option_price_cny` 有价则填 |
| 不支持 / 无 / 不含 | `config_value=false`（布尔键） |
| 未公布 / 未披露 / 暂未提供 | `config_value=null`，`data_status=NOT_DISCLOSED` |
| 以实车为准 / 配置可能调整 | 不采信，标记 `DISPUTED`，回查官方配置器 |

---

## 8. 来源与合规

### 8.1 来源引用 `source_ref`

| 字段名 | 中文名 | 类型 | 单位 | 枚举 / 约束 | 必填 | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
| `source_ref_id` | 来源 ID | string | — | 全局唯一 | M | 哈希生成，便于去重 |
| `source_type` | 来源类型 | enum | — | `OFFICIAL_CONFIGURATOR` / `OFFICIAL_WEBSITE` / `OEM_PRESS_RELEASE` / `MIIT_ANNOUNCEMENT` / `TAX_EXEMPT_CATALOG` / `THIRD_PARTY_COMPLIANT` | M | 决定优先级 |
| `source_url` | 来源 URL | string | — | 完整 URL，保留查询参数中的版本标识 | M | 不得使用短链/跳转链，须记录落地页 |
| `source_title` | 页面/公告标题 | string | — | ≤256 字符 | M | — |
| `source_published_at` | 来源发布时间 | datetime | — | ISO 8601 或 `null` | O | 公告类尽量采集 |
| `collected_at` | 采集时间 | datetime | — | ISO 8601（东八区） | M | 一轮采集内每条数据独立时间戳 |
| `collector` | 采集人/任务 | string | — | 任务 ID 或工号 | M | 便于追溯 |
| `http_status` | HTTP 状态 | int | — | 200/304/403 等 | O | 失败记录保留 |
| `content_hash` | 内容哈希 | string | — | sha256 | O | 用于变更检测与去重 |
| `robots_allowed` | robots 允许 | bool | — | — | M | 采集前校验结果 |
| `is_primary` | 是否主来源 | bool | — | — | M | 每条数据一个主来源 |
| `snapshot_path` | 快照文件路径 | string | — | 相对路径 | O | 页面快照，保留 12 个月 |
| `notes` | 备注 | string | — | ≤512 字符 | O | 反爬/登录墙/人工核对说明 |

### 8.2 来源优先级（冲突时高优先级覆盖，但保留全部记录）

| 优先级 | `source_type` | 说明 | 可覆盖 |
| --- | --- | --- | --- |
| P1 | `OFFICIAL_CONFIGURATOR` | 官方配置器，逐版本配置与价格 | 全部 |
| P2 | `OFFICIAL_WEBSITE` | 官网车型页/参数页（非配置器） | P3–P6 |
| P3 | `OEM_PRESS_RELEASE` | 厂商新闻稿/官方公告 | P4–P6 |
| P4 | `MIIT_ANNOUNCEMENT` | 工信部公告/申报信息 | P5–P6 |
| P5 | `TAX_EXEMPT_CATALOG` | 免征车辆购置税目录（续航/电池） | P6 |
| P6 | `THIRD_PARTY_COMPLIANT` | 合规第三方（需授权或公开许可） | 无 |

冲突处理：同一字段不同来源不一致时，保留全部 `source_ref`，`is_primary=true` 指向最高优先级；页面展示主来源值并标注「另有来源差异」。若仅第三方有值，`data_status=SINGLE_SOURCE`，展示时加「未经官方确认」角标。

### 8.3 采集限频与合规

| 要求 | 具体规则 |
| --- | --- |
| robots.txt | 采集前逐域名校验；`Disallow` 路径不采集；`Crawl-delay` 从严执行 |
| 限频 | 单域名并发 1，请求间隔 ≥3 秒（≤20 次/分钟）；站点 robots 更严时取更严值 |
| 时段 | 仅北京时间 09:00–21:00 采集，避开大促/发布高峰 |
| 标识 | User-Agent 标明内部竞品研究用途与联系邮箱，不伪装浏览器 |
| 登录墙 | 不绕过登录、验证码、反爬；无法获取则标记 `NOT_DISCLOSED` 并记录原因 |
| 数据范围 | 仅采集公开的车型参数与价格，不采集个人信息、不抓取用户评论原文入库 |
| 存储与使用 | 快照仅内部分析使用，不对外转载全文；引用时标注来源与采集时间 |
| 变更检测 | 以 `content_hash` 判断变化，未变化不重复入库，降低请求量 |
| 合规依据 | 遵守《网络安全法》《数据安全法》《个人信息保护法》及目标站点服务条款；第三方数据须确认授权范围 |

---

## 9. 对比展示规则

### 9.1 默认对比维度（按顺序）

| 序号 | 维度 | 字段 | 展示单位 | 说明 |
| --- | --- | --- | --- | --- |
| 1 | 指导价 | `price_snapshot.MSRP.amount_cny` | 万元 | 主价格，显示生效日期 |
| 2 | CLTC 纯电续航 | `range_spec(EV_ONLY).range_km` | km | 增程车同时显示综合续航（次级） |
| 3 | 电池容量 | `car_version.battery_kwh` | kWh | — |
| 4 | 零百加速 | `car_version.zero_to_hundred_s` | s | — |
| 5 | 驱动形式 | `car_version.drive_form` | — | 枚举中文映射 |
| 6 | 最大快充功率 | `car_version.charge_dc_max_kw` | kW | 显示 SOC 区间备注 |
| 7 | 智驾方案 | `car_version.adas_solution` | — | 芯片作为副标题 |
| 8 | 座舱芯片 | `car_version.cockpit_chip` | — | — |

### 9.2 单位与格式化

- 价格：`249900` → `24.99 万`；`null` → `—`；同时展示 `¥` 符号与「指导价」标签。
- 续航/电池/功率/加速：按 §1.3 精度展示，数值与单位间加空格（`620 km`）。
- 枚举：统一中文映射表维护在前端常量，禁止硬编码在页面。
- 排序：缺失值永远排在最后；「价格从低到高」排序时缺失价格不参与，单独分组。

### 9.3 缺失值

1. 一律显示 `—`，并在悬浮提示中说明原因：`未公开` / `待采集` / `该版本不适用`。
2. 禁止以 `0`、`-`、`暂无`、`N/A` 展示。
3. 导出 CSV 时使用空单元格（不是 `0`），并提供 `data_status` 列。

### 9.4 跨版本/跨车型不可比提示

出现以下情况，对比单元格显示黄色告警角标 `!`，悬浮显示原因：

| 触发条件 | 提示文案 |
| --- | --- |
| 两版本 `model_year` 不同 | 「跨年款对比，配置可能存在差异」 |
| 续航 `test_standard` 不同 | 「测试标准不同（CLTC/WLTC），不可直接比较」 |
| 能源类型不同（BEV vs EREV）比续航 | 「纯电与增程续航口径不同，仅作参考」 |
| 价格 `effective_from` 相差 >90 天 | 「价格生效时间差异较大」 |
| `data_status=SINGLE_SOURCE` | 「该数据未经官方确认」 |
| 电池容量或供应商不同导致续航差异 | 「电池规格不同，续航差异可能来自硬件」 |

---

## 10. 验收样例规范

每条入库记录必须可通过以下「可追溯四元组」还原：`source_ref_id` + `source_url` + `collected_at` + `content_hash`。

### 10.1 示例记录结构（价格）

```json
{
  "price_id": "prc_<version_id>_msrp_<effective_from>",
  "version_id": "<version_id>",
  "price_type": "MSRP",
  "amount_cny": 249900,
  "currency": "CNY",
  "tax_included": true,
  "price_scope": "NATIONAL",
  "effective_from": "2026-01-01",
  "effective_to": null,
  "is_official": true,
  "data_status": "VERIFIED",
  "source_ref_id": "src_<hash8>",
  "collected_at": "2026-12-02T10:00:00+08:00"
}
```

> 上例中的 `249900` 仅为格式演示，不得作为真实价格入库；真实值以采集结果为准。

### 10.2 示例记录结构（续航 / 配置）

```json
{
  "range_id": "rng_<version_id>_cltc_ev",
  "version_id": "<version_id>",
  "test_standard": "CLTC",
  "range_type": "EV_ONLY",
  "range_km": 620,
  "battery_kwh": 78.4,
  "consumption_kwh_100km": 13.2,
  "is_primary": true,
  "data_status": "VERIFIED",
  "source_ref_id": "src_<hash8>",
  "collected_at": "2026-12-02T10:00:00+08:00"
}
```

```json
{
  "config_id": "cfg_<version_id>_adas_solution",
  "version_id": "<version_id>",
  "config_key": "adas_solution",
  "config_value": "<官方方案名>",
  "is_standard": true,
  "data_status": "VERIFIED",
  "source_ref_id": "src_<hash8>"
}
```

（示例数值仅演示字段类型与单位，不构成真实产品数据。）

---

## 11. 五车型版本清单与验收样例（采集状态）

### 11.1 版本清单基线

> 说明：以下为**口径基线版本族**，用于定义需要覆盖的版本范围；具体在售版本、命名与年款以采集时官方配置器为准，采集结果须回填并更新本表。基线日期 2026-12-02。

| `model_id` | 品牌/车系 | 能源 | 车身 | 版本族（口径基线） | 备注意义 |
| --- | --- | --- | --- | --- | --- |
| `tesla_model_y` | 特斯拉 Model Y | BEV | SUV | 后轮驱动版 / 长续航全轮驱动版 /（高性能全轮驱动版，若在售） | 版本名以官方配置器为准 |
| `xiaomi_su7` | 小米 SU7 | BEV | 轿车 | 标准版 / Pro / Max | 是否新增版本以官网为准 |
| `nio_es6` | 蔚来 ES6 | BEV | SUV | 75 kWh 版本 / 100 kWh 版本（BaaS 与买断分别记录价格） | 电池租用方案单独记 `PROMO`/`OPTIONED_REF` |
| `li_l6` | 理想 L6 | EREV | SUV | Pro / Max | 增程，续航需 EV_ONLY + COMBINED |
| `aito_m7` | 问界 M7 | EREV | SUV | Pro / Max / Ultra（以官网为准） | 存在 5/6 座布局，按版本记录 `seat_layout` |

**覆盖要求**：每个版本必须至少具备 1 条 `MSRP`、1 条 `range_spec(is_primary=true)`、§7.1 中全部 M 级配置键。

### 11.2 每车 1 条验收样例（骨架）

> **采集状态说明**：本工单执行环境网络策略为 `allowNetwork=false`，且任务包未下发官方页面快照或历史采集数据，因此**未执行真实采集**。以下为待采集骨架，所有业务值保持 `null`，来源与采集时间字段保持 `null`，禁止以任何推测值填充。采集阶段（W2）完成后须以真实值替换，并将 `data_status` 更新为 `VERIFIED`/`SINGLE_SOURCE`。

```json
{
  "car_version": {
    "version_id": "tesla_model_y_<trim>_<model_year>",
    "model_id": "tesla_model_y",
    "model_year": null,
    "version_name": null,
    "drive_form": null,
    "power_kw": null,
    "zero_to_hundred_s": null,
    "battery_kwh": null,
    "range_cltc_ev_km": null,
    "charge_dc_max_kw": null,
    "adas_solution": null,
    "cockpit_chip": null,
    "data_status": "PENDING_OFFICIAL_COLLECTION",
    "source_ref_id": null,
    "collected_at": null
  },
  "source_ref": {
    "source_type": "OFFICIAL_CONFIGURATOR",
    "source_url": null,
    "collected_at": null,
    "robots_allowed": null
  }
}
```

其余四款（`xiaomi_su7`、`nio_es6`、`li_l6`、`aito_m7`）骨架同上，仅 `model_id` 不同；EREV 车型（`li_l6`、`aito_m7`）额外包含 `range_cltc_combined_km` 与 `range_spec(range_type=COMBINED)`。

| 车型 | 样例骨架 | 指导价 | CLTC 续航 | 电池 | 零百 | 来源 URL | 采集时间 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Model Y | 已定义 | `null` | `null` | `null` | `null` | `null` | `null` | PENDING_OFFICIAL_COLLECTION |
| SU7 | 已定义 | `null` | `null` | `null` | `null` | `null` | `null` | PENDING_OFFICIAL_COLLECTION |
| ES6 | 已定义 | `null` | `null` | `null` | `null` | `null` | `null` | PENDING_OFFICIAL_COLLECTION |
| L6 | 已定义 | `null` | `null`（综合另记） | `null` | `null` | `null` | `null` | PENDING_OFFICIAL_COLLECTION |
| M7 | 已定义 | `null` | `null`（综合另记） | `null` | `null` | `null` | `null` | PENDING_OFFICIAL_COLLECTION |

**该子项未达成**：验收标准「至少给出每款车 1 条示例数据并标注来源与采集时间」要求在可联网环境执行真实采集后回填；本步骤仅交付口径与骨架，已作为遗留项记录（§13 R-02），需在 W2 采集步骤闭环。

---

## 12. 需求跟踪矩阵

| 需求编号 | 需求来源 | 需求描述 | 对应字段/章节 | 验收方式 | 状态 |
| --- | --- | --- | --- | --- | --- |
| RQ-01 | 范围 1 | 车型主数据完整 | §3 `car_model` 全部 M 字段 | 五车型均可建 1 条 `car_model` | 已定义 |
| RQ-02 | 范围 2 | 价格口径含类型/币种/含税/生效日期 | §5 `price_snapshot` | 每版本 ≥1 条 MSRP | 已定义 |
| RQ-03 | 范围 3 | 续航按标准与车型类型拆分 | §6 `range_spec` | BEV/EREV 主口径正确 | 已定义 |
| RQ-04 | 范围 4 | 配置枚举与必填性 | §7 配置键表 | 全部 M 配置键有值 | 已定义 |
| RQ-05 | 范围 5 | 来源可追溯与合规 | §8 `source_ref` + 限频 | 抽样 20 条可回溯 URL | 已定义 |
| RQ-06 | 范围 6 | 对比规则与缺失值展示 | §9 | 缺失显示 `—`，跨版本提示 | 已定义 |
| RQ-07 | 验收 1 | 五车型版本清单齐全 | §11.1 | 每车 ≥1 版本族并标注来源 | 基线已定义，待采集校验 |
| RQ-08 | 验收 2 | 每车 1 条示例数据 | §11.2 | 真实值 + URL + 时间 | **未达成（网络禁用）** |
| RQ-09 | 验收 3 | 跨角色确认无歧义 | 本文件 | 采集/后端/前端/QA 评论确认 | 待确认 |
| RQ-10 | 依赖 W0 | 字段命名与数据模型一致 | 全文字段名 | 与 `docs/contracts.md` 逐字段比对 | **待校验（契约未下发）** |

---

## 13. 遗留风险与待决项

| 编号 | 类型 | 描述 | 影响 | 建议处置 |
| --- | --- | --- | --- | --- |
| R-01 | 依赖缺失 | W0 契约 `docs/contracts.md` 未随任务包下发，字段命名无法逐项比对 | 后端表结构/前端字段映射可能返工 | 契约可用后执行 §12 RQ-10 比对，差异回填变更记录 |
| R-02 | 验收未达成 | 执行环境 `allowNetwork=false`，无官方快照输入，未完成每车 1 条真实示例数据 | 验收标准第 2 条不满足 | 在具备合规网络与授权采集的环境执行 W2 采集并回填；不得用推测值替代 |
| R-03 | 口径风险 | 部分配置（芯片型号、供应商、选装价）官方可能不披露 | 对比页出现较多 `—` | 按 `NOT_DISCLOSED` 标注，展示层解释原因，不用第三方值冒充官方 |
| R-04 | 版本漂移 | 年款/版本名与价格随官方调整 | 基线清单过期 | 每次采集比对 `content_hash`，变更写入 `version_note` 与变更记录 |
| R-05 | 合规风险 | 第三方站点抓取条款差异 | 数据合法性 | 仅使用官方来源或已授权第三方；限频严格执行 §8.3 |
| R-06 | 数据一致性 | `car_version` 与 `config_spec` 重复字段可能冲突 | 展示不一致 | 入库校验：两处同名字段必须相等，否则拒绝入库并告警 |

---

## 14. 附录：异常与边界处理

| 场景 | 处理规则 |
| --- | --- |
| 官方页面仅有图片版参数表 | 先 OCR 并人工双人复核，`data_status=SINGLE_SOURCE`，保留截图快照 |
| 同一版本存在多电池包 | 拆分为多个 `car_version`（以版本名区分），各自记录续航与价格 |
| 官方价格标注「补贴后」 | 存入 `PROMO`，同时尝试采集 `MSRP`；无法获取 MSRP 时 `MSRP` 为 `null` 并告警 |
| 价格只公布区间 | `car_model.price_min/max` 记录区间；版本级 `MSRP` 保持 `null` 并备注「仅公布区间」 |
| 续航标注「CLTC 工况最高 N km」 | 采集该值并 `is_primary=true`；若为特定轮毂/版本值，在 `test_condition_note` 写明 |
| 版本停产但仍在官网 | `version_status=DISCONTINUED`，保留历史价格与配置 |
| 增程车型未给纯电续航 | `range_cltc_ev_km=null`、`data_status=NOT_DISCLOSED`，综合续航照常采集 |
| 同一 URL 内容变化 | 新增 `source_ref` 与快照，旧记录 `effective_to` 关闭，不覆盖 |
