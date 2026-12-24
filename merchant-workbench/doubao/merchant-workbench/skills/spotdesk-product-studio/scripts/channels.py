"""Prepare a merchant's local publishing notes and a seven-day worksheet.

No network access, publisher credentials, or automatic uploads. All customer
copy is in English. The operator instructions and spreadsheet are in Chinese.
"""
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


STUDIO = 'https://studio.youtube.com/'
TIKTOK = 'https://www.tiktok.com/'
YOUTUBE_HELP = 'https://support.google.com/youtube/answer/12779649?hl=zh-Hans'
LINK_HELP = 'https://support.google.com/youtube/answer/13748639?hl=zh-Hans'
DISCLOSURE = ('https://support.tiktok.com/en/business-and-creator/creator-and-business-accounts/'
              'promoting-a-brand-product-or-service')
TIKTOK_HELP = 'https://support.tiktok.com/en/using-tiktok/growing-your-audience/comment-insights-on-tiktok'
ZONES = {'US':'America/New_York', 'GB':'Europe/London', 'UK':'Europe/London',
         'DE':'Europe/Berlin', 'JP':'Asia/Tokyo', 'CA':'America/Toronto',
         'AU':'Australia/Sydney', 'SG':'Asia/Singapore', 'FR':'Europe/Paris',
         'IT':'Europe/Rome', 'NL':'Europe/Amsterdam', 'ES':'Europe/Madrid'}
COUNTRIES = {'美国':'US','UNITED STATES':'US','USA':'US','英国':'GB','加拿大':'CA',
             '澳大利亚':'AU','澳洲':'AU','德国':'DE','日本':'JP','法国':'FR',
             '西班牙':'ES','新加坡':'SG','意大利':'IT','荷兰':'NL'}


