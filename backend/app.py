"""汽车竞品情报系统 · FastAPI 应用（SQLite 存储 + 看板 API）。"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("COMPETITOR_DB", BASE_DIR / "data.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS vehicles (
    slug TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    brand TEXT NOT NULL,
    price_cny INTEGER NOT NULL,
    range_km INTEGER NOT NULL,
    range_ext_km INTEGER,
    length_mm INTEGER, width_mm INTEGER, height_mm INTEGER,
    battery_kwh REAL,
    seats INTEGER,
    highlights TEXT,
    source_url TEXT,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spec_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_slug TEXT NOT NULL,
    price_cny INTEGER NOT NULL,
    range_km INTEGER NOT NULL,
    config_json TEXT,
    captured_at TEXT NOT NULL,
    source_url TEXT,
    fixture INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_slug TEXT NOT NULL,
    type TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_date TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

SEED = [
    dict(slug="model-y", name="Model Y 后轮驱动版", brand="Tesla", price_cny=263900, range_km=554,
         range_ext_km=None, length_mm=4750, width_mm=1921, height_mm=1624, battery_kwh=60.0, seats=5,
         highlights="纯电中型SUV；Autopilot 基础辅助驾驶；超充网络", source_url="https://www.tesla.cn/modely"),
    dict(slug="su7", name="小米 SU7 标准版", brand="Xiaomi", price_cny=215900, range_km=700,
         range_ext_km=None, length_mm=4997, width_mm=1963, height_mm=1455, battery_kwh=73.6, seats=5,
         highlights="纯电轿车；Xiaomi Pilot Pro；8295 座舱芯片", source_url="https://www.xiaomiev.com/su7"),
    dict(slug="es6", name="蔚来 ES6 75kWh", brand="NIO", price_cny=338000, range_km=490,
         range_ext_km=None, length_mm=4854, width_mm=1995, height_mm=1703, battery_kwh=75.0, seats=5,
         highlights="纯电中型SUV；换电体系；NOP+ 辅助驾驶", source_url="https://www.nio.com/es6"),
    dict(slug="l6", name="理想 L6 Pro", brand="Li Auto", price_cny=249800, range_km=212,
         range_ext_km=1390, length_mm=4925, width_mm=1960, height_mm=1735, battery_kwh=36.8, seats=5,
         highlights="增程中大型SUV；CLTC 综合续航 1390km；理想 AD Pro", source_url="https://www.lixiang.com/l6"),
    dict(slug="m7", name="问界 M7 后驱 Plus", brand="AITO", price_cny=249800, range_km=240,
         range_ext_km=1300, length_mm=5020, width_mm=1945, height_mm=1760, battery_kwh=40.0, seats=5,
         highlights="增程中大型SUV；华为 ADS 基础版；鸿蒙座舱", source_url="https://aito.auto/m7"),
]

app = FastAPI(title="汽车竞品情报系统", version="1.0.0")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with closing(db()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()
        count = conn.execute("SELECT COUNT(*) AS n FROM vehicles").fetchone()["n"]
        if count == 0:
            now = datetime.now().isoformat(timespec="seconds")
            for v in SEED:
                conn.execute(
                    "INSERT INTO vehicles(slug,name,brand,price_cny,range_km,range_ext_km,length_mm,width_mm,height_mm,"
                    "battery_kwh,seats,highlights,source_url,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (v["slug"], v["name"], v["brand"], v["price_cny"], v["range_km"], v["range_ext_km"],
                     v["length_mm"], v["width_mm"], v["height_mm"], v["battery_kwh"], v["seats"],
                     v["highlights"], v["source_url"], now),
                )
                conn.execute(
                    "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture)"
                    " VALUES(?,?,?,?,?,?,1)",
                    (v["slug"], v["price_cny"], v["range_km"], json.dumps(v, ensure_ascii=False), now, v["source_url"]),
                )
            conn.commit()


def analyze(slug: str) -> list[dict]:
    """基于最近两次快照产生预警；首日无基线不告警。"""
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT * FROM spec_snapshots WHERE vehicle_slug=? ORDER BY captured_at DESC, id DESC LIMIT 2",
            (slug,),
        ).fetchall()
    if len(rows) < 2:
        return []
    latest, prev = rows[0], rows[1]
    out = []
    if prev["price_cny"]:
        delta = (latest["price_cny"] - prev["price_cny"]) / prev["price_cny"]
        if abs(delta) >= 0.01:
            out.append(dict(type="price", severity="high" if abs(delta) >= 0.05 else "medium",
                            message=f"{slug} 指导价 {prev['price_cny']} → {latest['price_cny']}（{delta:+.1%}）",
                            old=str(prev["price_cny"]), new=str(latest["price_cny"])))
    if latest["range_km"] != prev["range_km"]:
        out.append(dict(type="range", severity="medium",
                        message=f"{slug} CLTC 续航 {prev['range_km']} → {latest['range_km']} km",
                        old=str(prev["range_km"]), new=str(latest["range_km"])))
    return out


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/healthz")
def healthz():
    return {"status": "ok", "db": str(DB_PATH)}


@app.get("/api/vehicles")
def list_vehicles():
    with closing(db()) as conn:
        rows = conn.execute("SELECT * FROM vehicles ORDER BY price_cny").fetchall()
    return {"total": len(rows), "list": [dict(r) for r in rows]}


@app.get("/api/vehicles/{slug}")
def get_vehicle(slug: str):
    with closing(db()) as conn:
        row = conn.execute("SELECT * FROM vehicles WHERE slug=?", (slug,)).fetchone()
    if not row:
        raise HTTPException(404, "vehicle not found")
    return dict(row)


@app.get("/api/compare")
def compare(slugs: str = Query(..., description="逗号分隔车型")):
    keys = [s.strip() for s in slugs.split(",") if s.strip()]
    if not keys or len(keys) > 5:
        raise HTTPException(400, "需要 1-5 个车型")
    with closing(db()) as conn:
        rows = conn.execute(
            f"SELECT * FROM vehicles WHERE slug IN ({','.join('?' * len(keys))})", keys
        ).fetchall()
    return {"list": [dict(r) for r in rows]}


@app.get("/api/trends")
def trends(slug: str, days: int = 30):
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT captured_at, price_cny, range_km FROM spec_snapshots WHERE vehicle_slug=? AND captured_at>=?"
            " ORDER BY captured_at",
            (slug, since),
        ).fetchall()
    return {"slug": slug, "days": days, "points": [dict(r) for r in rows]}


class SnapshotIn(BaseModel):
    slug: str
    price_cny: int
    range_km: int
    source_url: str | None = None
    fixture: bool = False
    config: dict | None = None


@app.post("/api/snapshots")
def add_snapshot(payload: SnapshotIn):
    now = datetime.now().isoformat(timespec="seconds")
    with closing(db()) as conn:
        conn.execute(
            "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture)"
            " VALUES(?,?,?,?,?,?,?)",
            (payload.slug, payload.price_cny, payload.range_km,
             json.dumps(payload.config, ensure_ascii=False) if payload.config else None,
             now, payload.source_url, int(payload.fixture)),
        )
        conn.execute("UPDATE vehicles SET price_cny=?, range_km=?, updated_at=? WHERE slug=?",
                     (payload.price_cny, payload.range_km, now, payload.slug))
        conn.commit()
    return {"ok": True, "captured_at": now}


@app.get("/api/alerts")
def list_alerts(limit: int = 50):
    with closing(db()) as conn:
        rows = conn.execute("SELECT * FROM alerts ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return {"list": [dict(r) for r in rows]}


@app.post("/api/alerts/scan")
def scan_alerts():
    created = []
    with closing(db()) as conn:
        slugs = [r["slug"] for r in conn.execute("SELECT slug FROM vehicles").fetchall()]
        now = datetime.now().isoformat(timespec="seconds")
        for slug in slugs:
            for a in analyze(slug):
                exists = conn.execute(
                    "SELECT 1 FROM alerts WHERE vehicle_slug=? AND type=? AND new_value=? AND created_at>=?",
                    (slug, a["type"], a["new"], now[:10]),
                ).fetchone()
                if exists:
                    continue
                conn.execute(
                    "INSERT INTO alerts(vehicle_slug,type,severity,message,old_value,new_value,created_at)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (slug, a["type"], a["severity"], a["message"], a["old"], a["new"], now),
                )
                created.append(a["message"])
        if created:
            conn.commit()
    return {"created": created}


@app.get("/api/reports/daily")
def daily_report():
    with closing(db()) as conn:
        row = conn.execute("SELECT * FROM daily_reports ORDER BY report_date DESC LIMIT 1").fetchone()
        if row:
            return dict(row)
        rows = conn.execute("SELECT * FROM vehicles").fetchall()
        alerts = conn.execute("SELECT COUNT(*) AS n FROM alerts").fetchone()["n"]
    prices = [r["price_cny"] for r in rows]
    ranges = [r["range_km"] for r in rows]
    summary = (
        f"车型 {len(rows)} 款；价格区间 {min(prices)/10000:.2f}–{max(prices)/10000:.2f} 万元；"
        f"纯电续航 {min(ranges)}–{max(ranges)} km；累计预警 {alerts} 条。"
    )
    return {"report_date": datetime.now().date().isoformat(), "summary": summary, "created_at": None}


@app.post("/api/reports/scan")
def build_daily_report():
    data = daily_report()
    now = datetime.now().isoformat(timespec="seconds")
    with closing(db()) as conn:
        conn.execute(
            "INSERT INTO daily_reports(report_date, summary, created_at) VALUES(?,?,?)",
            (data["report_date"], data["summary"], now),
        )
        conn.commit()
    return {"ok": True, "report_date": data["report_date"], "summary": data["summary"]}


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")
