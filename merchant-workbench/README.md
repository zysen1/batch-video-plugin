# 跨境营销 · 灵感成片 4.4.1

豆包工作的跨境营销工作台，供商家从商品图、公开链接或商品名开始，一路完成包装打样、短片、排期、上新和复盘。

[下载工作台 ZIP](./交付/跨境电商海外营销工作台.zip)　[商家上手](./交付/快速上手.md)　[验证说明](./docs/制作与运营验收.md)

![Blender 转台](./public/art/turn.gif)

## 用一个商品链接出片

1. 电脑端豆包工作选择「工作台」→「创建」→「上传压缩包」→「保存并应用」。打开「跨境营销 · 灵感成片 4.4.1」，使用本地运行。此次实测选「豆包 2.2 Turbo 高」。
2. 选市场，粘贴一件商品的公开 HTTPS 详情页，点「做短片」→「发送给豆包」。补充要求可以留空。建议先在商品页选好款式和颜色再复制链接。
3. 在本轮豆包会话打开「打开审片.html」。切换 YouTube Shorts 和 TikTok，检查款式、细节、字幕和转场。选择「复制文案」取得对应平台的标题或封面、简介和首评。预览窗口若不能播放，用本机浏览器打开同一文件，保留同目录中的素材和成片。
4. 用「七天运营表」排期、记录点击和成交。核对图片、肖像、商标授权及库存后再发布。工作台不会替你登录、发布、购买或付款。回到豆包历史会话可继续查看本机文件，无需导入 JSON。

### 第一次制作

- **完整制作** 会自动获取和校验工作台专用的 Python、FFmpeg 和 Blender 模块。下载量约 290–430 MB，请预留 2 GB。无需安装桌面版 Blender、配置路径或管理员权限。首次准备可能需要几分钟，期间保持联网。成功后自动复用，清理系统缓存后会重新下载。
- **仅用实拍图快速剪辑** 在发送前勾选，首次约 50–75 MB，跳过三维组件。网络不允许下载时，可以在「自动剪片」里用已有图片剪辑。
- **准备中断** 可用同一链接重试。已完成的大文件分段可复用，组装后校验完整文件。若三维未完成，审片页会说明原因，优先保留可用的实拍版。
- **兼容范围** 实测为 Apple 芯片 Mac。另备 Intel Mac、Windows x64 启动器，尚未在对应机器验收。需要豆包允许本地执行和联网。企业策略若拦截，请由管理员核对策略。

### 素材和模型

优先读取公开商品页中的结构化商品信息及同款图片。登录墙、拒绝访问或只有动态内容的页面可能无法取图，可改用已授权的商品图。人物镜头来自已有实拍。具备独立轮廓的主图可生成带厚度与颜色的 Blender 模型，背面和厚度按图估计，不能作为生产尺寸。缺少完整轮廓时会提示并改用实拍。

根据市场与商品类别查找近 72 小时的公开报道，在审片页保留时间和来源。候选选题未核实平台热度。没有合适报道时沿用商品本身的卖点。自动成片为英文静音竖屏，德语和日语市场可在会话另取当地文案。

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

