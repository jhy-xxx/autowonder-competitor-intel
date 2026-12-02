"""端到端 API 测试（SQLite 临时库隔离）。"""
import os
import tempfile

TMP = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
TMP.close()
os.environ["COMPETITOR_DB"] = TMP.name

from fastapi.testclient import TestClient  # noqa: E402
from app import app, init_db  # noqa: E402

init_db()
client = TestClient(app)


def test_health():
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_vehicles_seeded():
    r = client.get("/api/vehicles")
    data = r.json()
    assert data["total"] == 5
    slugs = {v["slug"] for v in data["list"]}
    assert {"model-y", "su7", "es6", "l6", "m7"} <= slugs


def test_compare_and_detail():
    r = client.get("/api/compare?slugs=model-y,su7")
    assert r.status_code == 200
    assert len(r.json()["list"]) == 2
    assert client.get("/api/vehicles/su7").json()["brand"] == "Xiaomi"
    assert client.get("/api/vehicles/not-exist").status_code == 404


def test_snapshot_alert_flow():
    base = client.get("/api/vehicles/model-y").json()["price_cny"]
    # 首日无第二快照时扫描不应报价格预警
    client.post("/api/alerts/scan")
    before = len(client.get("/api/alerts").json()["list"])
    # 录入降价 3% 的快照 → 应产生价格预警
    r = client.post("/api/snapshots", json={
        "slug": "model-y", "price_cny": int(base * 0.97), "range_km": 554,
        "source_url": "https://www.tesla.cn/modely", "fixture": False,
    })
    assert r.status_code == 200
    created = client.post("/api/alerts/scan").json()["created"]
    assert any("model-y" in m for m in created)
    after = len(client.get("/api/alerts").json()["list"])
    assert after > before


def test_daily_report():
    r = client.post("/api/reports/scan")
    assert r.status_code == 200
    assert "车型" in r.json()["summary"]
    assert client.get("/api/reports/daily").json()["summary"]
