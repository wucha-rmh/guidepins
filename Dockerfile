# syntax=docker/dockerfile:1

# 基础镜像集中维护。升级时一起更新标签和多架构清单的 digest。
ARG NODE_IMAGE=node:24-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8
ARG MAVEN_IMAGE=maven:3.10.2-eclipse-temurin-25-noble@sha256:db9554e1ea4a75d085d4bd2b66ea3d637cdf71c964823a1302d18b21bd60a558
ARG JAVA_RUNTIME_IMAGE=eclipse-temurin:25-jre-noble@sha256:4d4dcd22a86e89648ddee73ca484ae307df38d26c33a7475fe0b0458d2da2c0e
ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ARG NGINX_IMAGE=nginx:stable-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce

FROM ${NODE_IMAGE} AS frontend-build
WORKDIR /workspace/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ ./
# 构建前端时同时生成供 Java 打包的离线查看器。
RUN npm run build

FROM ${MAVEN_IMAGE} AS backend-build
WORKDIR /workspace/backed
COPY backed/pom.xml ./
COPY backed/src/main/ ./src/main/
COPY --from=frontend-build /workspace/backed/target/offline-assets/ ./target/offline-assets/
RUN --mount=type=cache,target=/root/.m2 mvn -B -Dmaven.test.skip=true package

FROM ${JAVA_RUNTIME_IMAGE} AS backend
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 guidepins \
    && useradd --uid 10001 --gid guidepins --no-create-home --shell /usr/sbin/nologin guidepins \
    && install -d -o guidepins -g guidepins /var/lib/guidepins/avatars /var/lib/guidepins/pin-images /var/log/guidepins
COPY --from=backend-build /workspace/backed/target/guidepins-backend-0.1.0-SNAPSHOT.jar ./guidepins.jar
ENV GUIDEPINS_LOGGING_OPERATIONS_FILE=/var/log/guidepins/operations.log
USER guidepins
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app/guidepins.jar"]

FROM ${PYTHON_IMAGE} AS agent
# GUIDEPINS_PIP_INDEX_URL 指定 Agent 构建时使用的 PyPI 下载源。
ARG GUIDEPINS_PIP_INDEX_URL=https://pypi.org/simple
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY agent/requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip pip install --index-url "$GUIDEPINS_PIP_INDEX_URL" -r requirements.txt \
    && groupadd --gid 10001 guidepins \
    && useradd --uid 10001 --gid guidepins --create-home --shell /usr/sbin/nologin guidepins
COPY agent/guidepins_agent/ ./guidepins_agent/
USER guidepins
EXPOSE 8123
CMD ["python", "-m", "uvicorn", "guidepins_agent.api:app", "--host", "0.0.0.0", "--port", "8123"]

FROM ${NGINX_IMAGE} AS web
COPY deploy/nginx-container.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend-build /workspace/frontend/dist/ /usr/share/nginx/html/
