"""汽车竞品情报系统 · FastAPI 应用（v1.2）。"""
from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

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
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

MIGRATIONS = {
    "vehicles": {"energy_type": "TEXT DEFAULT 'BEV'", "status": "TEXT DEFAULT 'active'"},
    "spec_snapshots": {"origin": "TEXT"},
    "alerts": {"status": "TEXT DEFAULT 'new'"},
}

SEED = [
    dict(slug="model-y", name="Model Y 后轮驱动版", brand="Tesla", price_cny=263900, range_km=554,
         range_ext_km=None, length_mm=4750, width_mm=1921, height_mm=1624, battery_kwh=60.0, seats=5,
         energy_type="BEV", highlights="纯电中型SUV；Autopilot 基础辅助驾驶；超充网络", source_url="https://www.tesla.cn/modely"),
    dict(slug="su7", name="小米 SU7 标准版", brand="Xiaomi", price_cny=215900, range_km=700,
         range_ext_km=None, length_mm=4997, width_mm=1963, height_mm=1455, battery_kwh=73.6, seats=5,
         energy_type="BEV", highlights="纯电轿车；Xiaomi Pilot Pro；8295 座舱芯片", source_url="https://www.xiaomiev.com/su7"),
    dict(slug="es6", name="蔚来 ES6 75kWh", brand="NIO", price_cny=338000, range_km=490,
         range_ext_km=None, length_mm=4854, width_mm=1995, height_mm=1703, battery_kwh=75.0, seats=5,
         energy_type="BEV", highlights="纯电中型SUV；换电体系；NOP+ 辅助驾驶", source_url="https://www.nio.com/es6"),
    dict(slug="l6", name="理想 L6 Pro", brand="Li Auto", price_cny=249800, range_km=212,
         range_ext_km=1390, length_mm=4925, width_mm=1960, height_mm=1735, battery_kwh=36.8, seats=5,
         energy_type="EREV", highlights="增程中大型SUV；CLTC 综合续航 1390km；理想 AD Pro", source_url="https://www.lixiang.com/l6"),
    dict(slug="m7", name="问界 M7 后驱 Plus", brand="AITO", price_cny=249800, range_km=240,
         range_ext_km=1300, length_mm=5020, width_mm=1945, height_mm=1760, battery_kwh=40.0, seats=5,
         energy_type="EREV", highlights="增程中大型SUV；华为 ADS 基础版；鸿蒙座舱", source_url="https://aito.auto/m7"),
]

DEFAULT_RULES = {"price_threshold_pct": 1.0, "high_severity_pct": 5.0, "range_change_alert": True}

@asynccontextmanager
async def lifespan(application):
    init_db()
    yield


app = FastAPI(title="汽车竞品情报系统", version="1.2.0", lifespan=lifespan)


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_columns(conn: sqlite3.Connection) -> None:
    for table, cols in MIGRATIONS.items():
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col, ddl in cols.items():
            if col not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_db() -> None:
    with closing(db()) as conn:
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if existing and any(
            table not in existing or not set(columns) <= {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for table, columns in MIGRATIONS.items()
        ):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            with closing(sqlite3.connect(f"{DB_PATH}.{stamp}.bak")) as backup:
                conn.backup(backup)
        conn.executescript(SCHEMA)
        ensure_columns(conn)
        if conn.execute("SELECT COUNT(*) AS n FROM settings WHERE key='alert_rules'").fetchone()["n"] == 0:
            conn.execute("INSERT INTO settings(key,value) VALUES('alert_rules',?)", (json.dumps(DEFAULT_RULES),))
        conn.commit()
        count = conn.execute("SELECT COUNT(*) AS n FROM vehicles").fetchone()["n"]
        if count == 0:
            now = datetime.now().isoformat(timespec="seconds")
            for v in SEED:
                conn.execute(
                    "INSERT INTO vehicles(slug,name,brand,price_cny,range_km,range_ext_km,length_mm,width_mm,height_mm,"
                    "battery_kwh,seats,highlights,source_url,updated_at,energy_type,status)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (v["slug"], v["name"], v["brand"], v["price_cny"], v["range_km"], v["range_ext_km"],
                     v["length_mm"], v["width_mm"], v["height_mm"], v["battery_kwh"], v["seats"],
                     v["highlights"], v["source_url"], now, v["energy_type"], "active"),
                )
                conn.execute(
                    "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture)"
                    " VALUES(?,?,?,?,?,?,1)",
                    (v["slug"], v["price_cny"], v["range_km"], json.dumps(v, ensure_ascii=False), now, v["source_url"]),
                )
            conn.commit()


