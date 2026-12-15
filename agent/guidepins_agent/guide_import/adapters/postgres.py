"""在 PostgreSQL 中锁定分析任务并追加高德请求记录。"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from ..models import AnalysisError
from ..ports import PoiSearchResult, RecordPoiSearch


class PostgresPoiHistory:
    def __init__(self, dsn: str, user: str | None, password: str | None):
        self._dsn = dsn
        self._credentials = {
            name: value for name, value in (("user", user), ("password", password)) if value
        }

    @asynccontextmanager
    async def task_session(self, task_id: UUID) -> AsyncIterator[RecordPoiSearch]:
        try:
            connection = await psycopg.AsyncConnection.connect(
                self._dsn,
                **self._credentials,
                autocommit=True,
                connect_timeout=5,
                options="-c statement_timeout=5000",
            )
            async with connection:
                # 会话锁覆盖整个分析任务，连接关闭时自动释放。
                cursor = await connection.execute(
                    "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))",
                    (str(task_id),),
                )
                locked, = await cursor.fetchone()
                if not locked:
                    raise AnalysisError("TASK_IN_PROGRESS", "此分析任务正在运行", 409)
                # 已有请求记录的任务需要使用新 ID 重试，避免重复执行。
                cursor = await connection.execute(
                    """SELECT EXISTS (
                           SELECT 1 FROM public.amap_poi_response WHERE task_id = %s
                       )""",
                    (task_id,),
                )
                exists, = await cursor.fetchone()
                if exists:
                    raise AnalysisError("TASK_ALREADY_QUERIED", "此任务已有查询记录，请使用新的任务 ID", 409)

                async def record(request_no: int, result: PoiSearchResult) -> None:
                    try:
                        # 每次查询独立提交，后续分析失败时仍能查到此前的请求记录。
                        await connection.execute(
                            """
                            INSERT INTO public.amap_poi_response (
                                task_id, request_no, query_params, response_body,
                                http_status, result_kind, error_code, fetched_at
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                task_id, request_no, Jsonb(result.query_params), result.body,
                                result.http_status, result.kind, result.error_code, datetime.now(timezone.utc),
                            ),
                        )
                    except psycopg.Error:
                        raise AnalysisError(
                            "POI_HISTORY_UNAVAILABLE", "无法写入本次高德查询记录", 503,
                        ) from None

                yield record
        except psycopg.Error:
            raise AnalysisError("POI_HISTORY_UNAVAILABLE", "高德查询记录数据库不可用", 503) from None
