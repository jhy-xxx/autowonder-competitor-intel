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


def test_vehicle_filters_and_history():
    r = client.get('/api/vehicles?energy=EREV')
    assert r.json()['total'] == 2
    assert client.get('/api/vehicles?price_max=220000').json()['total'] >= 1
    hist = client.get('/api/vehicles/su7/history').json()['list']
    assert hist and 'source_url' in hist[0]


def test_vehicle_crud_and_alert_patch():
    created = client.post('/api/vehicles', json={
        'name': '测试车型 A', 'brand': 'TEST', 'price_cny': 199900, 'range_km': 600,
        'energy_type': 'BEV', 'source_url': 'https://example.com', 'highlights': '测试'
    })
    assert created.status_code == 200
    slug = created.json()['slug']
    upd = client.put(f'/api/vehicles/{slug}', json={
        'name': '测试车型 A', 'brand': 'TEST', 'price_cny': 189900, 'range_km': 620,
        'energy_type': 'BEV', 'source_url': 'https://example.com', 'highlights': '测试'
    })
    assert upd.status_code == 200
    alerts = client.get('/api/alerts?status=new').json()['list']
    if alerts:
        aid = alerts[0]['id']
        assert client.patch(f'/api/alerts/{aid}', json={'status': 'read'}).status_code == 200
        assert client.get('/api/alerts?status=read').json()['list']
    assert client.delete(f'/api/vehicles/{slug}').json()['ok'] is True


def test_rules_and_export():
    rules = client.get('/api/settings/alert-rules').json()
    assert rules['price_threshold_pct'] >= 0.1
    r = client.put('/api/settings/alert-rules', json={
        'price_threshold_pct': 1.5, 'high_severity_pct': 6, 'range_change_alert': True
    })
    assert r.json()['price_threshold_pct'] == 1.5
    exp = client.get('/api/reports/export.csv')
    assert exp.status_code == 200 and 'report_date' in exp.text
    assert client.get('/api/reports/history').status_code == 200
