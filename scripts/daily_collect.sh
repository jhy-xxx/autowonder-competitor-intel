#!/usr/bin/env bash
# 每日 08:00 采集 → 扫描预警 → 生成日报（Asia/Shanghai）。
set -euo pipefail
cd "$(dirname "$0")/../backend"
if [ -d .venv ]; then . .venv/bin/activate; fi
python collector.py --online || python collector.py
python - <<'PY'
from fastapi.testclient import TestClient
from app import app
c = TestClient(app)
print(c.post('/api/alerts/scan').json())
print(c.post('/api/reports/scan').json())
PY
