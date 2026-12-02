"""公开页面采集器：限频、标注来源、失败保留最近记录。"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
import urllib.request
from datetime import datetime
from contextlib import closing

from app import DB_PATH, SEED, init_db

UA = "CompetitorIntelBot/1.0 (+local research; contact: admin@localhost)"
INTERVAL_SECONDS = 1.0


def fetch(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def parse_price(html: str) -> int | None:
    """从页面中粗提取价格（万元 → 元）；无法识别返回 None。"""
    import re

    patterns = [
        r"(\d{2}\.\d{2})\s*万",
        r'"price"\s*:\s*(\d{5,6})',
    ]
    for pat in patterns:
        m = re.search(pat, html)
        if m:
            raw = float(m.group(1))
            return int(raw * 10000) if raw < 1000 else int(raw)
    return None


def insert_snapshot(conn: sqlite3.Connection, slug: str, price: int, range_km: int,
                    source_url: str, fixture: bool) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture,origin)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (slug, price, range_km, None, now, source_url, int(fixture), "sample" if fixture else "page_price"),
    )
    conn.execute("UPDATE vehicles SET price_cny=?, updated_at=? WHERE slug=?", (price, now, slug))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--online", action="store_true", help="尝试访问公开页面；默认仅使用基准值")
    ap.add_argument("--only", help="仅采集指定 slug，逗号分隔")
    args = ap.parse_args()
    init_db()
    targets = [s for s in SEED if not args.only or s["slug"] in args.only.split(",")]
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        for seed in targets:
            slug, source = seed["slug"], seed["source_url"]
            price = seed["price_cny"]
            if args.online:
                try:
                    price = parse_price(fetch(source))
                    if not price:
                        raise ValueError("页面未识别到价格")
                except (OSError, ValueError) as exc:
                    print(f"[warn] {slug} 采集失败，保留原值：{exc}")
                    continue
                finally:
                    time.sleep(INTERVAL_SECONDS)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                vehicle = conn.execute("SELECT * FROM vehicles WHERE slug=? AND status='active'", (slug,)).fetchone()
                if not vehicle:
                    continue
                if not args.online:
                    latest = conn.execute("SELECT fixture FROM spec_snapshots WHERE vehicle_slug=? "
                                          "ORDER BY captured_at DESC,id DESC LIMIT 1", (slug,)).fetchone()
                    if latest and not latest["fixture"]:
                        continue
                    price = vehicle["price_cny"]
                insert_snapshot(conn, slug, price, vehicle["range_km"], source, not args.online)
            print(json.dumps({"slug": slug, "price": price, "fixture": not args.online}, ensure_ascii=False))


if __name__ == "__main__":
    main()
