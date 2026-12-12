"""Regression tests for the public daily quote update path."""

import json
from types import SimpleNamespace

import httpx
import pytest

from quant_workbench_app import swine_market_quotes as market


def test_discovery_uses_the_quoted_product_even_without_price_in_commentary():
    pages = {
        "/zhuru/index.html": """
            <a href="/zhuru/20261212/1.html">全国各省市猪肉价格，白条猪肉价格回暖</a>
            <a href="/zhuru/20261212/2.html">全国各省市白条猪肉批发均价报价表，供给仍充足</a>
            <a href="/zhuru/20261213/3.html">全国各省市白条猪肉价格</a>
            <a href="/zhuru/20261131/4.html">全国各省市白条猪肉价格</a>
            <a href="https://example.org/zhuru/20261211/5.html">全国各省市白条猪肉价格</a>""",
        "/siliao/index.html": """
            <a href="/siliao/20261212/6.html">全国各省市豆粕价格行情，玉米价格如何？</a>
            <a href="/siliao/20261212/7.html">全国各省市玉米价格行情</a>""",
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=pages.get(request.url.path, "")))
    with httpx.Client(transport=transport) as client:
        assert market.discover(client, "2026-12-12") == {"2026-12-12": {
            "pork": market.SITE + "zhuru/20261212/2.html",
            "soymeal": market.SITE + "siliao/20261212/6.html",
            "corn": market.SITE + "siliao/20261212/7.html",
        }}


@pytest.fixture
def feed(tmp_path, monkeypatch):
    monkeypatch.setattr(market, "MARKET_ROOT", tmp_path)
    monkeypatch.setattr(market, "legacy_snapshot", lambda: None)
    day = market.datetime.now(market.SHANGHAI).date().isoformat()
    boundary = tmp_path / "provinces.geojson"
    boundary.touch()
    monkeypatch.setattr(market, "boundary_path", lambda: boundary)
    previous = (market.date.fromisoformat(day) - market.timedelta(days=1)).isoformat()
    state = SimpleNamespace(day=day, previous=previous, malformed=False, offline=False)
    articles = {
        f"/{section}/{stamp.replace('-', '')}/{index}.html": (section, label, unit, stamp)
        for stamp in [previous, day]
        for index, (section, label, _, unit) in enumerate(market.SERIES.values(), 1)
    }

    def response(request):
        path = request.url.path
        if state.offline:
            raise httpx.ConnectError("offline", request=request)
        if path.endswith("/index.html"):
            return httpx.Response(200, text="".join(
                f'<a href="{url}">全国各省市{label}价格</a>'
                for url, (section, label, _, _) in articles.items()
                if path == f"/{section}/index.html"
            ))
        _, label, unit, stamp = articles[path]
        if state.malformed and label == "豆粕":
            unit = "元/公斤"
        rows = "".join(
            f"<tr><td>{name}</td><td>10</td><td>9</td><td>1</td><td>1</td></tr>"
            for name in sorted(market.PROVINCES)
        )
        return httpx.Response(200, text=f"<p>单位：{unit}</p><table><tr>"
                              f"<th>省市</th><th>{stamp}</th><th>上月</th>"
                              f"<th>较昨日涨跌</th><th>较上月涨跌</th></tr>{rows}</table>")

    client = httpx.Client
    monkeypatch.setattr(market.httpx, "Client", lambda **kwargs: client(
        transport=httpx.MockTransport(response), **kwargs))
    with httpx.Client() as source:
        links = market.discover(source, day)[previous]
        market.archive_day(source, previous, links, market.datetime.now(market.SHANGHAI))
    return state


def test_complete_valid_update_is_atomic_and_recoverable(tmp_path, feed):
    day = feed.day
    snapshot, status = market.refresh_market()
    assert "已核对" in status
    assert set(snapshot["quotes"]) == set(market.SERIES)
    assert len(list((tmp_path / day).glob("*.html"))) == 4
    for series in snapshot["quotes"].values():
        raw = (tmp_path / day / series["archive"]).read_bytes()
        assert market.sha256(raw).hexdigest() == series["sha256"]
        assert len(series["prices"]) == 31

    # A previous complete day with the same prices contradicts the source change.
    snapshot, status = market.refresh_market()
    assert len(snapshot["day_change_checked"]) == 4
    assert "日涨跌31省待核" in status
    assert len(list((tmp_path / day).glob("*.html"))) == 4

    saved = (tmp_path / day / "snapshot.json").read_bytes()
    feed.malformed = True
    snapshot, status = market.refresh_market()
    assert snapshot is None and "豆粕单位" in status
    assert (tmp_path / day / "snapshot.json").read_bytes() == saved

    feed.offline = True
    snapshot, status = market.refresh_market()
    assert snapshot is None and "访问失败" in status
    assert market.archived_snapshot()["date"] == day


def test_misdated_previous_snapshot_cannot_verify_changes(tmp_path, feed):
    market.refresh_market()
    (tmp_path / feed.previous / "snapshot.json").write_bytes((tmp_path / feed.day / "snapshot.json").read_bytes())
    snapshot, status = market.refresh_market()
    assert "无前日报价" in status
    assert snapshot["day_change_checked"] == [] and not snapshot["warnings"]


@pytest.mark.parametrize("damage", [
    {"quotes": None}, {"quotes": {key: {} for key in market.SERIES}}, {"checked_at": "invalid"},
])
def test_bad_snapshot_falls_back_to_previous_day(tmp_path, feed, damage):
    snapshot, _ = market.refresh_market()
    path = tmp_path / feed.day / "snapshot.json"
    path.write_text(json.dumps(snapshot | damage), encoding="utf8")
    assert market.archived_snapshot()["date"] == feed.previous


@pytest.mark.parametrize("damage", ["missing", "hash", "price", "unit", "url"])
def test_damaged_source_or_quote_recovers_on_refresh(tmp_path, feed, damage):
    snapshot, _ = market.refresh_market()
    quote = snapshot["quotes"]["hog"]
    folder = tmp_path / feed.day
    source = folder / quote["archive"]
    if damage == "missing":
        source.unlink()
    elif damage == "hash":
        source.write_bytes(source.read_bytes() + b" ")
    elif damage == "price":
        quote["prices"]["北京"]["price"] = 15
    elif damage == "unit":
        quote["unit"] = "元/吨"
    elif damage == "url":
        quote["url"] = "https://example.org/"
    (folder / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf8")
    assert market.archived_snapshot()["date"] == feed.previous
    recovered, _ = market.refresh_market()
    assert recovered["date"] == feed.day
    assert market.archived_snapshot() == recovered
