"""公开页面采集器：限频、标注来源、失败回退到基准值（fixture）。"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
import urllib.request
from datetime import datetime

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
        "INSERT INTO spec_snapshots(vehicle_slug,price_cny,range_km,config_json,captured_at,source_url,fixture)"
        " VALUES(?,?,?,?,?,?,?)",
        (slug, price, range_km, None, now, source_url, int(fixture)),
    )
    conn.execute("UPDATE vehicles SET price_cny=?, updated_at=? WHERE slug=?", (price, now, slug))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--online", action="store_true", help="尝试访问公开页面；默认仅使用基准值")
    ap.add_argument("--only", help="仅采集指定 slug，逗号分隔")
    args = ap.parse_args()
    init_db()
    slugs = {s["slug"] for s in SEED}
    targets = [s for s in SEED if not args.only or s["slug"] in args.only.split(",")]
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    for seed in targets:
        price, source, fixture = seed["price_cny"], seed["source_url"], True
        if args.online:
            try:
                html = fetch(seed["source_url"])
                got = parse_price(html)
                if got:
                    price, fixture = got, False
                time.sleep(INTERVAL_SECONDS)
            except Exception as exc:  # 网络/反爬失败 → 保留基准值
                print(f"[warn] {seed['slug']} fetch failed: {exc}")
        insert_snapshot(conn, seed["slug"], price, seed["range_km"], source, fixture)
        print(json.dumps({"slug": seed["slug"], "price": price, "fixture": fixture}, ensure_ascii=False))
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main()
