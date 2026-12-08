"""从现有本地配置或运行环境加载服务参数。"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    deepseek_key: str = field(repr=False)
    amap_key: str = field(repr=False)
    database_url: str = field(repr=False)
    database_user: str | None = None
    database_password: str | None = field(default=None, repr=False)
    model: str = "deepseek-flash"
    analyze_timeout: int = 90

    @classmethod
    def load(cls) -> "Settings":
        values = {
            **dotenv_values(ROOT / "backed" / ".env"),
            **dotenv_values(ROOT / ".env.amap.local"),
            **os.environ,
        }
        required = ("DEEPSEEK_API_KEY", "AMAP_WEB_KEY", "GUIDEPINS_DB_URL")
        missing = [key for key in required if not values.get(key)]
        if missing:
            raise RuntimeError("缺少 Agent 配置：" + "、".join(missing))

        database_url = values["GUIDEPINS_DB_URL"].removeprefix("jdbc:")
        if not database_url.startswith(("postgresql://", "postgres://")):
            raise RuntimeError("GUIDEPINS_DB_URL 必须是 PostgreSQL 连接 URI")
        try:
            timeout = int(values.get("GUIDEPINS_AGENT_TIMEOUT") or "90")
        except ValueError:
            raise RuntimeError("GUIDEPINS_AGENT_TIMEOUT 必须是整数秒") from None
        if not 10 <= timeout <= 300:
            raise RuntimeError("GUIDEPINS_AGENT_TIMEOUT 必须在 10 到 300 秒之间")

        return cls(
            deepseek_key=values["DEEPSEEK_API_KEY"],
            amap_key=values["AMAP_WEB_KEY"],
            database_url=database_url,
            database_user=values.get("GUIDEPINS_DB_USER") or None,
            database_password=values.get("GUIDEPINS_DB_PASSWORD") or None,
            model=values.get("GUIDEPINS_AGENT_MODEL") or "deepseek-flash",
            analyze_timeout=timeout,
        )
