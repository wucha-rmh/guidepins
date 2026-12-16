# 拾点地图后端

Spring Boot / Java 25 后端，使用 MyBatis XML、MyBatis-Plus 和 PostgreSQL。提供地市与底图（江苏 13 个地市，按城市代码提供 PMTiles 与市界）、公共地图与图钉读取，阶段二的注册登录、数据库会话和私人地图管理、阶段三的图钉编辑，以及阶段四的南京单文件离线下载。

## 模块

| 模块 | 职责 |
| --- | --- |
| `auth` | 注册、密码登录、会话、CSRF、当前请求身份与头像上传／读取 |
| `city` | 地市目录和底图描述 |
| `publicmap` | 公开列表、地图详情、我的地图及地图元数据管理 |
| `basemap` | 按代码读各地市 PMTiles 与市界，PMTiles 支持 HTTP Range / 206 |
| `offline` | 南京地图的权限快照、全市简图与地点周边瓦片提取、单文件离线下载 |
| `config` | 统一的安全配置、Bean 装配和 PostgreSQL UUID 类型处理 |
| `common` | 统一 JSON 响应契约与过滤器／容器错误输出等公共代码 |

各功能模块按 controller、service、mapper、domain 组织；数据库实体在 mapper.entity，SQL 接口在 mapper.mybatis，适配实现在 mapper.impl，SQL 在 resources/mapper。组件依赖使用 `@Autowired`。

## 本地运行

需要 Java 25、Maven 和可访问的 `guidepins` PostgreSQL 连接。先核对账号头像／状态增量，并按[数据库接入说明](docs/阶段二数据库接入.md)配置专用应用账号；原 `guidepins_agent` 仅有读取权限，不能运行新增写接口。

从 `backed` 目录执行：

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# 保留已有配置，填写应用账号的真实密码；本地 HTTP 设置 GUIDEPINS_COOKIE_SECURE=false。
mvn spring-boot:run
```

`.env` 使用 Java Properties 格式，已被 Git 忽略。不要提交真实密码。默认端口 8080，可通过 `GUIDEPINS_SERVER_PORT` 修改；数据库地址、用户、密码通过 `GUIDEPINS_DB_URL`、`GUIDEPINS_DB_USER`、`GUIDEPINS_DB_PASSWORD` 指定。

从仓库根目录或 `backed` 目录启动均支持读取对应的 `.env` / `backed/.env`；若两者都存在，以后加载的 `backed/.env` 为准。底图根目录由 `GUIDEPINS_BASEMAP_ROOT` 指定，默认 `./map/江苏省地图数据/城市`，相对路径会从当前工作目录向上探测三层，因此仓库根与 `backed` 目录启动都能命中。

正式环境使用 HTTPS 同源代理，并保持 `GUIDEPINS_COOKIE_SECURE=true`。前端写请求先获取 CSRF 令牌；注册、登录、退出同样校验。

JSON 接口统一返回 `{code, message, data}`，`code` 与 HTTP 状态码一致，失败时 `data` 为 `null`；查询、身份、CSRF 令牌等内容均从 `data` 读取。退出成功返回 200 与“退出成功”。PMTiles 仍使用二进制及 Range / 206。

## 接口与验收

- [阶段二接口与接入说明](docs/阶段二接口与接入说明.md)：参数、响应、Cookie、CSRF、权限规则及前端调用例子。
- [阶段二数据库接入](docs/阶段二数据库接入.md)：DBX 最小授权 SQL 与执行顺序。
- [阶段二后端验收记录](docs/阶段二后端验收记录.md)：本轮实际验证与待验收条件。
- [项目进度](../docs/项目进度.md)：分阶段状态，用户确认前不标记验收完成。
- [图钉图片链接迁移](docs/图钉图片链接迁移.md)记录在线图钉的图片字段和写入契约。
- [图钉图片上传迁移](docs/图钉图片上传迁移.md)记录文件引用、存储目录、上传接口和读图权限。
- [阶段四南京离线地图](docs/阶段四南京离线地图.md)：下载接口、前端模板构建顺序、离线使用与集中验证。
- [数据库现状核对](docs/数据库现状核对.md)：2026-11-26 真实库只读核查的结构、业务数量、实际授权及连接时区。
- [账号头像上传](docs/账号头像上传.md)：上传接口、文件存储配置与一致性规则，复用既有头像字段。

```powershell
mvn verify
# 完整集中验证：独立本机 PostgreSQL + 最小授权账号 + Maven。
.\tools\verify-stage-two.ps1
```

普通 Maven 验证会运行模块测试；未设置隔离测试库地址时，PostgreSQL 集成测试明确跳过。完整脚本需要 PostgreSQL 的 `initdb`、`pg_ctl`、`psql` 位于 PATH 中，不连接或修改远程业务库。

## 当前范围

地图默认私人，公开地图可供访客读取，私人地图仅所有者可读；管理员可修改他人公开地图名称，不能访问他人私人地图或替他人切换公开状态。注册固定普通用户，可上传自己的头像；暂不验证邮箱／手机号所有权，不提供找回密码或其他账号管理页面。

阶段二已提供注册登录、会话与私人地图管理；阶段三提供图钉的新增、改位置、改名与删除。写权限条件内联在 SQL 中，内容真变化时才推进地图更新时间。南京支持单文件离线下载，构建后端前需先在前端执行 `npm run build` 或 `npm run build:offline` 生成查看器模板。真实业务库的字段迁移、运行账号授权及联调须按接入说明完成。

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
