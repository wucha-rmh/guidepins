# 拾点地图 GuidePins

拾点地图用于按城市整理旅行地点。可以浏览江苏 13 个地市的公开地图，创建自己的地图，添加图钉和照片，也可以从旅行攻略提取地点，确认后导入地图。 [打开拾点地图](https://111.228.33.235/)

## 项目结构

| 目录 | 职责 |
| --- | --- |
| `frontend/` | Vue、TypeScript 和 MapLibre，提供地图浏览、编辑和攻略导入界面。 |
| `backed/` | Java 25 和 Spring Boot，提供账号、地图、图钉和图片 API，业务数据存放在 PostgreSQL。 |
| `agent/` | Python 攻略分析服务，提取地点并通过高德查询候选。 |
| `deploy/` | Nginx 配置示例、部署变量模板和一键更新脚本。 |

## 本地开发

先准备 PostgreSQL 和 Java 后端，再启动 Vue 开发服务。 [后端运行说明](backed/README.md) · [前端运行说明](frontend/README.md)

## 部署与更新

Docker Compose 运行 Vue 静态站点、Java 后端和 Python Agent，连接已有 PostgreSQL。宿主机 Nginx 提供公网 HTTPS。 [首次部署说明](backed/README.md#docker-部署)

服务器拉取包含更新脚本的版本后，日常发布运行以下命令。

```bash
bash /opt/guidepins/deploy/update.sh
```

脚本拉取 `origin/master`，有待部署的提交时先构建镜像，再切换容器。每次运行都会检查公网首页和城市 API。
