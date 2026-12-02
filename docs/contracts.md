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
