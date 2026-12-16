# 拾点地图后端

[本地运行](#本地运行) · [Docker 部署](#docker-部署) · [攻略分析 Agent](#独立攻略分析-agent) · [认证与响应](#认证与响应) · [数据库说明](#数据库说明)

使用 Java 25、Maven 和 PostgreSQL。启动前确认 `guidepins` 开发库可访问，应用账号使用 `guidepins_app`。现行字段与权限见[数据库说明](#数据库说明)。

## 本地运行

在 `backed` 目录准备配置并启动应用。

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# 填写真实连接参数。在本机 HTTP 开发时设置 GUIDEPINS_COOKIE_SECURE=false。
mvn spring-boot:run
```

默认端口 8080。配置字段见[模块与配置](#模块与配置)，离线查看器的构建顺序见[离线地图](#离线地图)。

## 模块与配置

Spring Boot／Java 25，持久化使用 MyBatis XML、MyBatis-Plus 和 PostgreSQL。`auth` 管理登录、会话和头像，`city` 与 `basemap` 提供地市、PMTiles 和市界，`publicmap` 管理地图、图钉和配图，`offline` 生成离线文件。各模块使用 controller、service、mapper 和 domain，SQL 在 `src/main/resources/mapper`。

| 配置 | 用途 |
| --- | --- |
| `GUIDEPINS_SERVER_PORT` | HTTP 端口，默认 8080。 |
| `GUIDEPINS_DB_URL`、`GUIDEPINS_DB_USER`、`GUIDEPINS_DB_PASSWORD` | 数据库连接和应用角色。应用用 `guidepins_app`，只读核对用 `guidepins_agent`。 |
| `GUIDEPINS_COOKIE_SECURE` | 本地 HTTP 用 `false`，正式 HTTPS 用 `true`。 |
| `GUIDEPINS_BASEMAP_ROOT` | PMTiles 与市界目录，默认 `./map/江苏省地图数据/城市`，开发时可从工作目录向上查找。 |
| `GUIDEPINS_AVATAR_ROOT`、`GUIDEPINS_PIN_IMAGE_ROOT` | 默认 `./storage/avatars`、`./storage/pin-images`。部署时指定可读写、随数据库备份的持久化目录。 |

`.env` 使用 Java Properties 语法。并存时以后加载的 `backed/.env` 为准。正式部署用 HTTPS 同源代理 `/api` 和 `/maps`，透传 Range／206。配置示例见 [后端环境模板](.env.example)。

## Docker 部署

[Compose 配置](../compose.yaml)运行 Vue/Nginx、Java 和 Python Agent，连接 `postgis-guidepins_default` 上已有的 PostgreSQL。把[部署变量模板](../deploy/compose.env.example)复制到服务器的 `/etc/guidepins/compose.env`，填写密钥和数据库密码。`GUIDEPINS_BASEMAP_DIR` 指向实际底图目录，目录内按「行政区代码-市名」组织 PMTiles 和市界文件，并让容器用户可读。用户上传图片存放在 `guidepins-app_uploads` 数据卷。

在服务器的项目 Git 工作区运行以下命令。构建阶段会把 Vue 生成的离线查看器打包进 Java JAR。

```sh
git pull --ff-only
docker compose --env-file /etc/guidepins/compose.env config --quiet
docker compose --env-file /etc/guidepins/compose.env up -d --build --wait
curl --fail http://127.0.0.1:18080/api/cities
```

日常更新在服务器运行 `bash /opt/guidepins/deploy/update.sh`。首次使用前先拉取包含此脚本的版本，脚本以首次运行时的本地提交作为部署基准。之后拉取 `origin/master`，有尚未切换的提交时才构建镜像，构建成功后切换容器。每次运行都通过公网 HTTPS 检查首页和城市 API。可用 `GUIDEPINS_PUBLIC_URL` 指定公网访问地址。

宿主机 Nginx 在 `443` 提供 HTTPS，并将 `80` 上的普通请求跳转到 HTTPS。前端容器通过 `127.0.0.1:18080` 接收宿主机 Nginx 的转发。证书由 `guidepins-certbot-renew.timer` 自动续期，续期后重载 Nginx。公网登录使用 `GUIDEPINS_COOKIE_SECURE=true`。 [公网入口](https://111.228.33.235/)

## 独立攻略分析 Agent

仓库根目录的 `agent/` 用 FastAPI 提供内部接口，LangChain 驱动 DeepSeek V4.1 Flash。Agent 读取小红书公开笔记、去哪儿旅行者游记或调用方粘贴的正文，按目标城市搜索高德 POI，返回攻略证据和 WGS84 候选落点。高德每次实际调用的参数、响应和状态独立提交到远程 PostgreSQL。 [字段、权限与留存](#7-agent-高德查询记录)

| 模块 | 职责 |
| --- | --- |
| `api.py`、`runtime.py` | HTTP 接口负责请求与响应，运行配置负责创建模型和外部客户端。 |
| `guide_import/analysis.py`、`poi_search.py` | 编排单次分析，校验原文与候选归属，执行查询额度和记录规则。 |
| `guide_import/agent.py`、`ports.py` | 运行 LangChain 工具循环，定义用例需要的正文、模型、POI 和日志接口。 |
| `guide_import/adapters/` | 按域名分发小红书、去哪儿正文读取，共用 HTTPS 与重定向校验，并实现高德单页查询和 PostgreSQL 请求留存。 |

在仓库根目录运行以下命令。首次启动需要 Python 3.12 和可访问远程开发库的端口转发。

```powershell
Set-Location agent
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m guidepins_agent
```

服务监听 `127.0.0.1:8123`，可用 `--port` 指定端口。根目录 `.env.amap.local` 提供 `DEEPSEEK_API_KEY`、`AMAP_WEB_KEY`，`backed/.env` 提供 `GUIDEPINS_DB_URL`、`GUIDEPINS_DB_USER`、`GUIDEPINS_DB_PASSWORD`。同名进程环境变量优先。模型 ID 默认 `deepseek-flash`，分析超时默认 90 秒，可用 `GUIDEPINS_AGENT_MODEL`、`GUIDEPINS_AGENT_TIMEOUT` 覆盖。

| 接口 | 用途 |
| --- | --- |
| `GET /health` | 检查进程是否运行。 |
| `POST /internal/guide-imports/analyze` | 提交 `taskId`（UUID）、`cityAdcode`（地级市行政区划代码）和可选的 `poiBudget`（1～30，默认 30）。`guideUrl`（HTTPS 攻略链接）和 `guideText`（正文）至少提供一项。 |

提供 `guideText` 时直接分析文案（最多 20,000 字符）。链接模式按域名选择站点，未接入的域名返回 `GUIDE_SOURCE_UNSUPPORTED`，小红书要求登录时返回 `GUIDE_LOGIN_REQUIRED`。这两种情况均可补充正文后重试。以下命令会进行在线调用，额度为 1。

```powershell
$request = @{
    taskId = [guid]::NewGuid().ToString()
    guideUrl = 'https://travelnews.qunar.com/ugc/nanjing-3-day-itinerary-reservation-6641'
    cityAdcode = '320100'
    poiBudget = 1
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8123/internal/guide-imports/analyze' `
    -ContentType 'application/json; charset=utf-8' -Body $request
```

每次高德查询只取第 1 页，最多 25 个候选。每个地点首查一次，最多再补查一次。单次任务最多查询 5 个地点，实际查询不超过 10 次，并遵守配置的任务总额度。同任务串行查询，同进程最多 5 次高德请求并发，失败也消耗额度。预览最多展示 5 个地点，每个地点最多 5 个候选。

查询达到上限或连续两轮没有新的查询进展时，Agent 关闭搜索工具并进入结构化汇总。LangGraph 保留 84 步兜底。汇总失败时，Agent 尽可能交付经过校验的部分结果，直接从查询记录补充的候选需要用户确认。完成结果包含 `places`、`queries`、`poiQueriesUsed` 和 `poiBudgetRemaining`，部分结果可附 `warning`。无可用结果且步数超限时，返回 `{error: {code, message}}`，错误码为 `AGENT_STEP_LIMIT`。已有高德记录的任务重新分析需使用新 UUID。

Java 通过 `DELETE /internal/guide-imports/{taskId}` 请求停止。Agent 取消对应的协程，在分析接口返回 `ANALYSIS_CANCELLED`，已发出的高德请求仍按原规则留存。若停止请求先抵达，后到的分析请求会直接返回停止状态。

在 `agent` 执行 `python -m unittest discover -s tests -v` 可离线验证工具调用、查询额度、错误记录、候选来源和笔记提取。

### Java 攻略预览接口

同机运行时，Java 默认调用 `http://127.0.0.1:8123`。可通过 `GUIDEPINS_AGENT_URL` 修改地址。Java HTTP 等待时间默认 95 秒，可设置 `GUIDEPINS_AGENT_HTTP_TIMEOUT_SECONDS`，应略长于 Python 的分析超时。单任务默认 30 次 POI 请求，可通过 `GUIDEPINS_AGENT_POI_BUDGET` 设为 1～30，联调可先用 1。

| 接口 | 请求与结果 |
| --- | --- |
| `POST /api/maps/{mapId}/pin-imports` | 提交 `guideUrl` 或 `guideText`，也可同时提交，需登录、CSRF 令牌和地图编辑权限。城市由 Java 从地图读取。HTTP 202 返回 `data.importId`，`Location` 指向轮询接口。 |
| `GET /api/maps/{mapId}/pin-imports/{importId}` | 任务创建者仍具有该地图编辑权限时可访问。返回 `data.status`，取值为 `queued`、`running`、`cancelling`、`cancelled`、`completed` 或 `failed`。已完成任务附上 `data.preview`，其中 `status` 区分完整和部分结果。失败任务附上 `data.error.code` 和 `message`。 |
| `DELETE /api/maps/{mapId}/pin-imports/{importId}` | 需创建者身份、地图编辑权限与 CSRF 令牌。排队任务直接停止，运行中任务由 Agent 确认后退出。返回当前任务快照，终态任务继续返回原快照。 |
| `POST /api/maps/{mapId}/pin-imports/{importId}/confirm` | 创建者提交 `{places}`，共 1～5 项。每项含预览里的 `placeName`、图钉 `name`、可选 `description`，以及 `candidateRef` 或 `manualCoordinates`（WGS84 `longitude`、`latitude`）。成功返回 `data` 中的已保存图钉列表。 |
| `POST /api/cities/{cityId}/pin-imports` | 登录用户直接分析指定城市的攻略，输入和地图入口一致。任务返回 `cityId` 和空的 `mapId`，确认保存前不会新建地图。 |
| `GET`、`DELETE /api/cities/{cityId}/pin-imports/{importId}` | 仅任务创建者可在发起任务的城市轮询或停止。 |
| `POST` 任务地址后加 `/create-map` | 城市和地图任务均可调用，提交 `{name, places}`，地点格式同 `/confirm`。在任务绑定的城市创建归当前用户所有的私人地图，成功返回 `{map, pins}`。 |

Java 单实例同时运行最多 2 个分析任务，最多排队 8 个，总共保留最多 100 个任务。队列或任务容量满时返回 503。任务进入终态后保留 30 分钟。轮询得到 `GUIDE_LOGIN_REQUIRED` 或 `GUIDE_SOURCE_UNSUPPORTED` 后，调用方可直接提交攻略标题和正文。

确认导入前重新检查任务归属和地图写权限。候选坐标由后端从对应地点的预览中提取，手动坐标沿用图钉校验。整批图钉在同一事务内写入。同一有效任务只保存一次，同样的选择重复提交会返回已保存的图钉，改动选择后再次提交返回 409。如果服务重启或任务已过期，先刷新地图核对是否已保存，再决定是否重新提交。

从攻略创建地图时，地图和图钉在同一事务提交。相同地图名称和地点选择重试会返回原地图；同一份任务只能确认一次，已有地图导入和另建地图共用这条规则。

## 认证与响应

JSON 接口返回 `{code, message, data}`，`code` 与 HTTP 状态一致，错误时 `data` 为 `null`。PMTiles、头像、图钉图片和 HTML 附件成功时返回原始内容。错误通常为 400 参数问题、401 未登录、403 CSRF 或权限拒绝、404 不存在或不可见、409 冲突、413 超限、503 存储或生成不可用。

登录签发 `GUIDEPINS_SESSION`，使用 HttpOnly、SameSite=Lax 和可配置的 Secure。会话固定有效七天。数据库只保存随机令牌摘要。每次鉴权核对当前账号状态和角色，退出删除当前会话。

所有写请求先同源请求 `GET /api/auth/csrf`，取 `data.headerName` 和 `data.token` 放入请求头。登录和退出后重新取令牌。匿名发起的注册、登录和退出同样校验 CSRF。

| 方法与路径 | 请求与结果 |
| --- | --- |
| `GET /api/auth/csrf` | 返回 `{headerName, token}` 并设置 `GUIDEPINS_CSRF` Cookie。 |
| `POST /api/auth/register` | `email` 或 `phone` 二选一，另传 `password`。201 返回注册身份。 |
| `POST /api/auth/login` | 同上参数。200 返回身份并设置会话。 |
| `GET /api/auth/me` | 返回当前身份，要求有效会话。 |
| `POST /api/auth/logout` | 200，清除当前会话和 CSRF Cookie。 |

身份字段为 `id`、`email`、`phone`、`role`、`avatarPath`、`createdAt`。邮箱统一小写，电话用完整国家码，注册密码 6～128 个 UTF-16 代码单元并保留输入空格。

## 地图与图钉

| 方法与路径 | 请求与结果 |
| --- | --- |
| `GET /api/cities` | 已接入的地市。 |
| `GET /api/cities/{code}/boundary`、`GET /maps/{code}.pmtiles` | 六位行政区划代码对应的市界 GeoJSON、PMTiles。 |
| `GET /api/cities/{cityId}/maps` | 指定城市的公开地图。 |
| `GET /api/maps/{mapId}` | 有权限的地图详情与图钉。 |
| `GET /api/me/maps?cityId={uuid}` | 当前账号在该城市的地图。 |
| `POST /api/cities/{cityId}/maps` | `{name, visibility?}`，默认 `private`。201 返回管理记录。 |
| `PATCH /api/maps/{mapId}/name`、`PATCH /api/maps/{mapId}/visibility` | 分别提交 `{name}` 与 `{visibility}`。 |
| `POST /api/maps/{mapId}/pins` | 提交 `name`、`description`、WGS84 `longitude` 和 `latitude`，201 返回新增图钉。 |
| `PATCH /api/maps/{mapId}/pins/{pinId}`、`DELETE /api/maps/{mapId}/pins/{pinId}` | 修改时提交图钉业务字段，删除返回 200。 |

- 公开地图可供访客读取，私人地图限所有者。所有者可改名、切换公开状态及编辑图钉。管理员可改他人公开地图名称及图钉，公开状态由所有者设置。
- 写权限以 SQL 重新核对的当前账号状态、角色和地图归属为准。内容实际变化时更新地图时间。接口时间使用 UTC ISO 8601。
- 地图和图钉名称上限 120，图钉说明上限 2000。经纬度均校验范围。攻略确认导入复用 [PinEditingService](src/main/java/com/guidepins/publicmap/service/PinEditingService.java) 的图钉校验与写入。

## 头像

- `POST /api/auth/avatar` 接受 multipart 字段 `file`，要求当前会话与 CSRF，返回更新后的身份。输入为 JPEG 或 PNG，最大 5 MiB，宽高至多 8192，像素总数至多 1600 万。服务端重编码为 512 × 512 PNG，非方形来源中心裁切。
- `GET /api/auth/avatar` 按会话返回当前账号的 PNG，使用 `Cache-Control: no-store`。头像或可读取文件缺失时返回 404。文件引用存储在 `user_account.avatar_path`。

## 图钉配图

- 新增和修改图钉都支持 JSON 或 multipart，请求使用同一路径。multipart 的 `pin` 为 JSON，`image` 为一张 JPEG 或 PNG，最大 5 MiB。上传后按比例缩放至长边至多 1920 像素并编码为 PNG。
- 编辑时省略配图字段会保留原图。JSON 可通过 `removeImage: true` 清除。旧调用方传 `imageUrl` 的 HTTPS 字符串表示外链，空字符串表示清除。上传文件、`removeImage: true` 和字符串形式的 `imageUrl` 每次只用一项。
- 在线详情返回可空的 `imageUrl`。上传图片通过 `GET /api/maps/{mapId}/pins/{pinId}/image` 按地图读取权限提供，旧外链继续兼容。
- 头像和图钉文件均先保存文件，再更新数据库引用。事务提交后清理旧文件，回滚后清理新文件。根据文件清理日志和数据库引用核查孤立文件。多实例运行时使用共享持久化目录。

## 离线地图

`GET /api/maps/{mapId}/offline` 从南京或苏州地图生成快照，沿用在线读取权限。成功响应为 `text/html; charset=UTF-8` 的附件并带 `Cache-Control: no-store`。不支持的城市返回 400，地图不存在或不可读返回 404，瓦片超限返回 413，归档、模板缺失或生成繁忙返回 503。

快照为版本 2，包含地图、城市、时间和地点文字与坐标。全市概况瓦片为 z7～12，图钉周围约 2 公里提取 z13～16 瓦片，交叠去重。导出先在只读事务获取快照，再在事务外处理文件，最多并发两份。浏览器可通过 `file://` 断网打开，公开状态变化影响后续下载。

1. 使用 `mvn clean` 时先清理后端。
2. 在 `frontend` 执行 `npm run build:offline` 或 `npm run build`，生成 `backed/target/offline-assets/offline/viewer.html`。
3. 在 `backed` 构建 JAR，Maven 将查看器打进类路径。部署时提供南京、苏州底图和包含离线模板的 JAR。

遇到 503，先核对所下载地图的城市、PMTiles 路径以及 JAR 中是否存在 `offline/viewer.html`。前端等待上限为 120 秒，切图或退出后取消在途请求。

## 验证与发布前核对

- 在 `backed` 运行 `mvn verify`。配置 `GUIDEPINS_TEST_DB_URL` 后可执行 PostgreSQL 集成场景，也可用 `.\tools\verify-stage-two.ps1` 创建并回收隔离测试库。
- 前后端构建完成后，从仓库根目录运行 `python backed/tools/verify-ui-browser.py` 或 `python backed/tools/verify-offline-browser.py`。两者以隔离本地库和临时存储目录验证应用。
- 已有验证覆盖会话、CSRF、所有者权限、范围请求、图钉 JPEG／PNG 上传及失败回退、旧外链和离线权限。新环境先按[数据库说明](#数据库说明)核对字段，再检查上传引用目录和离线包。

## 数据库说明

统一维护开发库结构、连接角色、核对查询和迁移 SQL。业务接口的读取与写入权限见[认证与响应](#认证与响应)和[地图与图钉](#地图与图钉)。

以下结构以 2026-12-03 开发库为基准。当日先移除空的攻略关联表与攻略表，再补齐两种图钉配图引用。原有 2 张地图和 4 个图钉保持原样，字段注释与约束已核对。表中业务数量为当时快照。

2026-12-04 新增 [Agent 高德查询记录表](#7-agent-高德查询记录)。开发库现有 6 张表、45 个字段；下表保留 2026-12-03 的业务快照。

### 1. 已核实的现状

| 项目 | 实际结果 |
| --- | --- |
| 数据库 | PostgreSQL 16.9，`guidepins`，五张业务表均位于 `public`，所有者均为 `postgres` |
| 结构 | 5 张表、35 个字段，字段用途注释全部非空；34 个约束全部已验证；13 个索引全部有效 |
| UUID | city、user_account、travel_map、map_pin 四张表的 id 均默认 gen_random_uuid() |
| 数据数量 | city 13、user_account 1、travel_map 2、map_pin 4、auth_session 1 |
| 地图归属 | 两张地图均属于南京、所有者角色均为 admin、均公开；原示例地图有 4 个图钉，另一张暂无图钉 |
| 当前时区 | 2026-11-26 的 guidepins_app 连接为 Asia/Shanghai；不据此推断其他账号或所有连接的时区 |
| 触发器与 RLS | 0 个用户自定义触发器；五张表均未启用 RLS；updated_at 由业务事务维护 |
| 读取账号 | guidepins_agent 对五张表均可 SELECT，均不可 INSERT / UPDATE / DELETE |
| 应用账号 | guidepins_app 对五张表均有 SELECT / INSERT / UPDATE / DELETE；产品用户权限由后端及 SQL 条件校验 |

迁移后使用新版后端只读验证了地市、公开地图列表、地图详情及离线下载。底图、图标和生成的 HTML 均使用文件存储。

### 2. 连接与数据库账号

| 参数 | 用途 |
| --- | --- |
| 本机端点 | 127.0.0.1:5433，使用现有 FinalShell 端口转发 |
| 目标数据库 | guidepins |
| 应用运行账号 | backed/.env 当前配置 guidepins_app |
| 只读核查账号 | guidepins_agent 可用于 DBX 日常核查；新版后端以只读模式使用 guidepins_app 做迁移后的功能检查 |
| 凭据来源 | 仅从本地配置在内存读取，不写入本页、Git、命令参数或日志 |
| 维护账号 | 表所有者 postgres；DDL、角色和授权操作需由有相应权限的维护者执行 |

两个数据库登录角色均非超级用户，没有 CREATEDB、CREATEROLE、REPLICATION 或 BYPASSRLS 属性。数据库登录角色与 `user_account.role` 产品角色不是同一概念。

默认授权覆盖 postgres 在 public 新建的对象。guidepins_agent 对表和序列有 SELECT，guidepins_app 对表有 SELECT / INSERT / UPDATE / DELETE，对序列有 USAGE / SELECT。高德查询记录表采用[单独授权](#7-agent-高德查询记录)。其他创建者或 schema 需要单独核对。当前 UUID 默认值不依赖序列。

### 3. 表与字段

以下列出五张业务表的全部 35 个字段，类型、非空、默认值和用途来自系统目录。高德查询记录表的 10 个字段见[迁移 SQL 与字段注释](#7-agent-高德查询记录)。

#### 3.1 地市 `public.city`（8 个字段）

| 字段 | 类型 | 非空 | 默认值 | 用途（实际字段注释） |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | 是 | `gen_random_uuid()` | 地市业务 UUID，未指定时由数据库自动生成 |
| `code` | `text` | 是 | 无 | 唯一的六位地市行政区划代码，例如南京市为 320100 |
| `name` | `text` | 是 | 无 | 地市在选择列表中的显示名称 |
| `basemap_path` | `text` | 是 | 无 | 网站发布该地市 PMTiles 文件的路径 |
| `west` | `double precision` | 是 | 无 | 初始浏览范围西边界的 WGS84 经度 |
| `south` | `double precision` | 是 | 无 | 初始浏览范围南边界的 WGS84 纬度 |
| `east` | `double precision` | 是 | 无 | 初始浏览范围东边界的 WGS84 经度 |
| `north` | `double precision` | 是 | 无 | 初始浏览范围北边界的 WGS84 纬度 |

已登记江苏 13 个地级市，代码从 320100 至 321300，底图路径统一为 `/maps/{code}.pmtiles`。经纬度采用 WGS84，经度在前；字段只保存接口路径和视野范围，不保存 PMTiles 文件内容。南京地铁的制包更新没有改动 city 行。

#### 3.2 账号 `public.user_account`（8 个字段）

| 字段 | 类型 | 非空 | 默认值 | 用途（实际字段注释） |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | 是 | `gen_random_uuid()` | 账号业务 UUID，未指定时由数据库自动生成，会话和地图归属的关联目标 |
| `email` | `text` | 否 | 无 | 已去除首尾空白并统一转小写的唯一邮箱登录标识，未填写时为 NULL，尚未验证所有权 |
| `phone` | `text` | 否 | 无 | 规范为含国家码 E.164 格式的唯一手机号登录标识，未填写时为 NULL，尚未验证所有权 |
| `password_hash` | `text` | 是 | 无 | 密码库生成的完整密码哈希编码，包含算法参数和盐，不保存明文密码 |
| `role` | `text` | 是 | `'user'::text` | 产品角色：user 为普通用户，admin 为管理员；自助注册只能创建 user |
| `created_at` | `timestamptz` | 是 | `CURRENT_TIMESTAMP` | 账号注册时间，使用带时区时间保存 |
| `avatar_path` | `text` | 否 | 无 | 头像文件相对路径，例如 avatars/账号UUID.webp；NULL 表示使用默认头像，不保存文件内容或固定域名 |
| `status` | `smallint` | 是 | `1` | 账号状态：1 正常，0 禁用；默认 1，后端登录及每次会话鉴权均须检查当前状态 |

数据库要求邮箱或手机号至少一项非空，允许两项同时存在；当前注册／登录接口每次只接受其中一种。邮箱由后端去首尾空白、整体转小写；手机号保存含国家码的字符串。注册固定普通用户，账号状态在登录及每次会话鉴权时检查。暂不验证标识所有权，不提供找回密码、头像上传或账号管理界面。

完整密码编码由密码库生成，不保存明文密码；数据库仅校验其非空，不检查编码算法或密码强度。本次仅对 Argon2id 前缀做服务端聚合统计，没有核验现有管理员密码。

#### 3.3 会话 `public.auth_session`（4 个字段）

| 字段 | 类型 | 非空 | 默认值 | 用途（实际字段注释） |
| --- | --- | --- | --- | --- |
| `token_hash` | `text` | 是 | 无 | 32 字节随机会话令牌的 SHA-256 小写十六进制摘要，用于定位会话，不保存原始令牌 |
| `user_id` | `uuid` | 是 | 无 | 本次登录所属账号，鉴权时关联读取账号当前角色 |
| `created_at` | `timestamptz` | 是 | `CURRENT_TIMESTAMP` | 本次会话的创建时间 |
| `expires_at` | `timestamptz` | 是 | 无 | 会话绝对失效时间，阶段二由后端写为创建后 7 天，不自动续期 |

后端生成 32 字节随机令牌，原始令牌只写入同源 HttpOnly Cookie，库中仅保存 SHA-256 摘要。七天固定有效期、不自动续期；每次请求读取当前账号状态与角色，退出删除本次会话。过期清理由后端任务执行。

#### 3.4 地图 `public.travel_map`（7 个字段）

| 字段 | 类型 | 非空 | 默认值 | 用途（实际字段注释） |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | 是 | `gen_random_uuid()` | 地图业务 UUID，阶段一已有地图迁移时保持不变 |
| `city_id` | `uuid` | 是 | 无 | 地图所属地市及使用的底图 |
| `name` | `text` | 是 | 无 | 地图列表和详情的显示名称，不同地图允许重名 |
| `owner_id` | `uuid` | 是 | 无 | 地图所有者账号，公开和私人地图均必须有所有者，现有地图迁移给管理员 |
| `visibility` | `text` | 是 | `'private'::text` | 可见性：private 仅所有者可访问，public 所有人可浏览；新地图默认 private |
| `created_at` | `timestamptz` | 是 | `CURRENT_TIMESTAMP` | 地图创建时间；阶段一旧地图缺少历史记录，以阶段二迁移时间代填 |
| `updated_at` | `timestamptz` | 是 | `CURRENT_TIMESTAMP` | 地图内容或公开状态最近一次实际修改成功的时间，由业务事务维护；旧地图以迁移时间代填 |

所有者由后端从会话取得，新建地图默认私人。没有更新时间触发器；名称、可见性或图钉实际变化时，由同一业务事务更新地图时间；无变化、失败或回滚不推进。浏览、登录和离线下载不修改地图更新时间。

原示例地图当前创建时间为北京时间 2026-11-24 11:11:21.414727，最近更新时间为 2026-11-24 19:30:25.189586；二者不再相等。旧地图的迁移代填时间不能当作真实历史创建时间。

#### 3.5 图钉 `public.map_pin`（8 个字段）

| 字段 | 类型 | 非空 | 默认值 | 用途（实际字段注释） |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | 是 | `gen_random_uuid()` | 图钉业务 UUID，未指定时由数据库自动生成 |
| `map_id` | `uuid` | 是 | 无 | 图钉所属的业务地图 |
| `name` | `text` | 是 | 无 | 图钉及详情中的显示名称 |
| `description` | `text` | 否 | 无 | 点开图钉时显示的说明，可为空 |
| `longitude` | `double precision` | 是 | 无 | 落点的 WGS84 经度，单位为度 |
| `latitude` | `double precision` | 是 | 无 | 落点的 WGS84 纬度，单位为度 |
| `image_url` | `text` | 否 | 无 | 图钉已有的 HTTPS 外链配图，上传文件时为空 |
| `image_path` | `text` | 否 | 无 | 图钉上传配图在服务端目录内的相对文件名，空值表示未上传文件 |

图钉通过所属地图继承读取与维护权限，不重复保存所有者或公开状态。新增、修改位置与说明、删除已实现。

#### 3.6 主键与时间使用规则

city、user_account、travel_map 和 map_pin 插入时省略 id 或使用 DEFAULT，由数据库生成 UUID。auth_session 以令牌摘要为主键，amap_poi_response 使用自动生成的 bigint 主键。MyBatis 保持 id-type 配置为 input，业务写 SQL 使用 INSERT ... RETURNING 取得数据库默认主键。

所有时间字段均为 timestamptz。连接时区只影响显示，不改变保存的时间点；2026-11-26 的应用连接为 Asia/Shanghai，产品界面的地图时间及离线保存时间已按北京时间展示。

#### 3.7 已执行的头像与状态增量

开发库已于 2026-11-24 添加 `avatar_path` 和 `status`。账号表共 8 列、10 个约束。执行记录和 SQL 见[账号头像和状态](#账号头像和状态)。

### 4. 约束、索引与关系

| 表 | 字段数 | 约束数 | 实际索引 |
| --- | --- | --- | --- |
| `auth_session` | 4 | 4 | `auth_session_pkey`、`ix_auth_session_expires_at`、`ix_auth_session_user_id` |
| `city` | 8 | 7 | `city_pkey`、`uq_city_code` |
| `map_pin` | 8 | 7 | `ix_map_pin_map_id`、`map_pin_pkey` |
| `travel_map` | 7 | 6 | `ix_travel_map_city_id`、`ix_travel_map_owner_city_updated`、`travel_map_pkey` |
| `user_account` | 8 | 10 | `uq_user_account_email`、`uq_user_account_phone`、`user_account_pkey` |
| `amap_poi_response` | 10 | 8 | `amap_poi_response_pkey`、`uq_amap_poi_response_task_request`、`idx_amap_poi_response_expires_at` |

| 外键所在表 | 实际引用与删除规则 |
| --- | --- |
| `auth_session` | `FOREIGN KEY (user_id) REFERENCES user_account(id) ON DELETE CASCADE` |
| `map_pin` | `FOREIGN KEY (map_id) REFERENCES travel_map(id) ON DELETE RESTRICT` |
| `travel_map` | `FOREIGN KEY (city_id) REFERENCES city(id) ON DELETE RESTRICT` |
| `travel_map` | `FOREIGN KEY (owner_id) REFERENCES user_account(id) ON DELETE RESTRICT` |

主键与唯一约束的支撑索引包含在 16 个索引内。地图个人列表索引为 (owner_id, city_id, updated_at DESC, id)，图钉通过 map_id 索引按地图读取。

```mermaid
erDiagram
    user_account ||--o{ auth_session : "登录会话"
    user_account ||--o{ travel_map : "拥有"
    city ||--o{ travel_map : "所属地市"
    travel_map ||--o{ map_pin : "包含图钉"
```

### 5. DBX 只读核对

目标数据库为 `guidepins`。使用 `guidepins_agent` 或有读取权限的 `guidepins_app`，在同一连接运行所需查询。需要一致快照时使用只读可重复读事务，核对后回滚。

#### 连接和时区

```sql
SELECT current_database() AS database_name, current_user AS database_role,
       current_setting('server_version') AS server_version,
       current_setting('TimeZone') AS session_timezone,
       current_setting('transaction_read_only') AS transaction_read_only;
```

#### 字段、默认值和注释

```sql
SELECT c.relname AS table_name, a.attnum AS ordinal_position,
       a.attname AS column_name, format_type(a.atttypid, a.atttypmod) AS data_type,
       a.attnotnull AS not_null, pg_get_expr(d.adbin, d.adrelid) AS column_default,
       col_description(c.oid, a.attnum) AS column_comment
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
  AND a.attnum > 0 AND NOT a.attisdropped
ORDER BY c.relname, a.attnum;
```

#### 约束、索引和触发器

```sql
SELECT t.relname AS table_name, c.conname AS constraint_name,
       c.convalidated AS validated, pg_get_constraintdef(c.oid) AS definition
FROM pg_catalog.pg_constraint c
JOIN pg_catalog.pg_class t ON t.oid = c.conrelid
JOIN pg_catalog.pg_namespace n ON n.oid = t.relnamespace
WHERE n.nspname = 'public'
ORDER BY t.relname, c.conname;

SELECT tablename, indexname, indexdef
FROM pg_catalog.pg_indexes WHERE schemaname = 'public'
ORDER BY tablename, indexname;

SELECT c.relname AS table_name, t.tgname AS trigger_name,
       pg_get_triggerdef(t.oid) AS definition
FROM pg_catalog.pg_trigger t
JOIN pg_catalog.pg_class c ON c.oid = t.tgrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND NOT t.tgisinternal
ORDER BY c.relname, t.tgname;
```

#### 业务量与会话概况

```sql
SELECT 'city' AS table_name, count(*) AS row_count FROM public.city
UNION ALL SELECT 'user_account', count(*) FROM public.user_account
UNION ALL SELECT 'auth_session', count(*) FROM public.auth_session
UNION ALL SELECT 'travel_map', count(*) FROM public.travel_map
UNION ALL SELECT 'map_pin', count(*) FROM public.map_pin;

SELECT role, status, count(*) AS account_count,
       count(*) FILTER (WHERE email IS NOT NULL) AS with_email,
       count(*) FILTER (WHERE phone IS NOT NULL) AS with_phone,
       count(*) FILTER (WHERE password_hash LIKE '$argon2id$%') AS argon2id_format_count
FROM public.user_account GROUP BY role, status ORDER BY role, status;

SELECT count(*) AS session_count,
       count(*) FILTER (WHERE expires_at > CURRENT_TIMESTAMP) AS active_sessions,
       count(*) FILTER (WHERE expires_at <= CURRENT_TIMESTAMP) AS expired_sessions
FROM public.auth_session;
```

#### 地图归属和图钉数

```sql
SELECT m.id, c.code AS city_code, m.visibility, u.role AS owner_role,
       m.created_at AT TIME ZONE 'Asia/Shanghai' AS created_at_beijing,
       m.updated_at AT TIME ZONE 'Asia/Shanghai' AS updated_at_beijing,
       (SELECT count(*) FROM public.map_pin p WHERE p.map_id = m.id) AS pin_count
FROM public.travel_map m
JOIN public.city c ON c.id = m.city_id
JOIN public.user_account u ON u.id = m.owner_id
ORDER BY c.code, m.id;
```

#### 现行角色权限和默认授权

```sql
SELECT r.rolname AS role_name, c.relname AS table_name,
       has_table_privilege(r.oid, c.oid, 'SELECT') AS can_select,
       has_table_privilege(r.oid, c.oid, 'INSERT') AS can_insert,
       has_table_privilege(r.oid, c.oid, 'UPDATE') AS can_update,
       has_table_privilege(r.oid, c.oid, 'DELETE') AS can_delete
FROM pg_catalog.pg_roles r CROSS JOIN pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE r.rolname IN ('guidepins_agent', 'guidepins_app')
  AND n.nspname = 'public' AND c.relkind IN ('r', 'p')
ORDER BY r.rolname, c.relname;

SELECT pg_get_userbyid(d.defaclrole) AS object_creator,
       n.nspname AS schema_name, d.defaclobjtype AS object_type,
       r.rolname AS grantee, a.privilege_type
FROM pg_catalog.pg_default_acl d
LEFT JOIN pg_catalog.pg_namespace n ON n.oid = d.defaclnamespace
CROSS JOIN LATERAL aclexplode(d.defaclacl) a
JOIN pg_catalog.pg_roles r ON r.oid = a.grantee
WHERE r.rolname IN ('guidepins_agent', 'guidepins_app')
ORDER BY object_creator, schema_name, object_type, grantee, privilege_type;
```

### 6. 授权和已执行的迁移

以下脚本集中记录开发库使用过的授权和增量。已有开发库先用第 5 节确认当前状态。迁移前明确目标库与缺少的对象。需要执行时使用 DBX 的 `guidepins` 连接，由对象所有者或有对应权限的维护账号操作，每个脚本作为独立事务。历史表定义以应用现行字段和版本记录为准。

#### 应用账号授权

以下是五张业务表的历史授权脚本，使用了全 schema 的对象授权。已建高德查询记录表的环境若需要重放该脚本，随后按第 7 节恢复查询记录表及其序列的单独权限。

```sql
BEGIN;

-- 为 public 业务表授予读写权限，具体数据访问仍由后端与 SQL 条件判断。
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO guidepins_app;

-- 以后由 postgres 新建的表同样自动授权，避免新增表时漏配。
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO guidepins_app;

-- UUID 主键使用 gen_random_uuid()，暂不依赖序列；预留给后续自增字段与导出脚本。
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO guidepins_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO guidepins_app;

COMMIT;
```

#### 账号头像和状态

开发库已于 2026-11-24 执行。仅当目标环境缺少这两个字段及对应约束时按实际结构应用。脚本保留执行时的注释，现行头像文件格式见[头像接口](#头像)。

```sql
BEGIN;

DO $$
BEGIN
    IF current_database() <> 'guidepins' THEN
        RAISE EXCEPTION '请切换连接到 guidepins 数据库';
    END IF;
END;
$$;

ALTER TABLE public.user_account
    ADD COLUMN avatar_path text,
    ADD COLUMN status smallint NOT NULL DEFAULT 1,
    ADD CONSTRAINT ck_user_account_avatar_path
        CHECK (avatar_path IS NULL OR btrim(avatar_path) <> ''),
    ADD CONSTRAINT ck_user_account_status
        CHECK (status IN (0, 1));

COMMENT ON COLUMN public.user_account.avatar_path
    IS '头像文件相对路径，例如 avatars/账号UUID.webp；NULL 表示使用默认头像，不保存文件内容或固定域名';
COMMENT ON COLUMN public.user_account.status
    IS '账号状态：1 正常，0 禁用；默认 1，后端登录及每次会话鉴权均须检查当前状态';

COMMIT;
```

#### 移除旧攻略表

开发库于 2026-12-03 17:25 执行，两张旧表在删除前均为空。这段历史脚本仅用于仍存在旧空表、并已切换到新版应用的同类开发环境。脚本会在有数据或存在外部依赖时中止。

```sql
BEGIN;
SET LOCAL lock_timeout = '5s';

DO $migration$
BEGIN
    IF current_database() <> 'guidepins' THEN
        RAISE EXCEPTION '本迁移仅适用于 guidepins 开发库';
    END IF;

    IF to_regclass('public.guide') IS NOT NULL THEN
        LOCK TABLE public.guide IN ACCESS EXCLUSIVE MODE;
        IF EXISTS (SELECT FROM public.guide) THEN
            RAISE EXCEPTION 'guide 表仍有数据，请先确认处理方式';
        END IF;
    END IF;

    IF to_regclass('public.pin_guide') IS NOT NULL THEN
        LOCK TABLE public.pin_guide IN ACCESS EXCLUSIVE MODE;
        IF EXISTS (SELECT FROM public.pin_guide) THEN
            RAISE EXCEPTION 'pin_guide 表仍有数据，请先确认处理方式';
        END IF;
    END IF;
END;
$migration$;

DROP TABLE IF EXISTS public.pin_guide RESTRICT;
DROP TABLE IF EXISTS public.guide RESTRICT;
COMMIT;
```

```sql
SELECT to_regclass('public.pin_guide') IS NULL AS pin_guide_removed,
       to_regclass('public.guide') IS NULL AS guide_removed,
       (SELECT count(*) FROM public.map_pin) AS pin_count,
       (SELECT count(*) FROM public.travel_map) AS map_count;
```

#### 图钉配图引用

开发库于 2026-12-03 先后添加 `image_url` 和 `image_path`。外链兼容规则见[图钉配图接口](#图钉配图)。先查字段，旧库缺少 `image_url` 才执行第一个脚本，已有 `image_url` 且缺少 `image_path` 才执行第二个脚本。两列都存在后再复核配图数量。

```sql
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.map_pin
    ADD COLUMN image_url text,
    ADD CONSTRAINT ck_map_pin_image_url CHECK (
        image_url IS NULL OR
        (char_length(image_url) <= 2048 AND image_url ~* '^https://[^[:space:]]+$')
    );

COMMENT ON COLUMN public.map_pin.image_url IS
    '图钉已有的 HTTPS 外链配图，上传文件时为空';

COMMIT;
```

```sql
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.map_pin
    ADD COLUMN image_path text,
    ADD CONSTRAINT ck_map_pin_image_path CHECK (
        image_path IS NULL OR
        (image_url IS NULL AND image_path ~ '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}\.png$')
    );

COMMENT ON COLUMN public.map_pin.image_path IS
    '图钉上传配图在服务端目录内的相对文件名，空值表示未上传文件';
COMMENT ON COLUMN public.map_pin.image_url IS
    '图钉已有的 HTTPS 外链配图，上传文件时为空';

COMMIT;
```

```sql
SELECT attname AS column_name,
       col_description(attrelid, attnum) AS purpose
FROM pg_catalog.pg_attribute
WHERE attrelid = 'public.map_pin'::regclass
  AND attname IN ('image_path', 'image_url');
```

```sql
SELECT count(*) AS pin_count,
       count(image_url) AS legacy_pictures,
       count(image_path) AS uploaded_pictures
FROM public.map_pin;
```

### 7. Agent 高德查询记录

2026-12-04 已在远程开发库 `guidepins` 建立 `public.amap_poi_response`。DBX 核实表由 `postgres` 所有，10 个字段的注释齐全，8 个约束已验证，3 个索引有效。建表后有 0 条记录。

每次实际高德调用占一行，按任务 UUID 和调用序号关联。查询参数排除密钥和签名，响应体以文本原样留存。网络异常等没有响应体的情况，通过结果分类和错误码记录。应用账号 `guidepins_app` 可查询和追加记录，核查账号 `guidepins_agent` 可查询记录。

`expires_at` 由数据库根据 `fetched_at` 加一个 UTC 日历年生成。到期记录的定时清理待接入，当前由到期索引支持后续维护。

以下是已执行的迁移。仅在其他目标环境缺少此表时应用。在 DBX 选择对应的 `guidepins` 开发库维护连接，启用自动提交并整段执行显式事务。

```sql
BEGIN;

DO $migration$
BEGIN
    IF current_database() <> 'guidepins' THEN
        RAISE EXCEPTION '本迁移仅适用于 guidepins 开发库';
    END IF;
END;
$migration$;

CREATE TABLE public.amap_poi_response (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id uuid NOT NULL,
    request_no smallint NOT NULL CHECK (request_no > 0),
    query_params jsonb NOT NULL CHECK (
        jsonb_typeof(query_params) = 'object'
        AND NOT (query_params ?| ARRAY['key', 'sig'])
    ),
    response_body text,
    http_status smallint CHECK (http_status BETWEEN 100 AND 599),
    result_kind text NOT NULL CHECK (result_kind IN ('matches', 'empty', 'error')),
    error_code text,
    fetched_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz GENERATED ALWAYS AS (
        ((fetched_at AT TIME ZONE 'UTC') + INTERVAL '1 year') AT TIME ZONE 'UTC'
    ) STORED NOT NULL,
    CONSTRAINT uq_amap_poi_response_task_request UNIQUE (task_id, request_no),
    CONSTRAINT ck_amap_poi_response_http CHECK (
        (response_body IS NULL OR http_status IS NOT NULL)
        AND (result_kind = 'error' OR (
            http_status IS NOT NULL AND http_status BETWEEN 200 AND 299 AND response_body IS NOT NULL
        ))
    ),
    CONSTRAINT ck_amap_poi_response_error CHECK (
        (result_kind = 'error') = (error_code IS NOT NULL)
    )
);

COMMENT ON TABLE public.amap_poi_response IS 'Agent 的高德地点查询记录，每次实际请求占一行，留存一年';
COMMENT ON COLUMN public.amap_poi_response.id IS '高德查询记录编号，由数据库生成';
COMMENT ON COLUMN public.amap_poi_response.task_id IS '发起查询的 Agent 分析任务 UUID，用于关联同一次攻略分析';
COMMENT ON COLUMN public.amap_poi_response.request_no IS '本任务内实际发出的高德请求序号，从 1 开始，失败请求也占用序号';
COMMENT ON COLUMN public.amap_poi_response.query_params IS '发给高德的有效查询参数，排除 API 密钥和请求签名';
COMMENT ON COLUMN public.amap_poi_response.response_body IS '收到的高德完整响应体文本，未收到响应体时为空';
COMMENT ON COLUMN public.amap_poi_response.http_status IS '收到的 HTTP 状态码，未收到 HTTP 响应时为空';
COMMENT ON COLUMN public.amap_poi_response.result_kind IS '查询结果分类，matches 表示有候选，empty 表示无候选，error 表示失败';
COMMENT ON COLUMN public.amap_poi_response.error_code IS '失败时的高德业务错误码或服务归类错误码，成功时为空';
COMMENT ON COLUMN public.amap_poi_response.fetched_at IS '查询结束时间，未提供时使用数据库写入时钟';
COMMENT ON COLUMN public.amap_poi_response.expires_at IS '自查询结束起满一个 UTC 日历年的到期时间，供清理时定位';

CREATE INDEX idx_amap_poi_response_expires_at
    ON public.amap_poi_response (expires_at);

REVOKE ALL ON TABLE public.amap_poi_response FROM guidepins_app, guidepins_agent;
GRANT SELECT, INSERT ON TABLE public.amap_poi_response TO guidepins_app;
GRANT SELECT ON TABLE public.amap_poi_response TO guidepins_agent;
REVOKE ALL ON SEQUENCE public.amap_poi_response_id_seq FROM guidepins_app, guidepins_agent;
GRANT USAGE ON SEQUENCE public.amap_poi_response_id_seq TO guidepins_app;

COMMIT;
```
