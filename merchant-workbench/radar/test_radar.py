"""离线契约与异常测试。设置 RADAR_LIVE=1 额外验证外部接口。"""

import json
import os
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import radar


def video(*titles):
    return json.dumps({"list": [
        {"id": "x" + str(index), "title": title, "created_time": 1735689600,
         "views_total": 3210, "explicit": False}
        for index, title in enumerate(titles)
    ]}).encode()


def rss(*titles):
    return ("<rss><channel>" + "".join(
        f"<item><title>{title} - Example</title>"
        f"<link>https://news.google.com/rss/articles/{i}</link>"
        "<source>Example</source>"
        "<pubDate>Mon, 11 May 2026 14:23:00 +0900</pubDate></item>"
        for i, title in enumerate(titles)
    ) + "</channel></rss>").encode()


class TestRadar(unittest.TestCase):
    def test_localized_search_and_safe_links(self):
        for market, expected in (("US", "bungee jumping"), ("GB", "bungee jumping"),
                                 ("JP", "バンジージャンプ"), ("DE", "Bungee Jumping")):
            links = radar.search_links(market, "蹦极")
            by_name = {r["name"]: urlsplit(r["url"]) for r in links}
            self.assertEqual(parse_qs(by_name["X"].query)["q"], [expected])
            self.assertEqual(parse_qs(by_name["Facebook 广告库"].query)["country"], [market])
        hostile = "camping&q=other#frag"
        x_url = next(v["url"] for v in radar.search_links(query=hostile) if v["name"] == "X")
        self.assertEqual(parse_qs(urlsplit(x_url).query)["q"], [hostile])
        with self.assertRaises(ValueError):
            radar.fetch_trends("US&query=other")
        with self.assertRaises(ValueError):
            radar.fetch_trends(query="A" * 121)

    def test_evidence_and_sensitive_titles(self):
        for word, expected in (("Bungee jump", "蹦极回弹"), ("飞车", "飞车跃出"),
                               ("FASHION TRANSITION", "遮挡转场"), ("Schnee", "雪线切换"),
                               ("スキー", "雪线切换"), ("トレーニングキャンプ", "运动卡点")):
            v = radar.suggest_visual(word)
            self.assertEqual(v["visual"], expected)
            self.assertIn(v["matched"][0], word)
            self.assertTrue(v["products"] and v["idea"])
        for title in ("Ski accident", "Car stunt goes wrong", "Death during bungee jump",
                      "Night sky", "スキー事故"):
            self.assertFalse(radar.suggest_visual(title)["visual"])

    def test_results_across_sources(self):
        def read(url):
            if "dailymotion" in url:
                return video("Bungee jump over lake", "Bungee Cord Battery",
                             "Bungee Jump over Lake", "Bungee jump goes wrong")
            return rss("Bungee jump over lake", "Bungee jumping in the Alps", "Unrelated concert")

        with patch.object(radar, "_read", read):
            result = radar.fetch_trends(market="us", query=" 蹦极 ")
            again = radar.fetch_trends(market="US", query="蹦极")
        self.assertEqual(result["search_term"], "bungee jumping")
        self.assertEqual(result["items"], again["items"])
        self.assertEqual(sum(s["count"] for s in result["sources"]), 3)
        first, second, last = result["items"]
        self.assertEqual(first["market"], "GLOBAL")
        self.assertEqual(first["metric"], "3,210 播放")
        self.assertEqual(first["published_at"], "2025-01-01T00:00:00Z")
        self.assertEqual(second["market"], "US")
        self.assertEqual(second["publisher"], "Example")
        self.assertEqual(second["published_at"], "2026-05-11T05:23:00Z")
        self.assertFalse(last["visual"])
        json.dumps(result, allow_nan=False)

    def test_region_trends_and_global_references(self):
        def read(url):
            if "trends.google" in url:
                return (b'<rss xmlns:ht="https://trends.google.com/trending/rss"><channel>'
                        b'<item><title>Hiking</title><ht:approx_traffic>5K+</ht:approx_traffic>'
                        b'</item></channel></rss>')
            if "dailymotion" in url:
                if "search=" not in url:
                    return video("Unrelated")
                return video("Bungee jump 1", "Bungee jump 2", "Bungee jump 3",
                             "Car stunt", "Car stunt level 31", "Clip transition",
                             "Transition to clean energy", "Bungee jump goes wrong")
            if "bsky" in url:
                return json.dumps({"trends": [{"displayName": "Album fair", "postCount": 0,
                                               "startedAt": "2026-01-01T07:00:00+07:00",
                                               "link": "//example.org"}]}).encode()
            return rss("Hiking with friends")

        with patch.object(radar, "_read", read):
            result = radar.fetch_trends("DE")
        statuses = {s["name"]: s for s in result["sources"]}
        self.assertEqual(statuses["Dailymotion · 蹦极"]["count"], 2)
        self.assertEqual(statuses["Dailymotion · 飞车"]["count"], 1)
        self.assertEqual(statuses["Dailymotion · 转场"]["count"], 1)
        self.assertEqual(statuses["Dailymotion · 转场"]["market"], "GLOBAL")
        by_source = {i["source"]: i for i in result["items"]}
        self.assertEqual(by_source["Bluesky"]["published_at"], "2026-01-01T00:00:00Z")
        self.assertEqual(by_source["Bluesky"]["metric"], "0 帖")
        self.assertEqual(urlsplit(by_source["Bluesky"]["url"]).hostname, "bsky.app")
        self.assertEqual(by_source["Google Trends"]["metric"], "5K+ 搜索")
        self.assertIsNone(by_source["Google Trends"]["published_at"])
        self.assertIn("geo=DE", by_source["Google Trends"]["url"])

    def test_failure_isolation(self):
        def read(url):
            if "dailymotion" in url:
                raise HTTPError(url, 403, "blocked", {}, None)
            return rss("Hiking in Norway")

        with patch.object(radar, "_read", read):
            result = radar.fetch_trends(query="hiking")
        self.assertEqual(len(result["items"]), 1)
        self.assertIn("403", result["sources"][0]["error"])
        self.assertTrue(result["sources"][1]["ok"])
        with patch.object(radar, "_read", return_value=b"<html>login</html>"):
            result = radar.fetch_trends(query="example")
        self.assertFalse(result["items"])
        self.assertTrue(all(not source["ok"] for source in result["sources"]))

    def test_concurrent_deadline(self):
        def read(url):
            if "dailymotion" in url:
                time.sleep(1.1)
                return video("Hiking")
            return rss("Hiking in Norway")

        start = time.monotonic()
        with patch.object(radar, "_read", read), patch.object(radar, "_TIMEOUT", 0.01):
            result = radar.fetch_trends(query="hiking")
        self.assertLess(time.monotonic() - start, 1)
        self.assertEqual(result["sources"][0]["error"], "请求超时")
        self.assertTrue(result["sources"][1]["ok"])

    @unittest.skipUnless(os.getenv("RADAR_LIVE") == "1", "联网验证需设置 RADAR_LIVE=1")
    def test_live(self):
        cases = [("US", ""), ("GB", ""), ("DE", ""), ("JP", ""),
                 ("US", "蹦极"), ("US", "飞车"), ("US", "转场")]
        for market, query in cases:
            with self.subTest(market=market, query=query):
                result = radar.fetch_trends(market, query)
                print(market, query, {s["name"]: s["error"] or s["count"] for s in result["sources"]})
                self.assertTrue(result["items"])
                self.assertTrue(all(i["url"].startswith("https://") for i in result["items"]))
                if query:
                    self.assertTrue(any(query in item["visual"] for item in result["items"]))


if __name__ == "__main__":
    unittest.main()
