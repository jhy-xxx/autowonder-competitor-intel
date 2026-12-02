# 汽车竞品情报系统（Competitor Intel）

面向汽车竞品研究的轻量情报平台：采集公开数据 → 结构化存储 → 对比看板 → 价格/配置变动预警 → 每日简报。

## 功能

- **车型库**：Model Y、SU7、ES6、L6、M7 五款车型（价格、CLTC 续航、尺寸、电池、亮点、来源）。
- **对比看板**：2–5 款车型多选对比，最优值高亮。
- **趋势**：近 30 天价格快照折线。
- **预警**：价格变动 ≥1%（≥5% 为高优）、CLTC 续航变化；首日仅建基线不告警。
- **日报**：车型/价格区间/续航/预警汇总，可落库。
- **采集**：`collector.py` 支持在线抓取（限频 1 req/s、UA 标识、失败回退基准值）与离线 fixture。

### v1.1 新增
- 车型详情抽屉 + 采集历史与来源追溯（`/api/vehicles/{slug}/history`）。
- 趋势支持 7/30/90 天与价格/续航指标切换、坐标轴与数值。
- 预警中心：未读/已读/忽略、状态/类型/级别筛选、阈值规则可配置。
- 车型库：新增/编辑/下架、价格区间与能源筛选排序。
- 日报历史与 CSV 导出（UTF-8）。


## 快速开始

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8788
# 打开 http://127.0.0.1:8788
```

## 采集与定时

```bash
python collector.py                # 使用基准值入快照（离线）
python collector.py --online       # 尝试抓取官方页，失败回退
bash ../scripts/daily_collect.sh   # 每日 08:00 采集 + 扫描预警 + 生成日报
```

cron 示例（Asia/Shanghai）：

```cron
0 8 * * * cd /path/to/competitor-intel/backend && .venv/bin/python collector.py --online && .venv/bin/python -c "from app import *; ..."
```

## 测试

```bash
cd backend && .venv/bin/python -m pytest -q
```

## 目录

```
backend/
  app.py            FastAPI + SQLite + 预警扫描 + 日报
  collector.py      限频采集器（含 fixture 回退）
  static/index.html 单页看板
  tests/test_api.py 端到端 API 测试
scripts/daily_collect.sh
docs/contracts.md
```

## 合规

仅采集公开页面；请求带 UA、限频、超时保护；不绕过登录/反爬；数据标注来源与采集时间。样例基准值来自厂商官网与公开媒体，用于本地演示。

## 由 AutoWonder 交付

- 空间「汽车竞品信息收集系统」：项管按群需求拆解 W0–W7 并派发给 10 角色数字员工。
- 群内 @jhyyy_6 发需求 → 自动建单 → 执行器开发 → 本仓库。
