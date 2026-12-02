"""汽车竞品情报系统 · FastAPI 应用（v1.3）。"""
from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from html import escape
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, HttpUrl

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("COMPETITOR_DB", BASE_DIR / "data.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS scan_progress (slug TEXT PRIMARY KEY, snapshot_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS collect_runs (
    id INTEGER PRIMARY KEY, batch TEXT NOT NULL, slug TEXT NOT NULL, online INTEGER NOT NULL,
    started_at TEXT NOT NULL, finished_at TEXT, elapsed_ms INTEGER, status TEXT NOT NULL,
    error TEXT, fields TEXT
);
CREATE INDEX IF NOT EXISTS idx_collect_slug ON collect_runs(slug,id);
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
    "spec_snapshots": {"origin": "TEXT", "evidence_json": "TEXT", "effective_at": "TEXT"},
    "alerts": {"status": "TEXT DEFAULT 'new'", "effective_at": "TEXT", "snapshot_id": "INTEGER"},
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


app = FastAPI(title="汽车竞品情报系统", version="1.3.0", lifespan=lifespan)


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
        if existing and (not {"collect_runs","scan_progress"} <= existing or any(
            table not in existing or not set(columns) <= {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for table, columns in MIGRATIONS.items()
        )):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            with closing(sqlite3.connect(f"{DB_PATH}.{stamp}.bak")) as backup:
                conn.backup(backup)
        conn.executescript(SCHEMA)
        ensure_columns(conn)
        conn.execute("UPDATE spec_snapshots SET effective_at=captured_at WHERE effective_at IS NULL")
        conn.execute("UPDATE alerts SET effective_at=created_at WHERE effective_at IS NULL")
        conn.executescript("""
            CREATE TRIGGER IF NOT EXISTS snapshot_effective_default AFTER INSERT ON spec_snapshots
            WHEN NEW.effective_at IS NULL BEGIN
                UPDATE spec_snapshots SET effective_at=NEW.captured_at WHERE id=NEW.id;
            END;
            CREATE TRIGGER IF NOT EXISTS alert_effective_default AFTER INSERT ON alerts
            WHEN NEW.effective_at IS NULL BEGIN
                UPDATE alerts SET effective_at=NEW.created_at WHERE id=NEW.id;
            END;
            CREATE INDEX IF NOT EXISTS snapshot_vehicle_id ON spec_snapshots(vehicle_slug,id);
            CREATE INDEX IF NOT EXISTS alerts_effective ON alerts(effective_at);
        """)
        # 老库仅衔接最近一对记录，此后逐快照推进，避免重放整段旧历史。
        if "scan_progress" not in existing:
            conn.execute("INSERT OR IGNORE INTO scan_progress SELECT slug,COALESCE((SELECT id FROM spec_snapshots "
                     "WHERE vehicle_slug=vehicles.slug ORDER BY id DESC LIMIT 1 OFFSET 1),0) FROM vehicles")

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


def analyze(latest, prev, rules):
    """按采集顺序比较相邻快照，生效日期用于归属，样例不作为官网变动的证据。"""
    if not prev or latest["fixture"] or (prev["fixture"] and latest["origin"]=="official"):
        return []
    slug = latest["vehicle_slug"]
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


def effective_time(value, captured):
    if value and value.tzinfo:
        value = value.astimezone(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)
    return value.isoformat(timespec="seconds") if value else captured


class VehicleIn(BaseModel):
    effective_at: datetime | None = None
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
            "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture,origin,effective_at)"
            " VALUES(?,?,?,?,?,?,0,'manual',?)",
            (slug, payload.price_cny, payload.range_km, json.dumps(payload.model_dump(mode="json"), ensure_ascii=False), now, payload.source_url,
             effective_time(payload.effective_at, now)),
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
            "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture,origin,effective_at)"
            " VALUES(?,?,?,?,?,?,0,'manual',?)",
            (slug, payload.price_cny, payload.range_km, json.dumps(payload.model_dump(mode="json"), ensure_ascii=False), now, payload.source_url,
             effective_time(payload.effective_at, now)),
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
            "SELECT id,captured_at,price_cny,range_km,source_url,fixture,origin,evidence_json,effective_at FROM spec_snapshots"
            " WHERE vehicle_slug=? ORDER BY captured_at DESC, id DESC LIMIT ?",
            (slug, limit),
        ).fetchall()
    history = []
    for row in rows:
        item = dict(row)
        item["evidence"] = json.loads(item.pop("evidence_json") or "{}")
        history.append(item)
    return {"slug": slug, "list": history}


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
    effective_at: datetime | None = None


