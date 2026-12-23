"""可单独使用的公开趋势采集器，Python 3.9+，无第三方依赖。"""

from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import html
import json
import re
from typing import NamedTuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from .ideas import localize, suggest_visual

__all__ = ["fetch_trends", "search_links", "suggest_visual"]

_LANG = {"US": "en", "GB": "en", "DE": "de", "JP": "ja"}
_TIMEOUT = 5
_MAX_BYTES = 2 * 1024 * 1024
# 限制多次刷新时的总并发量。未完成的请求在本轮截止时不再阻塞调用方。
_POOL = ThreadPoolExecutor(max_workers=12, thread_name_prefix="radar")


class _Source(NamedTuple):
    name: str
    url: str
    kind: str
    scope: str
    term: str = ""
    limit: int = 8
    topic: str = ""


def _normalize(market, query):
    market = str(market).strip().upper()
    if market not in _LANG:
        raise ValueError("市场须为 US、GB、DE 或 JP")
    if not isinstance(query, str):
        raise ValueError("请输入文本关键词")
    query = " ".join(query.split())
    if len(query) > 120:
        raise ValueError("搜索词最多 120 个字符")
    return market, query, localize(market, query)


def _url(base, **params):
    return base + "?" + urlencode(params)


def search_links(market="US", query=""):
    """构造可直接跳转的人工核查入口，不代表这些平台已被采集。"""
    market, query, term = _normalize(market, query)
    sample = term or "product reveal"
    links = [
        ("TikTok 热门标签", _url("https://ads.tiktok.com/creative/creativeCenter/trends/hashtag",
                              region=market, period=7)),
        ("TikTok 视频", _url("https://www.tiktok.com/search/video", q=sample)),
        ("YouTube Shorts", _url("https://www.youtube.com/results",
                               search_query=sample + " #shorts", gl=market)),
        ("X", _url("https://x.com/search", q=sample, f="live")),
        ("Reddit", _url("https://www.reddit.com/search/", q=sample, sort="hot")),
        ("Facebook 广告库", _url("https://www.facebook.com/ads/library/",
                              active_status="active", ad_type="all", country=market,
                              q=sample, search_type="keyword_unordered")),
        ("Google Trends", _url("https://trends.google.com/trends/explore",
                                geo=market, q=term, date="now 7-d") if term else
         _url("https://trends.google.com/trending", geo=market)),
    ]
    return [{"name": name, "url": url} for name, url in links]


def _sources(market, term):
    lang = _LANG[market]

    def news(q=""):
        params = {"q": q} if q else {}
        params.update(hl=lang + "-" + market, gl=market, ceid=market + ":" + lang)
        return _url("https://news.google.com/rss" + ("/search" if q else ""), **params)

    def videos(q="", topic=""):
        params = {"fields": "created_time,explicit,id,title,views_total",
                  "limit": 35, "family_filter": "true"}
        if q:
            params.update(search=q, sort="relevance", timeframe=90 * 86400)
        else:
            params.update(country=market.lower(), sort="trending")
        name = "Dailymotion" + (" · " + topic if topic else "")
        return _Source(name, _url("https://api.dailymotion.com/videos", **params),
                       "video", "GLOBAL" if q else market, q, 2 if topic else 12 if q else 8, topic)

    if term:
        return [
            videos(term),
            _Source("Google News", news(term + " when:30d"), "news", market, term, 12),
        ]
    # 同时提供一组与首个演示品类相关的选题，明确区分热搜和定向搜索。
    focus_terms = ["户外", "徒步", "运动水壶", "蹦极", "飞车", "滑雪", "露营"]
    focus = " OR ".join('"' + localize(market, w) + '"' for w in focus_terms)
    return [
        _Source("Google Trends", _url("https://trends.google.com/trending/rss", geo=market), "trend", market),
        _Source("Google News · 户外", news(focus + " when:7d"), "news", market),
        videos(),
        _Source("Bluesky", "https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends?limit=10", "social", "GLOBAL"),
        _Source("Google News", news(), "news", market),
        # 全球动作样例独立于地区热榜，始终使用英语，明确标记为 GLOBAL。
        *(videos(localize("US", topic), topic) for topic in ("蹦极", "飞车", "转场")),
    ]


def _read(url):
    req = Request(url, headers={"User-Agent": "ProductRadar/1.0",
                                "Accept": "application/rss+xml, application/xml, application/json"})
    with urlopen(req, timeout=_TIMEOUT) as response:
        body = response.read(_MAX_BYTES + 1)
    if len(body) > _MAX_BYTES:
        raise ValueError("source exceeded size limit")
    return body


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(html.unescape(value).split())[:320]


def _utc(value):
    """按来源解析时间，未知或无法确认时区时缺省，不用抓取时间代替。"""
    try:
        if isinstance(value, (float, int)) and value > 0:
            dt = datetime.fromtimestamp(value, timezone.utc)
        elif isinstance(value, str) and re.match(r"^\d{4}-", value):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        elif isinstance(value, str):
            dt = parsedate_to_datetime(value)
        else:
            return None
        if not dt or dt.tzinfo is None:
            return None
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except (ValueError, TypeError, OverflowError, OSError, IndexError):
        return None


