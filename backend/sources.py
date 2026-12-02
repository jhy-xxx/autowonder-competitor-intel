"""在册版本的官方来源；未识别字段不能从其他版本或综合续航补齐。"""
import io
import json
import re
import time
from decimal import Decimal
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from urllib.robotparser import RobotFileParser

UA = "CompetitorIntelBot/1.3"
SOURCES = {
    "model-y": ("https://www.tesla.cn/modely/design", "Model Y 当前后轮驱动版 · 默认轮圈"),
    "su7": ("https://s1.xiaomiev.com/activity-outer-assets/0328/env/SU7%E5%8F%82%E6%95%B0%E9%85%8D%E7%BD%AE%E8%A1%A8.pdf", "小米 SU7 首发标准版"),
    "es6": ("https://vomtools.nio.com/v2/config-table/configList?carType=ES6&wv=do", "蔚来 ES6 75 kWh"),
    "l6": ("https://ir.lixiang.com/news-releases/news-release-details/li-auto-inc-launches-li-l6-five-seat-premium-family-suv", "理想 L6 首发 Pro"),
    "m7": ("https://aito.auto/news/m7-new-launch-20230912/", "问界新 M7 Plus 五座后驱"),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_url(url):
    opener = build_opener(NoRedirect())
    with opener.open(Request(url, headers={"User-Agent": UA}), timeout=12) as response:
        data = response.read(4_000_001)
        if len(data) > 4_000_000:
            raise ValueError("页面超出读取上限")
        return data if data.startswith(b"%PDF-") else data.decode("utf-8", "replace")


def fetch(url):
    parts = urlsplit(url)
    robots = RobotFileParser()
    try:
        policy = read_url(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except HTTPError as exc:
        if exc.code not in (404, 410):
            raise ValueError(f"robots.txt HTTP {exc.code}") from exc
        policy = ""
    robots.parse(policy.splitlines())
    if not robots.can_fetch(UA, url):
        raise ValueError("robots.txt 禁止访问")
    rate = robots.request_rate(UA)
    time.sleep(max(3, robots.crawl_delay(UA) or 0, rate.seconds/rate.requests if rate else 0))
    return read_url(url)


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def visible(html):
    parser = VisibleText()
    parser.feed(html)
    return " ".join(" ".join(parser.parts).split())


def matched(text, pattern, factor=1):
    match = re.search(pattern, text, re.I)
    if match:
        value = Decimal(match[1].replace(",", "").replace(" ", "")) * factor
        return int(value) if value > 0 and value == int(value) else None
    return None


def tesla(page):
    for match in re.finditer(r'"\$MTY\w+"\s*:\s*(?=\{)', page):
        trim, _ = json.JSONDecoder().raw_decode(page[match.end():])
        if trim.get("group") != "TRIM" or trim.get("name") != "Model Y 后轮驱动版":
            continue
        price = next((p["value"] for p in trim["pricing"] if p["type"] == "base_plus_trim"
                      and p["context"] == "CNY"), None)
        specs = trim.get("lexicon_specs", {})
        distance = specs.get("range") if "CLTC" in str(specs.get("range_units_override")) else None
        return price, distance
    return None, None


def xiaomi(page):
    from pypdf import PdfReader
    if not isinstance(page, bytes):
        return None, None
    text = PdfReader(io.BytesIO(page)).pages[0].extract_text().replace(" ", "")
    if "SU7SU7ProSU7Max" not in text:
        return None, None
    # 首行三列依次为标准、Pro、Max，各列恰为三位整数。
    distance = matched(text, r"CLTC续航里程（km）(\d{3})\d{6}(?!\d)")
    return None, distance


def nio(page):
    text = visible(page)
    # 未确定轮圈时不从区间任取一个值，也不使用电池租用价。
    price = matched(text, r"ES6\s*75\s*kWh\s*整车购买价\s*[¥￥]\s*([\d,]+)")
    distance = matched(text, r"ES6\s*75\s*kWh\s*CLTC续航里程\s*(\d+)\s*km")
    return price, distance


def ideal(page):
    text = visible(page)
    price = matched(text, r"Li L6 will offer Pro and Max trims at retail prices of RMB([\d,]+)")
    distance = matched(text, r"CLTC range of ([\d,]+) kilometers under EV mode") if price else None
    return price, distance


def aito(page):
    text = visible(page)
    price = matched(text, r"M7 Plus 五座后驱版\s*([\d.]+)\s*万元", 10000)
    distance = None
    if price and "续航为后驱版满油满电 CLTC" in text:
        distance = matched(text, r"CLTC 工况下，问界 新M7 综合续航 [\d ]+km\s*\d*\s*，纯电续航 (\d+) km")
    return price, distance


PARSERS = {"model-y": tesla, "su7": xiaomi, "es6": nio, "l6": ideal, "m7": aito}
