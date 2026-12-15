"""定义攻略分析用例需要的外部能力和 POI 调用结果。"""

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from .models import Candidate, GuideDecisions, ResultKind


# 同时携带供留存的 HTTP 响应和供分析使用的候选。
@dataclass
class PoiSearchResult:
    query_params: dict[str, str | int]
    body: str | None = None
    http_status: int | None = None
    kind: ResultKind = "error"
    error_code: str | None = None
    candidates: list[Candidate] = field(default_factory=list)


# 记录回调已绑定任务，调用时提供请求序号和结果。
type RecordPoiSearch = Callable[[int, PoiSearchResult], Awaitable[None]]

# Agent 通过绑定到当前任务的回调读取正文和发起搜索。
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
    # 记录回调的有效期与分析任务会话一致。
    def task_session(self, task_id: UUID) -> AbstractAsyncContextManager[RecordPoiSearch]: ...
