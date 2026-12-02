# 汽车竞品情报系统（Competitor Intel）

面向汽车竞品研究的轻量情报平台：采集公开数据 → 结构化存储 → 对比看板 → 价格/续航变动预警 → 每日简报。

## 功能

- **车型库**：Model Y、SU7、ES6、L6、M7 五款车型（价格、CLTC 续航、尺寸、电池、亮点、来源）。
- **对比看板**：2–5 款车型多选对比，最优值高亮。
- **趋势**：近 30 天价格快照折线。
- **预警**：价格变动 ≥1%（≥5% 为高优）、CLTC 续航变化；首日仅建基线不告警。
- **日报**：车型/价格区间/续航/预警汇总，可落库。
- **采集**：`collector.py` 支持在线抓取（限频 1 req/s、UA 标识、失败保留现值）与离线 fixture。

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
python collector.py --online       # 尝试抓取官方页，失败保留现值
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

### v1.2 每日工作台

- 首页显示今日扫描发现的指导价变动 Top 5 和全量未读数，可批量标为已读。
- 车型库可按亮点或来源搜索，浏览器记住组合筛选及排序。矩阵可只看差异，并导出当前视图 CSV。
- 历史区标明演示样例、手工录入或网页提取。在线采集只提取价格，沿用已有续航，解析失败保留现值。离线采集不会覆盖已有非样例快照。
- 扫描预警与生成日报各有独立入口。七日周报在浏览器打开，可另存为 HTML 或打印。
- 手机端矩阵支持局部滚动，车型和趋势切换支持键盘操作。升级既有 SQLite 库前会保存带时间戳的同目录备份。

```bash
cd backend
.venv/bin/python -m pytest -q
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8788
```

### v1.3 官方来源、采集健康与站内订阅

- 五款在册车型分别绑定官方来源及解析器。Model Y 读取配置器内后驱款型对象，小米从首发 SU7 官方 PDF 取标准版列，ES6 核对 75 kWh 口径，理想 L6 和问界 M7 使用对应首发规格。旧款发布资料体现发布时规格，不能作为当前成交报价。详情历史展示每个字段的版本、解析器、来源及采集时间，缺字段标记沿用。
- 采集前检查 robots.txt；拒绝、网络故障和未识别版本均记录原因。全量批次中各车独立执行。数据健康可查看最近任务、失败和单车重试，距最近成功超过 48 小时提示陈旧。部分字段成功也算一次成功，具体字段请查看证据。
- 车型编辑和快照 API 可填写价格生效时间，默认取采集时间。晨榜、周报按生效日统计。扫描按每车进度逐条处理两次扫描之间的快照。
- “我的订阅”按关注车型和最低级别显示即时明细或最近七个完整自然日的每日摘要。Webhook 地址只保存在本机 SQLite。本地单用户演示共用同一份设置。
- 抽屉和弹窗支持嵌套焦点管理、Tab 循环与 Esc 返回。趋势图提供指标、时间范围和最新值的读屏说明。

```bash
cd backend
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8788
# 另开终端，进入 backend 后执行
.venv/bin/python collector.py --online
.venv/bin/python collector.py --online --only model-y
```

2026-12-02 隔离库实采：Model Y 两字段均成功（263500 元、593 km）；小米首发 SU7 解析到 700 km，价格沿用；问界新 M7 Plus 五座后驱从发布资料解析到 249800 元、240 km。ES6 只返回动态页面外壳；理想投资者站 robots.txt 返回 403。后两款未新增快照。来源清单见 [sources.py](backend/sources.py)，调用方式见 [接口契约](docs/contracts.md)。
