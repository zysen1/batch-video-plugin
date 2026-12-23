# 企业版项目自动保存服务

本目录供企业管理员使用。商家电脑只运行豆包工作。企业另行部署一台服务器，使用自己的 HTTPS 地址接入。每个凭据只对应一个账户，每个账户保留一份最新的完整项目。项目包括图片、商品资料、草稿、运营数据和上次打开的位置。请在启用前说明保存地点、保留期限与访问范围。

随附配置依赖豆包企业自建插件的个人静态凭据注入。个人 ZIP 和测试预览版不能附带此声明。随包示例使用保留域名，没有部署或默认账户。

## 一条命令生成企业安装包

使用 Python 3 在项目根目录执行。把示例域名换成企业管理员提供的真实 HTTPS 域名。只有域名时自动添加 `/mcp`，也可以传完整 MCP 地址。

```sh
python3 enterprise-sync/package.py https://projects.example.com
```

默认读取 `交付/跨境电商海外营销工作台.zip`，在同一目录生成 `跨境电商海外营销工作台-企业版.zip`。首次生成后到豆包开放平台选择「企业自建」发布流程。请勿使用个人导入入口。需要指定源文件和新输出名时使用以下方式。

```sh
python3 enterprise-sync/package.py --url https://projects.example.com/mcp \
  --input 交付/跨境电商海外营销工作台.zip --output 交付/海外营销企业版-试点.zip
```

脚本只读取个人包和本目录配置示例，离线检查前端同步能力，添加工作台首页开关，生成独立标识 `overseas-marketing-enterprise` 和「海外营销工作台 · 企业版」显示名。原文件与任何已存在的输出文件都会保留。生成时不要求令牌，不创建服务器，也不向任何平台上传。安装前请确认 HTTPS 服务和个人授权已准备好。

## 本机自测

使用 Linux 或 macOS、Node.js 24.24 及项目根目录锁定的 MCP SDK 1.29.0。在项目根目录运行以下命令。已有依赖时只需执行第二行。

```sh
npm ci --omit=dev
node --test enterprise-sync/test.mjs
```

测试用临时私有目录、随机账户和系统分配的回环端口。官方 MCP Client 连接真实 HTTP 服务，检查两人隔离、并发保存冲突、重启恢复、凭据轮换和撤销、容量限制、损坏保护和可选运营周报。测试结束清理测试目录。不会向豆包发送数据。

## 企业管理员准备

1. 以专用非特权系统用户运行，在本地加密磁盘下准备独占目录。示例使用该用户的私有主目录。实际运行请替换示例账户代号，确保同一企业内每人唯一，不同企业建议分开实例与磁盘。
2. 执行下列命令，生成一个随机凭据和绑定账户。密钥文件名必须为新路径。终端不会打印凭据。

```sh
umask 077
export PROJECT_DATA_DIR="$HOME/merchant-projects"
export PROJECT_PORT=4291
mkdir -p -m 700 "$HOME/merchant-private"
node enterprise-sync/account.mjs add member01 "$HOME/merchant-private/member01.key"
node enterprise-sync/server.mjs
```

数据目录与凭据目录须为当前系统用户所有，权限 0700。服务只监听 127.0.0.1，接收 POST /mcp。首次创建账户时才初始化数据库。启动服务时应固定环境变量和运行身份。请使用企业的秘密分发系统把临时文件安全交给对应本人，移除交接文件，避免工单、日志、聊天和备份中留存明文。商家仅在豆包凭据框中输入令牌，不含 Bearer 前缀。

每次创建或轮换时使用 32 字节随机数。凭据库只保留摘要，账户代号不能用于访问。轮换或撤销立即阻止旧令牌的新请求，历史项目保留。重新发放给原成员用 rotate。新成员务必使用新账户代号。

```sh
node enterprise-sync/account.mjs rotate member01 "$HOME/merchant-private/member01-next.key"
node enterprise-sync/account.mjs revoke member01
```

3. 在同一服务器的现有 HTTPS 虚拟主机中，仅反向代理指定路径。可按下列 Nginx 片段配置。证书、限流、连接上限和请求缓冲临时文件保护由企业网关负责。关闭此路径的请求体、响应体和授权头记录，关闭缓存。默认拒绝携带 Origin 的网页直连。不要移除浏览器的 Origin 来绕过限制。

