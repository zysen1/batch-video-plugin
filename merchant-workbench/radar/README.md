# 热点雷达

从项目根目录运行，使用 Python 3.9 以上版本，无第三方依赖。工作台服务负责定时刷新及缓存，此模块每次调用只取一轮数据。

```python
from radar import fetch_trends, search_links, suggest_visual

report = fetch_trends("US")                  # 市场概览及三类动作参考
videos = fetch_trends("GB", "蹦极")         # 本次实际搜索词见 search_term
links = search_links("JP", "保温水壶")       # 只构造链接
idea = suggest_visual("Car stunt in the Alps")  # 只匹配标题
```

市场支持美国 US、英国 GB、德国 DE、日本 JP。内置词表会将常见中文关键词转成市场语言，其他输入原样搜索。搜索词会提交给外部信息源，避免输入客户资料和未公开的产品代号。

## 数据范围

下表为本地 Python 版本。嵌入豆包的浏览器版使用 [src/feed.js](../src/feed.js) 的 `fetchLive`，只请求可跨域的 Dailymotion 和 Bluesky，不直接读取 Google 的订阅源。德国和日本的中文关键词在有本地化词表时还会检索英文视频作补充。两个版本共用 [ideas.json](ideas.json) 的规则，可用 `url` 跨端去重。浏览器端的 5.5 秒超时、网络或容器限制会显示在对应来源的 `error` 中。

| 场景 | 来源与口径 |
| --- | --- |
| 地区概览 | [Google Trends RSS](https://support.google.com/trends/answer/3076011?hl=en) 热搜及估算搜索量、[Google News](https://news.google.com/) 头条、Dailymotion 按国家参数请求的热门视频 |
| 品类参考 | Google News 近 7 日户外定向搜索，演示品类为运动水壶，可在 `_sources` 内调整 `focus_terms` |
| 全球讨论 | [Bluesky](https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends?limit=10) 公开趋势及帖子数，接口不稳定时显示来源错误 |
| 动作参考 | [Dailymotion](https://developers.dailymotion.com/v0/reference/perform-an-api-call) 近 90 天英文定向检索蹦极、飞车、转场，每组最多两条，展示视频累计播放量 |
| 输入关键词 | Google News 近 30 天地区搜索与 Dailymotion 近 90 天全球搜索，再按标题筛选。每个来源最多 12 条 |
| 人工复核 | [TikTok 创意中心](https://ads.tiktok.com/creative/creativeCenter/trends/hashtag?region=US&period=7)、TikTok 视频、YouTube Shorts、X、Reddit、Facebook 广告库和 Google Trends 的跳转链接。无关键词时以 product reveal 作为视频和社媒示例搜索词。部分页面需登录 |

定向参考供创意选题使用，不能据此判断某一动作正在流行。视频只提供原始链接和公开元数据。玩法建议基于标题关键词，未分析视频帧，采用前需复核原片、授权情况及品牌适配性。

## 接口约定

- `items` 返回去重后的记录。有视觉线索的标题优先，各来源轮流展示，不合并平台指标。每条保留 `source`、`publisher`、`url`、`title` 和 `metric`，跨区域内容标记 `market="GLOBAL"`。
- `published_at` 为来源时间。热搜和新闻取 RSS 时间，视频取创建时间，讨论取话题起始时间。缺失时为 null。`fetched_at` 为本轮抓取结束时间。均使用 ISO 8601 UTC。
- `matched` 是标题命中词，`visual` 是推荐镜头，`idea` 是拍摄建议，`products` 是适用品类。未命中或命中事故等敏感词时，推荐字段留空。词表见 `ideas.json`。
- `sources` 中 `ok=false` 表示来源失败，`error` 记录超时、访问受限等原因。`ok=true` 且 `count=0` 表示筛选去重后无匹配。全部失败时 `items` 为空。
- 采集线程池全局上限为 12，单次网络读写超时 5 秒，整轮等待上限 5.5 秒。结果中的标题和发布者来自外部，前端请作为纯文本展示。

## 验证

```bash
python3 -B -m unittest -v radar.test_radar
RADAR_LIVE=1 python3 -B -m unittest -v radar.test_radar
node --test tests/feed.test.js
```

第二条命令额外实际联网，检查四个市场、三组中文动作搜索与原始链接；每个分组打印对应数据源的返回条数或错误。
