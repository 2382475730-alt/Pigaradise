"""Track public Yangzhu360 daily quotes while the desktop app is open."""

import json
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin, urlsplit

import httpx

from .paths import PROJECT, RUNTIME, SETTINGS, read_json
from .swine_quote_table import parse_quotes

SITE = "https://www.yangzhu360.com/"
MAP_URL = "https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json"
MARKET_ROOT = RUNTIME / "research/swine_market_quotes"
SHANGHAI = timezone(timedelta(hours=8))
INTERVAL_MS = 30 * 60 * 1000
SERIES = {
    "hog": ("shengzhu", "外三元生猪", r"外三元(?:生猪)?价格", "元/公斤"),
    "pork": ("zhuru", "白条猪肉", r"白条猪肉(?:批发均价报价表|价格)", "元/公斤"),
    "corn": ("siliao", "玉米", r"玉米价格", "元/吨"),
    "soymeal": ("siliao", "豆粕", r"豆粕价格", "元/吨"),
}
PROVINCES = {
    "北京", "天津", "河北", "山西", "内蒙古", "辽宁", "吉林", "黑龙江", "上海", "江苏", "浙江",
    "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南", "广东", "广西", "海南", "重庆",
    "四川", "贵州", "云南", "西藏", "陕西", "甘肃", "青海", "宁夏", "新疆",
}


class ArticleLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.current = (dict(attrs).get("href", ""), [])

    def handle_data(self, data):
        if self.current is not None:
            self.current[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            href, parts = self.current
            self.links.append((href, "".join(parts)))
            self.current = None


def article_day(url, category):
    try:
        parsed = urlsplit(url)
        match = re.fullmatch(rf"/{category}/(\d{{8}})/\d+\.html", parsed.path)
        if parsed.scheme == "https" and parsed.netloc == urlsplit(SITE).netloc and match:
            return date.fromisoformat(match[1]).isoformat()
    except ValueError:
        pass
    return None


def discover(client, today):
    found = {}
    for category in dict.fromkeys(series[0] for series in SERIES.values()):
        response = client.get(urljoin(SITE, f"{category}/index.html"))
        response.raise_for_status()
        index = ArticleLinks()
        index.feed(response.text)
        for href, title in index.links:
            if not href:
                continue
            url = urljoin(SITE, href)
            day = article_day(url, category)
            if not day or day > today:
                continue
            # The commentary after the headline can mention other commodities.
            headline = re.split(r"[,，。！？!?]", re.sub(r"\s+", "", title), maxsplit=1)[0]
            for key, (section, _, pattern, _) in SERIES.items():
                if category == section and re.search(rf"全国(?:各省市)?{pattern}", headline):
                    found.setdefault(day, {}).setdefault(key, url)
    return found


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class QuoteError(ValueError):
    """A quotation failed a source check."""


def read_prices(raw, day, key):
    _, label, _, unit = SERIES[key]
    plain = re.sub(r"<[^>]+>", "", raw.decode("utf-8"))
    if not re.search(rf"单位\s*[：:]\s*{re.escape(unit)}", plain):
        raise QuoteError(f"{label}单位无法核对")
    prices = parse_quotes(raw, day)
    if set(prices) != PROVINCES:
        raise QuoteError(f"{label}省份覆盖异常（{len(prices)} 条）")
    return prices


def load_snapshot(path, *, legacy=False):
    """Only use prices that can be reproduced from their archived source tables."""
    data = read_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("quotes"), dict):
        return None
    try:
        day = date.fromisoformat(data["date"]).isoformat()
        if day != data["date"] or day > datetime.now(SHANGHAI).date().isoformat():
            return None
        if not legacy and path.parent.name != day:
            return None
        if not legacy or "checked_at" in data:
            datetime.fromisoformat(data["checked_at"])
        expected = {"pork", "hog"} if legacy else set(SERIES)
        if set(data["quotes"]) != expected or data["provider"] != "猪好多数据":
            return None
        for key, item in data["quotes"].items():
            section, label, _, unit = SERIES[key]
            if not isinstance(item, dict) or item.get("unit", data.get("unit") if legacy else None) != unit:
                return None
            if not isinstance(item["label"], str) or not item["label"].startswith(label):
                return None
            if not isinstance(item["url"], str) or article_day(item["url"], section) != day:
                return None
            digest = item["sha256"]
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                return None
            filename = f"{key}.html" if legacy else f"{key}_{digest}.html"
            if item["archive"] != filename:
                return None
            raw = (path.parent / filename).read_bytes()
            if sha256(raw).hexdigest() != digest or read_prices(raw, day, key) != item["prices"]:
                return None
    except (KeyError, TypeError, ValueError, OSError):
        return None
    return data


