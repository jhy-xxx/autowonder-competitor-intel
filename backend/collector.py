"""按在册版本采集官网字段，逐字段记录证据。"""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
import json
import sqlite3
import time
from uuid import uuid4

from app import DB_PATH, init_db
from sources import SOURCES, PARSERS, fetch


def stamp():
    return datetime.now().isoformat(timespec="seconds")


def collect(conn, slug, online):
    url, version = SOURCES[slug]
    vehicle = conn.execute("SELECT * FROM vehicles WHERE slug=? AND status='active'", (slug,)).fetchone()
    if not vehicle:
        return "skipped", "车型未在跟踪", {}
    evidence = {}
    if online:
        content = fetch(url)
        now = stamp()
        values = PARSERS[slug](content)
        if not any(values):
            raise ValueError("官方响应未提供可绑定当前版本的价格或 CLTC 纯电续航")
    else:
        now = stamp()
        values = (None, None)
    conn.execute("BEGIN IMMEDIATE")
    vehicle = conn.execute("SELECT * FROM vehicles WHERE slug=? AND status='active'", (slug,)).fetchone()
    latest = conn.execute("SELECT fixture FROM spec_snapshots WHERE vehicle_slug=? ORDER BY id DESC LIMIT 1",
                          (slug,)).fetchone()
    if not vehicle or (not online and latest and not latest["fixture"]):
        return "skipped", "已下架或已有非样例值", {}
    for field, parsed in zip(("price_cny", "range_km"), values):
        evidence[field] = {"value": parsed if parsed else vehicle[field],
                           "status": "parsed" if parsed else "carried", "version": version}
        if parsed:
            evidence[field].update(source_url=url, captured_at=now, parser=f"{slug}/1")
    price, distance = (item["value"] for item in evidence.values())
    conn.execute("INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,captured_at,source_url,fixture,"
                 "origin,evidence_json) VALUES(?,?,?,?,?,?,?,?)",
                 (slug, price, distance, now, url, int(not online), "official" if online else "sample",
                  json.dumps(evidence, ensure_ascii=False)))
    conn.execute("UPDATE vehicles SET price_cny=?,range_km=?,updated_at=? WHERE slug=?", (price,distance,now,slug))
    return ("success" if online else "skipped"), ("" if online else "离线样例"), evidence


def expire_runs(conn):
    cutoff = (datetime.now()-timedelta(minutes=10)).isoformat(timespec="seconds")
    conn.execute("UPDATE collect_runs SET status='failed',error='任务中断或超时',finished_at=?,"
                 "elapsed_ms=CAST((julianday(?) - julianday(started_at))*86400000 AS INTEGER) "
                 "WHERE status='running' AND started_at<?", (stamp(), stamp(), cutoff))


def run(slugs, online=True):
    batch = uuid4().hex
    results = []
    with closing(sqlite3.connect(DB_PATH, timeout=20)) as conn:
        conn.row_factory = sqlite3.Row
        for slug in slugs:
            start = time.monotonic()
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                expire_runs(conn)
                busy = conn.execute("SELECT 1 FROM collect_runs WHERE slug=? AND status='running'", (slug,)).fetchone()
                run_id = conn.execute("INSERT INTO collect_runs(batch,slug,online,started_at,status) VALUES(?,?,?,?,?)",
                                      (batch, slug, int(online), stamp(), "skipped" if busy else "running")).lastrowid
            try:
                if busy:
                    status, error, fields = "skipped", "该车型已有采集任务", {}
                else:
                    status, error, fields = collect(conn, slug, online)
            except Exception as exc:
                conn.rollback()
                status, error, fields = "failed", str(exc)[:400], {}
            elapsed = round((time.monotonic()-start)*1000)
            # 业务值与成功状态一并提交，读取方不会看到半次成功的采集。
            with conn:
                conn.execute("UPDATE collect_runs SET finished_at=?,status=?,elapsed_ms=?,error=?,fields=? WHERE id=?",
                             (stamp(), status, elapsed, error, json.dumps(fields, ensure_ascii=False), run_id))
            results.append(dict(id=run_id, batch=batch, slug=slug, status=status, error=error,
                                fields=fields, elapsed_ms=elapsed))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--online", action="store_true")
    ap.add_argument("--only", help="逗号分隔的车型标识")
    args = ap.parse_args()
    targets = list(dict.fromkeys(args.only.split(","))) if args.only else list(SOURCES)
    if set(targets) - SOURCES.keys():
        ap.error("未配置该车型来源")
    init_db()
    for row in run(targets, args.online):
        print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
