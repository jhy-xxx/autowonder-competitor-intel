# API 契约（v1）

Base: `http://127.0.0.1:8788`

| Method | Path | 说明 | 响应 |
|---|---|---|---|
| GET | `/healthz` | 健康检查 | `{status:"ok",db:"..."}` |
| GET | `/api/vehicles` | 车型列表 | `{total, list:[Vehicle]}` |
| GET | `/api/vehicles/{slug}` | 车型详情 | `Vehicle` / 404 |
| GET | `/api/compare?slugs=a,b` | 对比（1–5） | `{list:[Vehicle]}` |
| GET | `/api/trends?slug=&days=30` | 价格/续航趋势 | `{slug,days,points:[{captured_at,price_cny,range_km}]}` |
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
Alert { id, vehicle_slug, type(price|range|config), severity(high|medium), message, old_value, new_value, created_at }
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
