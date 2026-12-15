"""装配独立服务的模型、外部客户端和攻略分析用例。"""

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

import httpx
from langchain_openai import ChatOpenAI

from .guide_import.adapters.amap import AmapPoiClient
from .guide_import.adapters.postgres import PostgresPoiHistory
from .guide_import.adapters.site_reader import SiteArticleReader
from .guide_import.agent import LangChainGuideAgent
from .guide_import.analysis import GuideImportService
from .settings import Settings


@asynccontextmanager
async def create_guide_import_service() -> AsyncIterator[GuideImportService]:
    settings = Settings.load()
    # 常规 HTTP 日志不应输出带高德密钥的查询 URL。
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    async with AsyncExitStack() as stack:
        client = await stack.enter_async_context(httpx.AsyncClient(trust_env=False))
        sync_client = stack.enter_context(httpx.Client(trust_env=False))
        model = ChatOpenAI(
            model=settings.model,
            base_url="https://api.deepseek.com",
            api_key=settings.deepseek_key,
            extra_body={"thinking": {"type": "disabled"}},
            max_tokens=3500,
            timeout=30,
            max_retries=0,
            use_responses_api=False,
            http_client=sync_client,
            http_async_client=client,
        )
        yield GuideImportService(
            reader=SiteArticleReader(),
            agent=LangChainGuideAgent(model),
            poi=AmapPoiClient(client, settings.amap_key),
            history=PostgresPoiHistory(settings.database_url, settings.database_user, settings.database_password),
            timeout=settings.analyze_timeout,
        )
