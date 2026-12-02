# API 契约（v1）

Base: `http://127.0.0.1:8788`

| Method | Path | 说明 | 响应 |
|---|---|---|---|
| GET | `/healthz` | 健康检查 | `{status:"ok",db:"..."}` |
| GET | `/api/vehicles` | 车型列表 | `{total, list:[Vehicle]}` |
| GET | `/api/vehicles/{slug}` | 车型详情 | `Vehicle` / 404 |
| GET | `/api/compare?slugs=a,b` | 对比（1–5） | `{list:[Vehicle]}` |
| GET | `/api/trends?slug=&days=30` | 价格/续航趋势 | `{slug,days,points:[{captured_at,value}]}` |
| POST | `/api/snapshots` | 录入快照 | `{ok,captured_at}` |
| GET | `/api/alerts?limit=50` | 预警列表 | `{list:[Alert]}` |
| POST | `/api/alerts/scan` | 扫描预警 | `{created:[message]}` |
| GET | `/api/reports/daily` | 最新日报（无则即时摘要） | `DailyReport` |
| POST | `/api/reports/scan` | 生成并落库日报 | `{ok,report_date,summary}` |
| GET | `/` | 看板页面 | HTML |

## 数据结构

```json
Vehicle {
  slug, name, brand, price_cny, range_km, range_ext_km,
  length_mm, width_mm, height_mm, battery_kwh, seats,
  highlights, source_url, updated_at
}
Alert { id, vehicle_slug, type(price|range), severity(high|medium), message, old_value, new_value, created_at }
DailyReport { report_date, summary, created_at }
```

## 预警规则

- 价格：最近两次快照变动 ≥1% 触发，≥5% 为 high。
- 续航：CLTC 数值变化触发 medium。
- 当日去重（同车型/同类型/同新值）。
- 首日无基线不告警。

## v1.1 新增接口

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/vehicles?energy=&price_min=&price_max=&sort=&q=` | 筛选/排序/搜索 |
| POST/PUT/DELETE | `/api/vehicles`、`/api/vehicles/{slug}` | 车型新增/编辑/下架（DELETE 为软下架） |
| GET | `/api/vehicles/{slug}/history` | 采集历史（含来源与 fixture 标记） |
| GET | `/api/trends?slug=&days=7\|30\|90&metric=price\|range` | 多粒度/多指标趋势 |
| PATCH | `/api/alerts/{id}` | `{"status":"new\|read\|ignored"}` |
| GET | `/api/settings/alert-rules` / PUT 同名 | 阈值规则 |
| GET | `/api/reports/history` | 简报历史 |
| GET | `/api/reports/export.csv` | 简报导出（UTF-8） |

## v1.2 每日工作台

| 方法及路径 | 参数与返回 |
|---|---|
| GET `/api/briefing` | `day` 可选 ISO 日期，默认本地今天。返回 day、changes（当日按绝对变幅降序的前五条价格预警，含 vehicle_name、delta_pct）、unread（全库当前未读数）、through_id（当前最大未读 ID）。未来或无效日期返回 422。 |
| POST `/api/alerts/read-all` | JSON 整数 through_id ≥ 0。只处理该 ID 及之前的未读记录，返回 updated 条数。负数、缺字段返回 422。 |
| GET `/api/reports/weekly` | 可选 end，默认本地今天，返回可独立保存的 UTF-8 HTML。覆盖 end 及之前六个自然日的快照和预警，未来日期、无效日期或无法覆盖七天时返回 422。 |

车型 q 同时搜索名称、品牌、亮点、车型来源。倒置价格区间返回 422。
快照历史新增可空 origin。fixture=1 为样例，manual 为手工录入，page_price 为网页提价且续航沿用已有值，其余历史记录保留原有标记，可信度待核。
独立生成日报始终重新计算在跟车型和累计预警。扫描忽略已下架车型及最新样例快照。
矩阵 CSV 由浏览器导出，使用当前列顺序与差异筛选，缺失值留空。

## v1.3 采集与站内提醒

| 方法与路径 | 契约 |
|---|---|
| GET `/api/collect/runs?limit=30` | 返回 list 与 health。limit 1–200。每行含批次、车型、在线标志、起止时间、耗时、状态、错误和字段证据。health 覆盖所有在跟车型。未有成功记录和超过 48 小时均标记 stale。 |
| POST `/api/collect/{slug}/retry` | 同步发起单车采集并返回结果。未知来源或下架返回 404。已执行的采集以 success、failed 或 skipped 表示业务结果。 |
| GET / PUT `/api/subscription` | 本机共享一份设置。vehicles 是关注的 slug 数组，空数组不命中。min_severity 为 medium/high，frequency 为 immediate/daily，webhook_url 可空。非法配置返回 422。 |
| GET `/api/subscription/feed?limit=30` | 按车型与最低级别筛选，排除忽略和下架。即时返回预警明细；每日返回按发现日、车型统计的最近七个完整自然日摘要，当天发现的预警次日可见。 |
| POST `/api/snapshots` | 可选 ISO effective_at；带时区输入换算北京时间，无时区按本地业务时间。默认 captured_at。 |
| GET `/api/vehicles/{slug}/history` | 新增 effective_at、evidence。parsed 表示该字段有来源 URL、采集时间、解析器、版本和值；carried 表示沿用上次值。历史缺证据返回空对象。 |

晨榜及周报按生效日归集。旧预警取 created_at，旧快照取原有 captured_at。
Webhook 仅保存 HTTP(S) 地址。本版本无发送逻辑。未来可在预警提交后由独立投递任务消费订阅命中项，以预警 ID 或摘要日期作为幂等键，记录投递结果并按失败原因重试。
