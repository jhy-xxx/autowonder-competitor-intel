"""端到端 API 测试（SQLite 临时库隔离）。"""
import sqlite3
import sys
from contextlib import closing
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
import app as api
import collector


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setattr(api, "DB_PATH", path)
    monkeypatch.setattr(collector, "DB_PATH", path)
    api.init_db()


client = TestClient(api.app)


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


def event(conn, old=100, new=125, status="new", day=None):
    return conn.execute(
        "INSERT INTO alerts(vehicle_slug,type,severity,message,old_value,new_value,created_at,status) "
        "VALUES('su7','price','high','指导价变化',?,?,?,?)",
        (old, new, (day or date.today()).isoformat() + "T10:00:00", status)
    ).lastrowid


def test_briefing_rank_and_full_count():
    with closing(api.db()) as conn:
        for _ in range(205):
            event(conn, new=102)
        event(conn, new=50)
        event(conn, day=date.today() - timedelta(days=1), new=999)
        conn.commit()
    data = client.get("/api/briefing").json()
    assert data["unread"] == 207 and len(data["changes"]) == 5
    assert data["changes"][0]["delta_pct"] == -50


def test_briefing_invalid_date():
    assert client.get("/api/briefing?day=invalid").status_code == 422


def test_read_all_snapshot_boundary():
    with closing(api.db()) as conn:
        event(conn, status="ignored")
        boundary = event(conn)
        event(conn)
        conn.commit()
    def mark():
        return client.post("/api/alerts/read-all", json={"through_id": boundary}).json()
    assert mark() == {"updated": 1}
    assert mark() == {"updated": 0}
    assert client.get("/api/briefing").json()["unread"] == 1
    assert len(client.get("/api/alerts?status=ignored").json()["list"]) == 1


def test_read_all_invalid():
    assert client.post("/api/alerts/read-all", json={"through_id": -1}).status_code == 422


def test_weekly_bounds():
    end = date.today()
    with closing(api.db()) as conn:
        for days in [0, 6, 7]:
            event(conn, day=end - timedelta(days=days))
        conn.commit()
    response = client.get("/api/reports/weekly", params={"end": end})
    assert response.status_code == 200 and "text/html" in response.headers["content-type"]
    assert "预警 2 条" in response.text and "样例 5 条" in response.text
    assert (end - timedelta(days=6)).isoformat() in response.text


def test_weekly_invalid_date():
    assert client.get("/api/reports/weekly?end=0001-01-01").status_code == 422


def test_report_recomputes_and_handles_no_active_models():
    first = client.post("/api/reports/scan").json()
    with closing(api.db()) as conn:
        conn.execute("UPDATE vehicles SET status='archived'")
        conn.commit()
    next_report = client.post("/api/reports/scan").json()
    assert next_report["summary"] != first["summary"]
    assert "0 款" in next_report["summary"]
    assert len(client.get("/api/reports/history").json()["list"]) == 2


def test_search_highlight_source_and_price_bounds():
    for term in ["鸿蒙", "aito.auto"]:
        data = client.get("/api/vehicles", params={"energy": "EREV", "q": term}).json()
        assert [r["slug"] for r in data["list"]] == ["m7"]
    assert client.get("/api/vehicles?price_min=2&price_max=1").status_code == 422


def test_collector_failure_then_price_only(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["collector.py", "--online", "--only", "su7"])
    monkeypatch.setattr(collector.time, "sleep", lambda n: None)
    client.post("/api/snapshots", json={"slug": "su7", "price_cny": 230000, "range_km": 715})
    monkeypatch.setattr(collector, "fetch", lambda url: "未公布")
    collector.main()
    history = "/api/vehicles/su7/history"
    assert len(client.get(history).json()["list"]) == 2
    assert client.get("/api/vehicles/su7").json()["price_cny"] == 230000
    monkeypatch.setattr(collector, "fetch", lambda url: '{"price":225000}')
    collector.main()
    row = client.get(history).json()["list"][0]
    assert (row["origin"], row["price_cny"], row["range_km"]) == ("page_price", 225000, 715)


def test_migration_backed_up_once():
    with closing(api.db()) as conn:
        conn.execute("ALTER TABLE spec_snapshots DROP COLUMN origin")
        conn.commit()
    api.init_db()
    api.init_db()
    backup, = api.DB_PATH.parent.glob("*.bak")
    with closing(sqlite3.connect(backup)) as conn:
        assert "origin" not in [r[1] for r in conn.execute("PRAGMA table_info(spec_snapshots)")]
        assert conn.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0] == 5