def _line(value, limit=240):
    if not isinstance(value,str):
        return ''
    value = re.sub(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', ' ', value)
    return ' '.join(value.split())[:limit].strip()


def _md(value):
    return re.sub(r'([\\`*_{}\[\]()<>|#!~])', r'\\\1', value)


def _link(value):
    if not isinstance(value,str) or len(value)>2048 or re.search(r'[\s<>\\\x00-\x1f]',value):
        return ''
    try:
        url=urlsplit(value)
        if url.scheme!='https' or not url.hostname or url.username is not None or url.port not in (None,443):
            return ''
        for key,_ in parse_qsl(url.query,keep_blank_values=True)+parse_qsl(url.fragment,keep_blank_values=True):
            if re.search(r'password|token|credential|signature|session|secret|auth|key',key,re.I):
                return ''
    except ValueError:
        return ''
    return value.replace('(', '%28').replace(')', '%29')


def _public(value):
    text = _line(value)
    if re.search(r'https?://|www\.|@|[<>`]|\b(?:token|password|session|secret)\s*=',text,re.I):
        return ''
    return text


def _csv(value):
    s = str(value)
    return "'"+s if re.match(r'^[\s\x00-\x1f]*[=+@\-＝＋＠－]',s) else s


def _local_today(market):
    try:
        code = COUNTRIES.get(market.upper(),market.upper())
        zone=ZoneInfo(ZONES.get(code,'UTC'))
        return datetime.now(zone).date(), str(zone)
    except ZoneInfoNotFoundError:
        return datetime.now(timezone.utc).date(), 'UTC'


def _filename(films,key):
    if not isinstance(films,dict):
        return ''
    name = _line(films.get(key),1024).replace('\\','/').split('/')[-1]
    if not re.fullmatch(r'[^\x00-\x1f<>`?*|:]+\.(?:mp4|webm|mov|m4v)',name,re.I):
        return ''
    return name


def _creative(name,category,color,market,images=()):
    identity = name
    if color and color.casefold() not in name.casefold():
        identity += ' in '+color
    # Ask for preferences. An appearance study cannot substantiate performance.
    evidence = ' '.join(_public(i.get('alt')) for i in images if isinstance(i,dict))
    has = lambda pattern: bool(re.search(r'\b(?:'+pattern+r')\b',evidence,re.I))
    bag_details = []
    if has('front pocket'):
        bag_details.append('the front pocket')
    if has(r'laptop and (?:a )?tablet|laptop, tablet|laptop sleeve'):
        bag_details.append('the laptop storage')
    if has(r'shoulder straps'):
        bag_details.append('the shoulder straps')
    if has(r'side pocket'):
        bag_details.append('the side pocket')
    bag_body = ('Take a look at '+' and '.join(bag_details[:2])+'. ' if bag_details else '')
    bag_body += 'Compare the bag dimensions with what you carry every day.'
    topics = {
        'backpack': (
            'What goes in the front pocket?' if has('front pocket') else 'What goes in first?',
            'Boarding pass or phone in the front pocket? Tell us your airport routine.'
            if has('front pocket') and has('boarding pass') else
            'Would you pack this for a morning commute or a weekend away?',
            'Name the one thing you always need to reach without unpacking.',
            'Inside the bag' if has('interior pockets|in the sleeves|inside the bag') else 'For your daily commute?',
            bag_body,
            'What should we pack for a real fit test? Include the item and its size.',
            '记录买家问得最多的随身物品与尺寸。下一条用实物装包，拍清能否合上，避免凭外观判断容量。',
        ),
        'headphones': (
            'Commute or desk day?',
            'Shopping for your commute? What would you check first, fit or sound?',
            'What would you want to hear in a real-world listening test?',
            'A closer look at the design',
            'Compare the shape with the pair you use today. This preview focuses on the design.',
            'Which view would help you decide next, a close-up or a fit check?',
            '把视频第一帧换成商品轮廓，保留原有结尾。收集关于佩戴和试听的问题，另拍实测再回答。',
        ),
        'garment': (
            'How would you style it?',
            'Would you pair this with clean white sneakers or go for boots?',
            'What colour would you wear with it?' if market.upper() in ('GB','UK','英国','AU','CA')
            else 'What color would you wear with it?',
            'A closer look',
            'Compare the silhouette with a piece you already own before picking your size.',
            'What would help you choose a size, a side view or a try-on?',
            '把开头换成商品全貌，保留原有结尾。记录尺码问题，有实物和授权后再补试穿。',
        ),
        'other': (
            'What caught your eye?',
            'What would you check first if you were shopping for one today?',
            'Which detail deserves a close-up next?',
            'Design preview',
            'Compare the design with what you use now. Which detail matters most to you?',
            'What would you want to see in a hands-on demo?',
            '把开头换成商品全貌，只改这一个镜头。选一个买家最常问的细节补拍。',
        )
    }
    cover,question,reply,hook,body,yt_reply,next_step=topics.get(category,topics['other'])
    title = identity+' | '+hook
    if len(title)>100:
        title = identity if len(identity)<=100 else identity[:99].rstrip()+'…'
    return {
        'tiktok': (cover, f'{identity}. {question}', reply),
        'youtube': (title, f'{identity}. {body} Visit our channel profile.', yt_reply),
        'next': next_step
    }


def _signals(trends):
    rows = []
    count = 0
    for item in (trends.get('items') or []):
        if not isinstance(item,dict):
            continue
        title, url = _line(item.get('title')), _link(item.get('url'))
        if not title or not url:
            continue
        details = ' · '.join(_md(v) for v in (_line(item.get('source'),80),
                                              _line(item.get('date'),40)) if v)
        rows.append(f'- [{_md(title)}]({url})'+(' · '+details if details else ''))
        count += 1
        angle = _line(item.get('angle'),170)
        reason = _line(item.get('reason'),180)
        if angle or reason:
            rows.append('  - 可试镜头  '+' · '.join(_md(s) for s in (angle,reason) if s))
        if count>=2:
            break
    if not rows:
        rows=['- 无可复核的热点来源。本轮用商品本身开场，不引用新闻或热度数据。']
    else:
        rows.insert(0,'- 以下是选题候选，请打开原文核实时间、内容和关联性。')
    if trends.get('errors'):
        rows.append('- 部分来源读取失败，不能据此判断全网排名。')
    stamp = _line(trends.get('checkedAt'),48)
    if stamp:
        rows.insert(0,'- 检索时间  '+_md(stamp))
    return '\n'.join(rows)


def _post(label,entry,links,filename,copy):
    title,caption,pinned=copy
    asset=f'待核对文件 `{filename}`' if filename else '**还没有成片**。先导出该平台的视频，再核对预览。'
    heading='封面短句' if label=='TikTok' else '标题'
    return f"""## {label}

{asset}

{entry}

**{heading}**

```text
{title}
```

**简介**

```text
{caption}
```

**首条评论**（支持时可置顶）

```text
{pinned}
```

{links}
"""


def write(out:Path, product:dict, trends:dict, market:str, films:dict=None):
    """Write two local files for a single product. Missing media stays pending."""
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    md, sheet=out/'channels.md',out/'7days.csv'
    if md.is_symlink() or sheet.is_symlink():
        raise ValueError('请把运营文件写入普通文件目录')
    name = _public(product.get('name')) or '[Product name]'
    color = _public(product.get('color'))
    if not color or color.lower() in ('unknown','n/a','none','未确认','未知') or color.startswith('#'):
        color = ''
    category = _line(product.get('category'))
    market = _line(market,40) or '未选择市场'
    url = _link(product.get('url'))
    source = f'[核对商品页]({url})' if url else '请补充公开商品页后再发布'
    n_images = len(product.get('images') or [])
    creative = _creative(name,category,color,market,product.get('images') or [])
    date,zone=_local_today(market)
    tt,yt = (_filename(films,key) for key in ('tiktok','youtube'))
    label = _md(name)+(' · '+_md(color) if color and color.casefold() not in name.casefold() else '')
    warning = '\n**缺少已核实的商品名。请先替换文案中的占位符。**\n' if name=='[Product name]' else ''
    tt_block = _post('TikTok',
        f'[打开 TikTok]({TIKTOK})，用获授权的品牌账号登录，选择 Upload。将封面短句放在封面上，正文粘贴简介。'
        '检查商品推广披露、可见范围和评论设置，先保存草稿。',
        f'[商业内容披露说明]({DISCLOSURE}) · [查看评论反馈]({TIKTOK_HELP})',
        tt,creative['tiktok'])
    yt_block = _post('YouTube Shorts',
        f'[打开 YouTube Studio]({STUDIO})，切到正确频道，选择“创建 → 上传视频”。分别粘贴标题和简介，'
        '检查竖屏预览、受众和披露设置，先选私享。Shorts 简介和评论里的网址不可点击，商品入口请放在频道资料中。',
        f'[官方上传说明]({YOUTUBE_HELP}) · [频道链接规则]({LINK_HELP})',yt,creative['youtube'])
    notes = f"""# {label}

{_md(market)} · 英文发布草稿 · **未发布** · {source}
{warning}
## 发布前先确认

- 核对商品名称、颜色、库存和落地页。当前记录 {n_images} 张参考图，公开可见不代表已获商用授权。
- 确认图片、人物、音乐、品牌和视频素材的使用范围，保留授权记录。未确认时只作内部预览。
- 建模画面标明外观示意，检查是否需声明合成内容。热点只借创意，不暗示事件参与或人物代言。
- 商家确认账号、内容和发布时间后再手动发布。先用手机检查主页入口，如未配置，删掉相应引导语。

{tt_block}
{yt_block}
## 选题来源

{_signals(trends if isinstance(trends,dict) else {})}

## 七天复盘

打开同目录 [7days.csv](7days.csv)，日期按 {zone} 生成，可随实际发布日期调整。两条视频各发布满 48 小时后，在各自后台抄录同一时段的数据。未知留空，确实没有再填 0。

- TikTok 先看观看时长和有效评论。YouTube Shorts 先看继续观看和新增订阅。各自对照同平台、相近时长的旧片。
- 频道共用链接只能看汇总流量。只有单独可核对的订单才填到单条视频，播放量不能代替销量。
- {creative['next']}
"""
    md.write_text(notes,encoding='utf-8')
    tasks=[
        ('双渠道','核对商品页、素材授权和主页入口',url,'','','',''),
        ('TikTok','确认账号和披露，审批后手动上传' if tt else '先制作 TikTok 视频，再提交审批',
         TIKTOK,tt,*creative['tiktok']),
        ('YouTube Shorts','私享预览并审批，确认后手动发布' if yt else '先制作 Shorts 视频，再提交审批',
         STUDIO,yt,*creative['youtube']),
        ('TikTok','发布满 48 小时后记数据，摘录一条真实买家问题',TIKTOK,tt,'','',''),
        ('YouTube Shorts','发布满 48 小时后记数据，查看继续观看和新增订阅',STUDIO,yt,'','',''),
        ('双渠道',creative['next'],'','','','',''),
        ('双渠道','在各平台内对照上一条同长度视频，选定下周要测试的开头','','','','',''),
    ]
    header=['建议日期','时区','市场','商品','颜色','平台','任务','操作入口','成片文件','标题或封面短句','简介',
            '首条评论','状态','实发时间','公开链接','播放量','平均观看秒数','继续观看比例','点赞数','有效评论数',
            '新增关注或订阅','可核对归因订单','买家原话','下一步']
    with sheet.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f,quoting=csv.QUOTE_ALL)
        writer.writerow(header)
        for i,task in enumerate(tasks):
            fields=[(date+timedelta(days=i)).isoformat(),zone,market,name,color,*task,'待办']
            writer.writerow([_csv(v) for v in fields]+['']*(len(header)-len(fields)))