```nginx
location = /mcp {
  access_log off;
  client_max_body_size 26m;
  proxy_http_version 1.1;
  proxy_set_header Authorization $http_authorization;
  proxy_set_header Host $host;
  proxy_cache off;
  proxy_buffering off;
  proxy_request_buffering off;
  proxy_pass http://127.0.0.1:4291;
}
```

4. 运行上方打包命令。脚本自动配置 [mcp.json](example/mcp.json)、[凭据注入](example/com.doubao/auth/projects.json)和[服务展示信息](example/plugin.patch.json)。无需手改 ZIP。不要把后端、数据库或个人令牌放进工作台。
5. 首页通过 `<meta name="merchant-sync" content="projects">` 启用企业同步，完成宿主连接并核实能力后调用 `sdk.workbench.callServerTool`，不使用启动预取。先读再写，服务名统一为 projects。首次启用应使用测试账户，在目标企业环境验证授权、保存、退出后重开、撤销与切换账户。

## 可选的运营周报

默认只启用项目读取与保存。企业希望在对话中使用「今日运营」的周计划和实绩时，可从完整项目目录启动下列服务，沿用上文的数据目录与账户。需要同时保留 `src/operations.js`、`src/domain.js`、`src/offers.js` 和 `src/store.js`。

```sh
PROJECT_OPERATIONS=1 node enterprise-sync/server.mjs
```

该开关会对本服务的所有授权账户启用只读工具 `operations_week`。请先确认企业同意让宿主和对话模型读取本人的当前商品名、内部商品标识、市场、七天计划、勾选状态和手填指标。工具不返回文案、图片、帖子链接、其他商品或完整项目，不访问外部平台，也不会更新项目或发布内容。关闭开关后重启服务即可停用。

授权后可尝试问「本周哪些运营任务还没做？哪些已经填过数据？给我下一步建议」。周期从该商品在此市场首次记录排期的日期算起，按当地时间每七天一组。未记录时从当地今天开始。任务中的「已完成」仅表示在工作台手动勾选，数值 `null` 表示未提供有效数据，`0` 表示填过零。周报只读上次成功保存的版本。

## 调用契约

| 工具 | arguments | 成功时的 structuredContent |
| --- | --- | --- |
| project_read | `{}` | `{rev, at, value}`，无记录时为 `{rev:0, at:0, value:null}` |
| project_write | `{value:{project,resume}, expectedRev}` | `{rev, at}`，首次提交用版本 0 |
| operations_week（可选） | `{}` 或 `{"week":"current"}`，也接受 `previous` 和 `next` | `{rev,product,market,zone,start,end,done,measured,days}`，无项目时为 `{rev:0,days:[]}` |

项目为本工作台 version 1 的档案，resume 为导航对象。写入只接受完整项目，客户端恢复前还应调用 validateProject。时间戳为 Unix 毫秒，版本为逐次递增的整数。两次提交使用同一版本时，SQLite 的条件更新最多允许一个成功。断网或超时后先重新读取核对，保留本机尚未提交的内容。账号切换时丢弃旧会话中的待写任务，不自动跨账户搬运项目。

工具业务失败返回 isError 为 true 及 structuredContent.code。CONFLICT 表示已有新版本，先让用户导出本地修改后再决定如何处理。QUOTA 表示超出容量。CORRUPT 表示原件异常或存储失败，停止写入，保留现场并联系管理员。INVALID 表示参数不符合契约或授权变化。HTTP 401 需要重新授权。服务不在错误、保存回执或日志中回显项目。

默认按 `JSON.stringify({project,resume})` 的 UTF-8 长度限制为 25 MiB，包含每张图片的 Base64 文本。PROJECT_MAX_BYTES 可调低该限制。整个 HTTP 请求超过 26 MiB 时直接返回 413。实际可用容量还取决于宿主、网关和超时设置，建议仅保留必要的展示图。

本方案采用单机 SQLite 同步事务，适合小规模试点。数据文件为明文，目录权限不能代替磁盘加密。请使用 SQLite 在线备份或停服后备份，保留恢复演练记录。校验和用于发现意外损坏。若需多版本历史、高并发或多节点，请另行设计存储。文件项目导出仍可作为独立备份。

依据[豆包工作台开发规范](https://open.doubao.com/document/plugin-docs-center/build/custom-workplace/develop-custom-workplace.md)、[MCP Server 开发规范](https://open.doubao.com/document/plugin-docs-center/02-mcp/01-mcp-server/integration-and-development-spec.md)和[豆包扩展 SDK](https://www.npmjs.com/package/@doubao-dev/doubao-mcp-extensions)。