@app.post("/api/snapshots")
def add_snapshot(payload: SnapshotIn):
    now = datetime.now().isoformat(timespec="seconds")
    effective_at = effective_time(payload.effective_at, now)
    with closing(db()) as conn:
        if not conn.execute("SELECT 1 FROM vehicles WHERE slug=?", (payload.slug,)).fetchone():
            raise HTTPException(404, "vehicle not found")
        conn.execute(
            "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture,effective_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (payload.slug, payload.price_cny, payload.range_km,
             json.dumps(payload.config, ensure_ascii=False) if payload.config else None,
             now, payload.source_url, int(payload.fixture), effective_at),
        )
        conn.execute("UPDATE vehicles SET price_cny=?, range_km=?, updated_at=? WHERE slug=?",
                     (payload.price_cny, payload.range_km, now, payload.slug))
        conn.commit()
    return {"ok": True, "captured_at": now, "effective_at": effective_at}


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
            cursor = conn.execute("SELECT snapshot_id FROM scan_progress WHERE slug=?", (slug,)).fetchone()
            last_id = cursor[0] if cursor else 0
            previous = conn.execute("SELECT * FROM spec_snapshots WHERE vehicle_slug=? AND id<=? "
                                    "ORDER BY id DESC LIMIT 1", (slug,last_id)).fetchone()
            for latest in conn.execute("SELECT * FROM spec_snapshots WHERE vehicle_slug=? AND id>? ORDER BY id",
                                       (slug,last_id)):
                for alert in analyze(latest, previous, rules):
                    legacy = conn.execute("SELECT 1 FROM alerts WHERE snapshot_id IS NULL AND vehicle_slug=? "
                                          "AND type=? AND old_value=? AND new_value=? AND created_at>=?",
                                          (slug,alert["type"],alert["old"],alert["new"],latest["captured_at"])).fetchone()
                    if legacy:
                        continue
                    conn.execute("INSERT INTO alerts(vehicle_slug,type,severity,message,old_value,new_value,"
                                 "created_at,status,effective_at,snapshot_id) VALUES(?,?,?,?,?,?,?,'new',?,?)",
                                 (slug,alert["type"],alert["severity"],alert["message"],alert["old"],alert["new"],
                                  now,latest["effective_at"],latest["id"]))
                    created.append(alert["message"])
                previous, last_id = latest, latest["id"]
            conn.execute("INSERT OR REPLACE INTO scan_progress VALUES(?,?)", (slug,last_id))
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
        "LEFT JOIN vehicles v ON v.slug=a.vehicle_slug WHERE a.effective_at>=? AND a.effective_at<? "
        "ORDER BY a.effective_at DESC,a.id DESC", (start.isoformat(), (end + timedelta(days=1)).isoformat())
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
            "SELECT COUNT(*), COALESCE(SUM(fixture),0) FROM spec_snapshots WHERE effective_at>=? AND effective_at<?",
            (start.isoformat(), (end + timedelta(days=1)).isoformat())
        ).fetchone()
    rows = "".join(f"<li><time>{escape(r['effective_at'])}</time> · {escape(r['vehicle_name'])}"
                   f"<p>{escape(r['message'])}</p></li>" for r in events)
    return (f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>竞品周报 · {end}</title>'
            '<style>body{max-width:48rem;margin:3rem auto;padding:0 1rem;font:16px/1.7 system-ui;'
            'color:#182739}li{margin:1rem 0}p{margin:.25rem 0}</style><main><h1>竞品周报</h1>'
            f'<p>{start} 至 {end}（按生效时间，含首尾）</p><p>采集及录入快照 {count} 条，其中样例 {samples} 条。'
            f'扫描产生预警 {len(events)} 条。</p><h2>价格与续航动态</h2>'
            + (f'<ul>{rows}</ul>' if rows else '<p>本期没有扫描产生的预警。</p>') + '</main></html>')


