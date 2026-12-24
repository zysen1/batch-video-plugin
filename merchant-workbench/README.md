# 跨境营销 · 灵感成片 4.3.2

豆包工作的跨境营销工作台，供商家从商品图、公开链接或商品名开始，一路完成包装打样、短片、排期、上新和复盘。

[下载工作台 ZIP](./交付/跨境电商海外营销工作台.zip)　[商家上手](./交付/快速上手.md)　[验证说明](./docs/制作与运营验收.md)

![Blender 转台](./public/art/turn.gif)

## 贴一个商品链接做短片

1. 选市场，把带款式、颜色的公开 HTTPS 商品页粘到首页。按回车或点「做短片」，核对站点，再点「发送给豆包」。不用手写任务说明。
2. 在豆包会话查看进度。先打开两份六镜抽查图，再看 YouTube Shorts 和 TikTok 成片。用商品图对照型号、颜色、穿戴照、细节和三维转台。公开图片和人物肖像仅限内部审片，商用前核实授权。
3. 从会话打开 channels.md 和 7days.csv。逐条确认频道、封面、文案、时间、库存和落地页。按当地时间记录观看、点击、询单与订单。工作台不会替你登录、购买或发布。
4. 想继续上次制作，请从豆包历史会话打开原任务。首页的「用链接做短片」会发起新制作。项目里保存的是商品和任务草稿，成片在对应会话的本地文件夹。

**制作范围**　当前能按公开照片做立领抓绒夹克、包耳式头戴耳机两类外观示意，缺少尺寸时比例为估算。其他品类走实拍图剪辑。真人穿戴是商品页照片。仅按最近 72 小时报道找灵感，缺少可靠来源时用常规创意。不能把报道等同于平台热度。

**本机条件**　需可运行 Python 3.9+。转台使用已有 Blender 或 bpy，编码需要支持 libass 和 H.264 的 FFmpeg。缺环境时查看 report.json，文件不会自动安装。自动成片使用英文画面，德国和日本市场由豆包另给当地文案。网页限制访问或无同款图时，改用获授权的本地图。

## 使用路径

- 从首页点一个场景，选择「生成同款」或「调整 3D 包装」。预览与出片复用同一套素材。四条摄影背景为静态，商品、光效和遮挡由程序合成。火箭回收使用原创三维着陆序列。
- 「自动剪片」在工作台内完成本机编码，可用照片、视频和三维商品转台。使用浏览器支持的 H.264/AAC，无法使用时尝试原生录制格式。大批量、旁白、背景搜索或高分辨率交给随包 Python 脚本。
- 「热点线索」查询公开发布信息。时间表示来源发帖时间，需核实事件和使用许可。搜索、商业生成或直接触达由商家确认。
- 「今日运营」处理 TikTok、YouTube Shorts、X、Reddit、Facebook、独立站和 Amazon，按市场分开保存计划、草稿和实绩。可导出 ICS 与 CSV。发帖、广告账户和资金操作不自动执行。

## 源码

|目录|用途|
|---|---|
|[src](./src)|工作台页面、模型预览、动画剪辑、运营、指标与宿主通信|
|[技能](./doubao/merchant-workbench/skills)|八个独立的 spotdesk 技能，使用随包脚本和资源|
|[建模](./blender/merchant.md)|打样、透明图、GLB、Blender 工程和转台|
|[剪辑](./production/README.md)|配景检索、选镜、剪辑、混音、字幕和审核|
|[场景](./production/SCENES.md)|四种场景合成。火箭使用 blender/landing.py|
|[企业项目 MCP](./enterprise-sync/README.md)|项目读写、冲突检测、身份隔离和可选只读运营周报|

## 本地复现

使用 Node.js 22.12+ 或 24、Python 3.11、桌面 Chrome，在此目录执行以下命令。打包时不需要安装 Blender。生产脚本所需的 Blender 4.5 或 bpy、FFmpeg 或 imageio-ffmpeg、NumPy 请按对应目录说明准备。

```sh
npm ci
npm run build
npm test
node --test tests/company-store.mjs enterprise-sync/test.mjs
node doubao/verify-host.mjs
node doubao/verify-host.mjs --app
for suite in preview merchant marketing autostore reopen reviews daily cut scenes packaging live-journey merchant-journeys film-flow; do
  node "tests/$suite.mjs" || exit 1
done
python3 -B -m unittest blender.test_merchant
python3 production/selftest.py
```

`npm run build` 生成可导入的 ZIP 及单文件本机预览。对话版与工作台共用脚本，修改时请编辑 blender、production、radar 等源目录再打包。工作台限制为首页及清单合计 5 MiB。个人包无静态凭据，不依赖外部项目服务器。授权企业可另行配置 MCP，`PROJECT_OPERATIONS=1` 才向授权用户开放运营摘要工具。