def alert_rules() -> dict:
    with closing(db()) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key='alert_rules'").fetchone()
    rules = dict(DEFAULT_RULES)
    if row:
        try:
            rules.update(json.loads(row["value"]))
        except Exception:
            pass
    return rules


def analyze(slug: str, rules: dict | None = None) -> list[dict]:
    """基于最近两次快照产生预警；首日无基线不告警。"""
    rules = rules or alert_rules()
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT * FROM spec_snapshots WHERE vehicle_slug=? ORDER BY captured_at DESC, id DESC LIMIT 2",
            (slug,),
        ).fetchall()
    if len(rows) < 2:
        return []
    latest, prev = rows[0], rows[1]
    if latest["fixture"]:
        return []
    out = []
    if prev["price_cny"]:
        delta = (latest["price_cny"] - prev["price_cny"]) / prev["price_cny"] * 100
        if abs(delta) >= float(rules.get("price_threshold_pct", 1.0)):
            high = abs(delta) >= float(rules.get("high_severity_pct", 5.0))
            out.append(dict(type="price", severity="high" if high else "medium",
                            message=f"{slug} 指导价 {prev['price_cny']} → {latest['price_cny']}（{delta:+.1f}%）",
                            old=str(prev["price_cny"]), new=str(latest["price_cny"])))
    if rules.get("range_change_alert", True) and latest["range_km"] != prev["range_km"]:
        out.append(dict(type="range", severity="medium",
                        message=f"{slug} CLTC 续航 {prev['range_km']} → {latest['range_km']} km",
                        old=str(prev["range_km"]), new=str(latest["range_km"])))
    for item in out:
        item["captured_at"] = latest["captured_at"]
    return out


@app.get("/healthz")
def healthz():
    return {"status": "ok", "db": str(DB_PATH)}


@app.get("/api/vehicles")
def list_vehicles(energy: str | None = None, price_min: int | None = None, price_max: int | None = None,
                  sort: str = "price_asc", q: str | None = None, include_archived: bool = False):
    sql = "SELECT * FROM vehicles WHERE 1=1"
    args: list = []
    if not include_archived:
        sql += " AND (status IS NULL OR status='active')"
    if price_min is not None and price_max is not None and price_min > price_max:
        raise HTTPException(422, "最低价不能高于最高价")
    if energy:
        sql += " AND energy_type=?"
        args.append(energy)
    if price_min is not None:
        sql += " AND price_cny>=?"
        args.append(price_min)
    if price_max is not None:
        sql += " AND price_cny<=?"
        args.append(price_max)
    if q:
        sql += " AND (name LIKE ? OR brand LIKE ? OR highlights LIKE ? OR source_url LIKE ?)"
        args.extend([f"%{q}%"] * 4)
    order = {
        "price_asc": "price_cny ASC", "price_desc": "price_cny DESC",
        "range_desc": "range_km DESC", "name": "brand, name",
    }.get(sort, "price_cny ASC")
    sql += f" ORDER BY {order}"
    with closing(db()) as conn:
        rows = conn.execute(sql, args).fetchall()
    return {"total": len(rows), "list": [dict(r) for r in rows]}


class VehicleIn(BaseModel):
    name: str
    brand: str
    price_cny: int = Field(gt=0)
    range_km: int = Field(gt=0)
    range_ext_km: int | None = None
    length_mm: int | None = None
    width_mm: int | None = None
    height_mm: int | None = None
    battery_kwh: float | None = None
    seats: int | None = 5
    energy_type: str = "BEV"
    highlights: str | None = None
    source_url: str | None = None


