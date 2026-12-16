# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS frontend-build
WORKDIR /workspace/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ ./
# 构建前端时同时生成供 Java 打包的离线查看器。
RUN npm run build

FROM maven:3.10.2-eclipse-temurin-25-noble AS backend-build
WORKDIR /workspace/backed
COPY backed/pom.xml ./
COPY backed/src/main/ ./src/main/
COPY --from=frontend-build /workspace/backed/target/offline-assets/ ./target/offline-assets/
RUN --mount=type=cache,target=/root/.m2 mvn -B -Dmaven.test.skip=true package

FROM eclipse-temurin:25-jre-noble AS backend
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

FROM python:3.12-slim-bookworm AS agent
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY agent/requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt \
    && groupadd --gid 10001 guidepins \
    && useradd --uid 10001 --gid guidepins --create-home --shell /usr/sbin/nologin guidepins
COPY agent/guidepins_agent/ ./guidepins_agent/
USER guidepins
EXPOSE 8123
CMD ["python", "-m", "uvicorn", "guidepins_agent.api:app", "--host", "0.0.0.0", "--port", "8123"]

FROM nginx:stable-alpine AS web
COPY deploy/nginx-container.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend-build /workspace/frontend/dist/ /usr/share/nginx/html/
