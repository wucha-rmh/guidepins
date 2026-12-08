"""定义攻略分析用例需要的外部能力和 POI 调用结果。"""

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from .models import Candidate, GuideDecisions, ResultKind


@dataclass
class PoiSearchResult:
    query_params: dict[str, str | int]
    body: str | None = None
    http_status: int | None = None
    kind: ResultKind = "error"
    error_code: str | None = None
    candidates: list[Candidate] = field(default_factory=list)


type RecordPoiSearch = Callable[[int, PoiSearchResult], Awaitable[None]]
type ReadGuideTool = Callable[[], Awaitable[str]]
type SearchPoiTool = Callable[[str, str, str], Awaitable[dict[str, object]]]


class ArticleReader(Protocol):
    def validate_url(self, url: str) -> None: ...

    async def read(self, url: str) -> str: ...


class AgentRunner(Protocol):
    async def run(
        self, *, city: str, budget: int, read_guide: ReadGuideTool, search_poi: SearchPoiTool,
    ) -> GuideDecisions: ...


class PoiProvider(Protocol):
    async def search(
        self, *, city: str, keywords: str, request_no: int, record: RecordPoiSearch,
    ) -> PoiSearchResult:
        """执行一次外部 POI 查询，并在返回或取消前提交已发出查询的记录。"""
        ...


class PoiHistory(Protocol):
    def task_session(self, task_id: UUID) -> AbstractAsyncContextManager[RecordPoiSearch]: ...