def archived_snapshot():
    for path in sorted(MARKET_ROOT.glob("????-??-??/snapshot.json"), reverse=True):
        if (data := load_snapshot(path)) is not None:
            return data
    return None


def boundary_path():
    configured = PROJECT / SETTINGS.get("swine_provincial_quotes_root", "") / "provinces.geojson"
    return configured if configured.is_file() else MARKET_ROOT / "provinces.geojson"


def legacy_snapshot():
    root = PROJECT / SETTINGS.get("swine_provincial_quotes_root", "")
    return load_snapshot(root / "quotes.json", legacy=True)


def check_changes(key, prices, yesterday):
    previous = yesterday.get("quotes", {}).get(key, {}).get("prices", {})
    tolerance = 1 if key in {"corn", "soymeal"} else .01
    return [
        name for name, row in prices.items()
        if name in previous
        and abs(row["price"] - previous[name]["price"] - row["day_change"]) > tolerance + 1e-8
    ]


def archive_day(client, day, links, now, current=None):
    """Publish a day only after all four tables have passed the same checks."""
    previous_day = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    yesterday = load_snapshot(MARKET_ROOT / previous_day / "snapshot.json") or {}
    if not yesterday and (legacy := legacy_snapshot()) and legacy["date"] == previous_day:
        yesterday = legacy
    existing = current["quotes"] if current and day == current["date"] else {}
    quotes, documents, warnings = {}, {}, []
    for key, (section, label, _, unit) in SERIES.items():
        url = links[key]
        if article_day(url, section) != day:
            raise QuoteError(f"{label}原文日期或栏目异常")
        response = client.get(url)
        response.raise_for_status()
        raw = response.content
        prices = read_prices(raw, day, key)
        mismatches = check_changes(key, prices, yesterday)
        if mismatches:
            warnings.append(f"{label}日涨跌{len(mismatches)}省待核")
        old = existing.get(key)
        # Corrections to last month's columns do not affect today's price or daily change.
        checksum = sha256(raw).hexdigest()
        if old and old["sha256"] == checksum and old["url"] == url:
            quotes[key] = old
            continue
        archive = f"{key}_{checksum}.html"
        documents[archive] = raw
        quotes[key] = {"label": label, "unit": unit, "url": url, "prices": prices,
                       "sha256": checksum, "archive": archive}
    snapshot = {"date": day, "provider": "猪好多数据", "quotes": quotes,
                "checked_at": now.isoformat(timespec="seconds"),
                "day_change_checked": sorted(yesterday.get("quotes", {})),
                "warnings": warnings}
    for archive, raw in documents.items():
        target = MARKET_ROOT / day / archive
        if not target.exists() or target.read_bytes() != raw:
            atomic_write(target, raw)
    atomic_write(MARKET_ROOT / day / "snapshot.json", json.dumps(
        snapshot, ensure_ascii=False, indent=2).encode("utf-8"))
    return snapshot


def refresh_market():
    now = datetime.now(SHANGHAI)
    today = now.date().isoformat()
    checked = now.strftime("%m-%d %H:%M")
    current = archived_snapshot()

    def failure(reason):
        return None, f"{checked} 检查 · {reason}"

    try:
        with httpx.Client(timeout=10, headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=False) as client:
            available = discover(client, today)
            day = max((day for day, links in available.items() if set(links) == set(SERIES)), default=None)
            if day is None or (current and day < current["date"]):
                return failure("未找到完整的新报价")
            if current is None and (legacy := legacy_snapshot()) and day < legacy["date"]:
                return failure("来源列表早于本地快照")
            snapshot = archive_day(client, day, available[day], now, current)
    except httpx.HTTPError:
        return failure("报价网站访问失败")
    except QuoteError as exc:
        return failure(str(exc))
    except (UnicodeError, ValueError, OSError):
        return failure("报价解析或保存失败")

    if not boundary_path().is_file():
        try:
            response = httpx.get(MAP_URL, timeout=10)
            response.raise_for_status()
            if len(response.json().get("features", [])) < 34:
                raise ValueError("Incomplete boundaries")
            atomic_write(boundary_path(), response.content)
        except (httpx.HTTPError, ValueError, OSError):
            return snapshot, "已更新报价，底图暂不可用"
    status = "已核对" if day == today else "今日四项报价尚未齐全"
    if snapshot["warnings"]:
        status = "，".join([status, *snapshot["warnings"]])
    if not snapshot["day_change_checked"]:
        status += " · 无前日报价"
    return snapshot, status