@app.post("/api/vehicles")
def create_vehicle(payload: VehicleIn):
    slug = payload.name.lower().replace(" ", "-")
    now = datetime.now().isoformat(timespec="seconds")
    with closing(db()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        exists = conn.execute("SELECT 1 FROM vehicles WHERE slug=?", (slug,)).fetchone()
        if exists:
            raise HTTPException(400, "同名车型已存在")
        conn.execute(
            "INSERT INTO vehicles(slug,name,brand,price_cny,range_km,range_ext_km,length_mm,width_mm,height_mm,"
            "battery_kwh,seats,highlights,source_url,updated_at,energy_type,status)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (slug, payload.name, payload.brand, payload.price_cny, payload.range_km, payload.range_ext_km,
             payload.length_mm, payload.width_mm, payload.height_mm, payload.battery_kwh, payload.seats,
             payload.highlights, payload.source_url, now, payload.energy_type, "active"),
        )
        conn.execute(
            "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture,origin)"
            " VALUES(?,?,?,?,?,?,0,'manual')",
            (slug, payload.price_cny, payload.range_km, json.dumps(payload.model_dump(), ensure_ascii=False), now, payload.source_url),
        )
        conn.commit()
    return {"ok": True, "slug": slug}


@app.put("/api/vehicles/{slug}")
def update_vehicle(slug: str, payload: VehicleIn):
    now = datetime.now().isoformat(timespec="seconds")
    with closing(db()) as conn:
        if not conn.execute("SELECT 1 FROM vehicles WHERE slug=?", (slug,)).fetchone():
            raise HTTPException(404, "vehicle not found")
        conn.execute(
            "UPDATE vehicles SET name=?,brand=?,price_cny=?,range_km=?,range_ext_km=?,length_mm=?,width_mm=?,"
            "height_mm=?,battery_kwh=?,seats=?,energy_type=?,highlights=?,source_url=?,updated_at=? WHERE slug=?",
            (payload.name, payload.brand, payload.price_cny, payload.range_km, payload.range_ext_km,
             payload.length_mm, payload.width_mm, payload.height_mm, payload.battery_kwh, payload.seats,
             payload.energy_type, payload.highlights, payload.source_url, now, slug),
        )
        conn.execute(
            "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture,origin)"
            " VALUES(?,?,?,?,?,?,0,'manual')",
            (slug, payload.price_cny, payload.range_km, json.dumps(payload.model_dump(), ensure_ascii=False), now, payload.source_url),
        )
        conn.commit()
    return {"ok": True, "slug": slug}


@app.delete("/api/vehicles/{slug}")
def archive_vehicle(slug: str):
    with closing(db()) as conn:
        r = conn.execute("UPDATE vehicles SET status='archived' WHERE slug=?", (slug,))
        conn.commit()
    if r.rowcount == 0:
        raise HTTPException(404, "vehicle not found")
    return {"ok": True, "archived": slug}


@app.get("/api/vehicles/{slug}")
def get_vehicle(slug: str):
    with closing(db()) as conn:
        row = conn.execute("SELECT * FROM vehicles WHERE slug=?", (slug,)).fetchone()
    if not row:
        raise HTTPException(404, "vehicle not found")
    return dict(row)


@app.get("/api/vehicles/{slug}/history")
def vehicle_history(slug: str, limit: int = 30):
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT id,captured_at,price_cny,range_km,source_url,fixture,origin FROM spec_snapshots"
            " WHERE vehicle_slug=? ORDER BY captured_at DESC, id DESC LIMIT ?",
            (slug, limit),
        ).fetchall()
    return {"slug": slug, "list": [dict(r) for r in rows]}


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
def trends(slug: str, days: int = 30, metric: str = "price"):
    field = "range_km" if metric == "range" else "price_cny"
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    with closing(db()) as conn:
        rows = conn.execute(
            f"SELECT captured_at, {field} AS value FROM spec_snapshots WHERE vehicle_slug=? AND captured_at>=?"
            " ORDER BY captured_at",
            (slug, since),
        ).fetchall()
    return {"slug": slug, "days": days, "metric": metric, "points": [dict(r) for r in rows]}


class SnapshotIn(BaseModel):
    slug: str
    price_cny: int = Field(gt=0)
    range_km: int = Field(gt=0)
    source_url: str | None = None
    fixture: bool = False
    config: dict | None = None


