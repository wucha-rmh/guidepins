#!/usr/bin/env bash
set -euo pipefail

step='检查部署目录'
trap 'status=$?; printf "%s失败（退出码 %s）\n" "$step" "$status" >&2; exit "$status"' ERR

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
env_file=${GUIDEPINS_DEPLOY_ENV_FILE:-/etc/guidepins/compose.env}
public_url=${GUIDEPINS_PUBLIC_URL:-https://111.228.33.235}
public_url=${public_url%/}
compose=(docker compose --env-file "$env_file")

# 锁跟随当前 Git 工作区，避免两次更新同时拉取或切换容器。
git_dir=$(git rev-parse --absolute-git-dir)
exec 9>"$git_dir/guidepins-update.lock"
if ! flock -n 9; then
    printf '已有更新正在运行\n' >&2
    exit 1
fi

if [[ $(git branch --show-current) != master || -n $(git status --porcelain) ]]; then
    printf '请在干净的 master 工作区运行更新\n' >&2
    exit 1
fi

# 保存已切换的提交，拉取之后构建失败时仍能在下次运行重试。
revision_file="$git_dir/guidepins-deployed-revision"
save_deployed_revision() {
    printf '%s\n' "$1" > "$revision_file.tmp"
    mv -f -- "$revision_file.tmp" "$revision_file"
}

step='读取部署版本'
if [[ -f $revision_file ]]; then
    deployed_revision=$(<"$revision_file")
else
    deployed_revision=$(git rev-parse HEAD)
    save_deployed_revision "$deployed_revision"
fi

step='拉取 origin/master'
git pull --ff-only origin master
revision=$(git rev-parse HEAD)

if [[ $revision != "$deployed_revision" ]]; then
    step='检查 Compose 配置'
    "${compose[@]}" config --quiet

    # 镜像全部构建成功后，才允许 Compose 重建正在运行的容器。
    step='构建镜像'
    COMPOSE_PARALLEL_LIMIT=1 "${compose[@]}" build

    step='切换并等待容器就绪'
    "${compose[@]}" up -d --no-build --wait --wait-timeout 150

    step='记录已切换版本'
    save_deployed_revision "$revision"
else
    printf '当前提交已部署，仅检查公网访问\n'
fi

curl_options=(--fail --silent --show-error --noproxy '*' --proto '=https'
              --connect-timeout 5 --max-time 15 --retry 2 --retry-connrefused)
step='验证公网首页'
page=$(curl "${curl_options[@]}" "$public_url/")
[[ $page == *'<title>拾点地图</title>'* ]]

# 校验实际 API 数据，避免把代理错误页或前端兜底页误判为可用。
step='验证公网城市 API'
curl "${curl_options[@]}" "$public_url/api/cities" | python3 -c '
import json
import sys

response = json.load(sys.stdin)
if not isinstance(response, dict) or response.get("code") != 200:
    raise SystemExit("城市 API 未返回成功响应")
cities = response.get("data")
if not isinstance(cities, list) or not cities:
    raise SystemExit("城市 API 未返回有效的城市列表")
'

printf '当前版本 %.7s，公网首页和城市 API 验证通过\n' "$revision"