@app.get("/api/collect/runs")
def collect_runs(limit: int = Query(30, ge=1, le=200)):
    from sources import SOURCES
    from collector import expire_runs
    with closing(db()) as conn:
        expire_runs(conn)
        conn.commit()
        rows = conn.execute("SELECT * FROM collect_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        health = []
        for v in conn.execute("SELECT slug,name FROM vehicles WHERE status='active' ORDER BY name"):
            slug = v["slug"]
            last = conn.execute("SELECT * FROM collect_runs WHERE slug=? ORDER BY id DESC LIMIT 1", (slug,)).fetchone()
            success = conn.execute("SELECT MAX(finished_at) FROM collect_runs WHERE slug=? AND status='success' "
                                   "AND online=1", (slug,)).fetchone()[0]
            health.append({**dict(v), "configured": slug in SOURCES, "last_success": success,
                           "stale": not success or datetime.fromisoformat(success) < datetime.now()-timedelta(hours=48),
                           "latest": format_run(last) if last else None})
    return {"list": [format_run(r) for r in rows], "health": health}


def format_run(row):
    return {**dict(row), "fields": json.loads(row["fields"] or "{}")}


@app.post("/api/collect/{slug}/retry")
def retry_collect(slug: str):
    from collector import run
    from sources import SOURCES
    if slug not in SOURCES or get_vehicle(slug)["status"] != "active":
        raise HTTPException(404, "未找到可采集的在跟车型")
    return run([slug])[0]


class Subscription(BaseModel):
    vehicles: list[str] = Field(default_factory=list, max_length=200)
    min_severity: Literal["medium", "high"] = "medium"
    frequency: Literal["immediate", "daily"] = "immediate"
    webhook_url: HttpUrl | None = None


def subscription(conn):
    row = conn.execute("SELECT value FROM settings WHERE key='subscription'").fetchone()
    return Subscription.model_validate_json(row[0]) if row else Subscription()


@app.get("/api/subscription")
def read_subscription():
    with closing(db()) as conn:
        return subscription(conn)


@app.put("/api/subscription")
def save_subscription(payload: Subscription):
    with closing(db()) as conn:
        available = {r[0] for r in conn.execute("SELECT slug FROM vehicles WHERE status='active'")}
        if not set(payload.vehicles) <= available:
            raise HTTPException(422, "订阅包含不存在或已下架的车型")
        payload.vehicles = list(dict.fromkeys(payload.vehicles))
        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('subscription',?)",
                     (payload.model_dump_json(),))
        conn.commit()
    return payload


@app.get("/api/subscription/feed")
def subscription_feed(limit: int = Query(30, ge=1, le=200)):
    with closing(db()) as conn:
        spec = subscription(conn)
        items = []
        if spec.vehicles:
            marks = ",".join("?" for _ in spec.vehicles)
            sql = (f"SELECT a.*,v.name FROM alerts a JOIN vehicles v ON v.slug=a.vehicle_slug "
                   f"WHERE v.status='active' AND a.status!='ignored' AND a.vehicle_slug IN ({marks}) ")
            args = list(spec.vehicles)
            if spec.min_severity == "high":
                sql += "AND a.severity='high' "
            if spec.frequency == "daily":
                # 每日摘要在发现日结束后发布，保留最近七个完整自然日。
                today = date.today()
                sql += "AND a.created_at>=? AND a.created_at<? "
                args.extend([(today-timedelta(days=7)).isoformat(),today.isoformat()])
                sql = ("SELECT substr(created_at,1,10) AS day,name,vehicle_slug,COUNT(*) AS count FROM ("+
                       sql+") GROUP BY day,name,vehicle_slug ORDER BY day DESC,name LIMIT ?")
            else:
                sql += "ORDER BY a.created_at DESC,a.id DESC LIMIT ?"
            items = [dict(r) for r in conn.execute(sql, [*args,limit])]
    return {"frequency": spec.frequency, "list": items}


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")