@app.post("/api/snapshots")
def add_snapshot(payload: SnapshotIn):
    now = datetime.now().isoformat(timespec="seconds")
    with closing(db()) as conn:
        if not conn.execute("SELECT 1 FROM vehicles WHERE slug=?", (payload.slug,)).fetchone():
            raise HTTPException(404, "vehicle not found")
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
def list_alerts(limit: int = 50, status: str | None = None, vehicle: str | None = None,
                type: str | None = None, severity: str | None = None):
    sql = "SELECT * FROM alerts WHERE 1=1"
    args: list = []
    if status:
        sql += " AND status=?"
        args.append(status)
    if vehicle:
        sql += " AND vehicle_slug=?"
        args.append(vehicle)
    if type:
        sql += " AND type=?"
        args.append(type)
    if severity:
        sql += " AND severity=?"
        args.append(severity)
    sql += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    with closing(db()) as conn:
        rows = conn.execute(sql, args).fetchall()
    return {"list": [dict(r) for r in rows]}


class AlertPatch(BaseModel):
    status: str = Field(pattern="^(new|read|ignored)$")


@app.patch("/api/alerts/{alert_id}")
def patch_alert(alert_id: int, payload: AlertPatch):
    with closing(db()) as conn:
        r = conn.execute("UPDATE alerts SET status=? WHERE id=?", (payload.status, alert_id))
        conn.commit()
    if r.rowcount == 0:
        raise HTTPException(404, "alert not found")
    return {"ok": True, "id": alert_id, "status": payload.status}


@app.post("/api/alerts/scan")
def scan_alerts():
    created = []
    rules = alert_rules()
    with closing(db()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        slugs = [r["slug"] for r in conn.execute("SELECT slug FROM vehicles WHERE status='active'").fetchall()]
        now = datetime.now().isoformat(timespec="seconds")
        for slug in slugs:
            for a in analyze(slug, rules):
                exists = conn.execute(
                    "SELECT 1 FROM alerts WHERE vehicle_slug=? AND type=? AND new_value=? AND created_at>=?",
                    (slug, a["type"], a["new"], min(now[:10], a["captured_at"])),
                ).fetchone()
                if exists:
                    continue
                conn.execute(
                    "INSERT INTO alerts(vehicle_slug,type,severity,message,old_value,new_value,created_at,status)"
                    " VALUES(?,?,?,?,?,?,?,'new')",
                    (slug, a["type"], a["severity"], a["message"], a["old"], a["new"], now),
                )
                created.append(a["message"])
        if created:
            conn.commit()
    return {"created": created}


class RulesIn(BaseModel):
    price_threshold_pct: float = Field(gt=0, le=50)
    high_severity_pct: float = Field(gt=0, le=100)
    range_change_alert: bool = True


@app.get("/api/settings/alert-rules")
def get_rules():
    return alert_rules()


@app.put("/api/settings/alert-rules")
def put_rules(payload: RulesIn):
    with closing(db()) as conn:
        conn.execute("UPDATE settings SET value=? WHERE key='alert_rules'",
                     (json.dumps(payload.model_dump()),))
        conn.commit()
    return {"ok": True, **payload.model_dump()}


@app.get("/api/reports/daily")
def daily_report():
    with closing(db()) as conn:
        row = conn.execute("SELECT * FROM daily_reports ORDER BY report_date DESC, id DESC LIMIT 1").fetchone()
        if row:
            return dict(row)
    return current_report()


def current_report():
    with closing(db()) as conn:
        rows = conn.execute("SELECT * FROM vehicles WHERE status='active'").fetchall()
        alerts = conn.execute("SELECT COUNT(*) AS n FROM alerts").fetchone()["n"]
    prices = [r["price_cny"] for r in rows]
    ranges = [r["range_km"] for r in rows]
    summary = (
        f"车型 {len(rows)} 款；价格区间 {min(prices)/10000:.2f}–{max(prices)/10000:.2f} 万元；"
        f"纯电续航 {min(ranges)}–{max(ranges)} km；累计预警 {alerts} 条。"
    ) if rows else f"在跟车型 0 款；累计预警 {alerts} 条。"
    return {"report_date": datetime.now().date().isoformat(), "summary": summary, "created_at": None}


@app.post("/api/reports/scan")
def build_daily_report():
    data = current_report()
    now = datetime.now().isoformat(timespec="seconds")
    with closing(db()) as conn:
        conn.execute(
            "INSERT INTO daily_reports(report_date, summary, created_at) VALUES(?,?,?)",
            (data["report_date"], data["summary"], now),
        )
        conn.commit()
    return {"ok": True, "report_date": data["report_date"], "summary": data["summary"]}


@app.get("/api/reports/history")
def report_history(limit: int = 30):
    with closing(db()) as conn:
        rows = conn.execute("SELECT * FROM daily_reports ORDER BY report_date DESC, id DESC LIMIT ?", (limit,)).fetchall()
    return {"list": [dict(r) for r in rows]}


@app.get("/api/reports/export.csv")
def export_reports():
    with closing(db()) as conn:
        rows = conn.execute("SELECT report_date, summary, created_at FROM daily_reports ORDER BY report_date DESC").fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["report_date", "summary", "created_at"])
    for r in rows:
        writer.writerow([r["report_date"], r["summary"], r["created_at"]])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=daily_reports.csv"})


