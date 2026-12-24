# 跨境营销 · 灵感成片 4.5.3

[下载工作台 ZIP](./交付/跨境电商海外营销工作台.zip)　[商家上手](./交付/快速上手.md)　[实测记录](./docs/制作与运营验收.md)

**把商品详情页网址发给豆包，在这条对话里看视频、改片和排期。**

电脑端豆包工作 → 工作台 → 创建 → 上传压缩包 → 选「跨境电商海外营销工作台.zip」→ 保存并应用。用「本地运行」，推荐「豆包 2.2 Turbo 高」。欢迎页上写着「贴一个商品链接，做两条海外短片」即为新版。

## 第一次制作

1. 发一条公开的 HTTPS 商品详情页链接，优先选择已选定尺寸和颜色的单品页。默认按美国市场制作，其他市场可在链接后写明。需要补选技能时，点输入框上方「链接出片」，再发同一链接。
2. 点对话里的视频缩略图，在豆包右侧看 TikTok 和 YouTube Shorts。对照实拍检查型号、颜色、配件、字幕和三维细节。两条均为英文静音审片稿。
3. 在同一个对话里说「只改 TikTok，开头换成 Who rides with you?，结尾换成 Where would you go?。保留 YouTube 原版。」等新视频出现后，点开对比。英文开头和收尾各最多 72 个字符，先保留原版，再生成新版。

## 接着运营

- 在同一对话回复「用刚改的这版，从下周一开始排七天，给我能直接用的文案和复盘表，只做草稿。」指定日期是当地第一天，用来核对素材。第二天安排 TikTok，第三天安排 YouTube Shorts。
- 打开「运营日历」看每天动作、发布文案和首评。用「7days.csv」记录实际时间、观看、互动和订单。没拿到的数据留空。只改排期不会重新编码视频。
- 下次从豆包侧栏打开这条商品会话就能接着改。项目保存在这台电脑的对话文件夹，保留完整目录即可，无需导入 JSON。请勿只移动视频或清理原对话文件。换设备前要另行备份。
- 需要比较两版时，打开「双片对照」。总视频小于 10 MB 时，审片页内含两条视频，较大项目需保留同目录文件。预览器限制交互时，直接点对话里的 MP4，再用文字发修改要求。

## 首次准备和素材要求

在 Apple 芯片 Mac 上测试。第一次完整制作会自动下载并校验独立的 Python、FFmpeg 和 Blender 组件，约 290–430 MB，建议预留 2 GB。之后会复用缓存。电脑需允许豆包本地执行和联网。Intel Mac、Windows x64 也有启动器，本轮尚未在这两种设备实测。

图片来自可读取的商品页。遇到登录墙、商品图不足或无完整主图时，补充自有实拍图。也可明确说「仅用实拍图，不建模」，首次约 50–75 MB。若页面出现重复提交提示，先在历史会话检查原任务是否还在运行。

选题从近 72 小时的公开信息中筛选，时间和来源可在审片页核查。没有合适的选题时使用商品本身的卖点。单图建模会估计厚度和背面，尺寸、承重、兼容性须另查厂家参数。外部图片、人物、品牌和文案均需发布前核验。本流程只交付草稿，不会登录平台、上传、投放或付款。

## 独立图形工具（可选）

豆包工作台使用原生欢迎页和八个技能。运行构建后另有单文件「跨境营销工作台预览.html」，供离线编辑、包装打样、自动剪辑和运营分析。这里的示例资源不参与豆包首页加载。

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

使用 Node.js 22.12+ 或 24、Python 3.11、桌面 Chrome，在此目录执行以下命令。打包时不需要安装 Blender。以下仅供开发和构建。商家使用商品链接时由随包启动器自动准备组件。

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
python3 -B -m unittest blender.test_merchant tests.test_private_runtime
python3 production/selftest.py
```

`npm run build` 生成可导入的 ZIP 及单文件本机预览。对话版与工作台共用脚本，修改时请编辑 blender、production、radar 等源目录再打包。工作台限制为首页及清单合计 5 MiB。个人包无静态凭据，不依赖外部项目服务器。授权企业可另行配置 MCP，`PROJECT_OPERATIONS=1` 才向授权用户开放运营摘要工具。