def _rss(data, market, kind):
    if b"<!ENTITY" in data or b"<!DOCTYPE" in data:
        raise ValueError("unexpected DTD")
    doc = ET.fromstring(data)
    channel = doc.find("channel")
    if channel is None:
        raise ValueError("expected RSS")
    for entry in channel.findall("item"):
        title = _text(entry.findtext("title"))
        if kind == "trend":
            url = _url("https://trends.google.com/trends/explore",
                       geo=market, q=title, date="now 7-d")
            traffic = _text(entry.findtext("{*}approx_traffic"))
            yield title, url, entry.findtext("pubDate"), (traffic + " 搜索" if traffic else ""), ""
        else:
            publisher = _text(entry.findtext("source"))
            if publisher:
                title = title.removesuffix(" - " + publisher)
            url = (entry.findtext("link") or "").strip()
            if urlsplit(url).scheme == "https" and urlsplit(url).netloc == "news.google.com":
                yield title, url, entry.findtext("pubDate"), "", publisher


def _number(value, suffix):
    if isinstance(value, int) and value >= 0:
        return f"{value:,} {suffix}"
    return ""


def _json_feed(data, kind):
    doc = json.loads(data)
    rows = doc["list" if kind == "video" else "trends"]
    if not isinstance(rows, list):
        raise ValueError("expected list")
    for row in rows:
        if kind == "video":
            key = row.get("id", "")
            if row.get("explicit") or not re.fullmatch("[a-zA-Z0-9]+", key):
                continue
            title = _text(row.get("title"))
            url = "https://www.dailymotion.com/video/" + key
            yield title, url, row.get("created_time"), _number(row.get("views_total"), "播放"), ""
        else:
            title = _text(row.get("displayName"))
            path = row.get("link") or ""
            if re.fullmatch(r"/profile/[a-zA-Z0-9:._-]+/feed/[a-zA-Z0-9_-]+", path):
                url = "https://bsky.app" + path
            else:
                url = _url("https://bsky.app/search", q=title)
            yield title, url, row.get("startedAt"), _number(row.get("postCount"), "帖"), ""


def _matches(title, term, kind):
    """全文搜索可能仅命中描述。标题也须包含关键词，允许常见英文变体。"""
    if not term:
        return True
    lower = title.casefold()
    if term.casefold() == "bungee jumping":
        return bool(re.search(r"bung(?:ee|y)[\s-]*jump", lower))
    if term.casefold() == "video transition":
        if kind == "news":
            return "video transition" in lower
        return "transition" in lower and "transition to" not in lower and bool(re.search(
            r"video|fashion|smooth|clean|clip|edit|style|outfit|makeup|cosplay|product|camera|"
            r"vfx|challenge|tutorial|trend|reveal|reel|shorts|#transition|^transitions?$", lower))
    if term.casefold() == "car stunt" and re.search(r"\blevel\s*\d+", lower):
        return False  # 同名游戏关卡录像
    terms = re.findall(r"\w+", term.casefold())
    return all(word in lower for word in terms) if terms else term in title


def _fetch(source):
    kind, market = source.kind, source.scope
    data = _read(source.url)
    if kind in ("trend", "news"):
        rows = _rss(data, market, kind)
    else:
        rows = _json_feed(data, kind)
    items = []
    for title, url, published, metric, publisher in rows:
        if not title or not _matches(title, source.term, kind):
            continue
        visual = suggest_visual(title)
        if source.topic and source.topic not in visual["visual"]:
            continue
        uid = sha256((market + "\n" + url).encode()).hexdigest()[:16]
        item = dict(id=uid, title=title, source=source.name, publisher=publisher or source.name,
                    url=url, published_at=_utc(published), metric=metric, market=market,
                    kind=kind, **visual)
        items.append(item)
    if source.term or source.name.endswith("户外"):
        items.sort(key=lambda i: i["published_at"] or "", reverse=True)
    items.sort(key=lambda i: bool(i["visual"]), reverse=True)
    return items


def _error(exc):
    if isinstance(exc, HTTPError):
        if exc.code in (401, 403, 429):
            return f"访问受限（HTTP {exc.code}）"
        return f"来源请求失败（HTTP {exc.code}）"
    if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
        return "请求超时"
    if isinstance(exc, (URLError, OSError)):
        return "无法连接来源"
    return "来源格式异常或需要登录"


def fetch_trends(market="US", query=""):
    """并行采集公开信息，返回 JSON 可序列化的字典。失败来源单独报告。"""
    market, query, term = _normalize(market, query)
    sources = _sources(market, term)
    jobs = [_POOL.submit(_fetch, src) for src in sources]
    done, _ = wait(jobs, timeout=_TIMEOUT + 0.5)
    statuses, items, seen = [], [], set()
    for source, job in zip(sources, jobs):
        error, count = "", 0
        if job not in done:
            job.cancel()
            error = "请求超时"
        elif job.exception() is not None:
            error = _error(job.exception())
        else:
            for item in job.result():
                key = item["title"].casefold()
                if key in seen:
                    continue
                seen.add(key)
                items.append((count, item))
                count += 1
                if count == source.limit:
                    break
        statuses.append(dict(name=source.name, url=source.url, ok=not error, count=count,
                             error=error, market=source.scope, kind=source.kind, search_term=source.term))
    # 带有明确画面线索的结果优先，轮流展示各来源，不将异类指标混算成热度。
    items.sort(key=lambda pair: (not pair[1]["visual"], pair[0]))
    return dict(market=market, query=query, search_term=term,
                fetched_at=_utc(datetime.now(timezone.utc).isoformat()), items=[i for _, i in items],
                sources=statuses, links=search_links(market, query))