def period_alerts(conn, start: date, end: date):
    return conn.execute(
        "SELECT a.*, COALESCE(v.name,a.vehicle_slug) AS vehicle_name FROM alerts a "
        "LEFT JOIN vehicles v ON v.slug=a.vehicle_slug WHERE created_at>=? AND created_at<? "
        "ORDER BY created_at DESC,a.id DESC", (start.isoformat(), (end + timedelta(days=1)).isoformat())
    ).fetchall()


@app.get("/api/briefing")
def briefing(day: date | None = None):
    day = day or date.today()
    if day > date.today():
        raise HTTPException(422, "日期不能晚于今天")
    with closing(db()) as conn:
        changes = []
        for row in period_alerts(conn, day, day):
            if row["type"] == "price" and float(row["old_value"] or 0) > 0:
                delta = (float(row["new_value"]) / float(row["old_value"]) - 1) * 100
                changes.append({**dict(row), "delta_pct": round(delta, 2)})
        unread, last_id = conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(id),0) FROM alerts WHERE status='new'"
        ).fetchone()
    changes.sort(key=lambda item: -abs(item["delta_pct"]))
    return {"day": day, "changes": changes[:5], "unread": unread, "through_id": last_id}


class ReadBatch(BaseModel):
    through_id: int = Field(ge=0)


@app.post("/api/alerts/read-all")
def read_all(payload: ReadBatch):
    with closing(db()) as conn:
        changed = conn.execute("UPDATE alerts SET status='read' WHERE status='new' AND id<=?",
                               (payload.through_id,)).rowcount
        conn.commit()
    return {"updated": changed}


@app.get("/api/reports/weekly", response_class=HTMLResponse)
def weekly_report(end: date | None = None):
    end = end or date.today()
    if end > date.today() or end < date(1, 1, 7):
        raise HTTPException(422, "请选择有效的历史截止日期")
    start = end - timedelta(days=6)
    with closing(db()) as conn:
        events = period_alerts(conn, start, end)
        count, samples = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(fixture),0) FROM spec_snapshots WHERE captured_at>=? AND captured_at<?",
            (start.isoformat(), (end + timedelta(days=1)).isoformat())
        ).fetchone()
    rows = "".join(f"<li><time>{escape(r['created_at'])}</time> · {escape(r['vehicle_name'])}"
                   f"<p>{escape(r['message'])}</p></li>" for r in events)
    return (f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>竞品周报 · {end}</title>'
            '<style>body{max-width:48rem;margin:3rem auto;padding:0 1rem;font:16px/1.7 system-ui;'
            'color:#182739}li{margin:1rem 0}p{margin:.25rem 0}</style><main><h1>竞品周报</h1>'
            f'<p>{start} 至 {end}（含首尾）</p><p>采集及录入快照 {count} 条，其中样例 {samples} 条。'
            f'扫描产生预警 {len(events)} 条。</p><h2>价格与续航动态</h2>'
            + (f'<ul>{rows}</ul>' if rows else '<p>本期没有扫描产生的预警。</p>') + '</main></html>')


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")
