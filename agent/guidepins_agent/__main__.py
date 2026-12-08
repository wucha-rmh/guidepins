"""在本机回环地址启动独立 Agent。"""

import argparse
import asyncio
import sys

import uvicorn


def main():
    parser = argparse.ArgumentParser(description="启动拾点地图 Python Agent")
    parser.add_argument("--port", type=int, default=8123)
    args = parser.parse_args()
    server = uvicorn.Server(uvicorn.Config("guidepins_agent.api:app", host="127.0.0.1", port=args.port))
    # psycopg 的异步连接在 Windows 使用 Selector 事件循环。
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        runner.run(server.serve())


if __name__ == "__main__":
    main()
