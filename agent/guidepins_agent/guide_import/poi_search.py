"""管理单个攻略任务的查询额度、调用记录和候选引用。"""

import asyncio

from .models import AnalysisError, Candidate, MAX_PLACES, MAX_QUERIES_PER_PLACE, SearchStatus, SearchTrace
from .ports import PoiProvider, RecordPoiSearch


class PoiSearch:
    def __init__(self, provider: PoiProvider, record: RecordPoiSearch, city: str, budget: int):
        self._provider = provider
        self._record = record
        self._city = city
        self._budget = budget
        self._lock = asyncio.Lock()
        self.queries: list[SearchTrace] = []
        self._last_query: dict[str, SearchTrace] = {}
        self._candidates: dict[str, dict[str, Candidate]] = {}
        self._exhausted_places: set[str] = set()
        self._audit_error: AnalysisError | None = None

    @property
    def remaining(self) -> int:
        # 已记录的请求尝试均计入额度，包含失败请求。
        return self._budget - len(self.queries)

    async def search(self, place: str, keywords: str) -> dict[str, object]:
        key = place.casefold()
        # 同一任务中即使工具被并行调用，也按请求顺序扣额度和登记候选。
        async with self._lock:
            if self._audit_error is not None:
                raise self._audit_error
            if self.remaining == 0:
                self._exhausted_places.add(key)
                return {"status": "budget_exhausted", "remaining": 0}
            if key not in self._last_query and len(self._last_query) >= MAX_PLACES:
                return {"status": "place_limit", "remaining": self.remaining}
            if sum(query.place.casefold() == key for query in self.queries) >= MAX_QUERIES_PER_PLACE:
                return {"status": "place_query_limit", "remaining": self.remaining}

            request_no = len(self.queries) + 1
            try:
                result = await self._provider.search(
                    city=self._city, keywords=keywords, request_no=request_no, record=self._record,
                )
            except AnalysisError as error:
                # 留存失败后阻止本任务继续发出无法记录的请求。
                self._audit_error = error
                raise

            trace = SearchTrace(
                request_no=request_no,
                place=place,
                keywords=keywords,
                status=result.kind,
                candidate_count=len(result.candidates),
                error_code=result.error_code,
            )
            self.queries.append(trace)
            self._last_query[key] = trace
            self._candidates.setdefault(key, {}).update(
                (candidate.ref, candidate) for candidate in result.candidates
            )
            return {
                "status": trace.status,
                "request_no": trace.request_no,
                "remaining": self.remaining,
                "error_code": trace.error_code,
                "candidates": [candidate.model_dump() for candidate in result.candidates],
            }

    def candidates_for(self, place: str) -> dict[str, Candidate]:
        return self._candidates.get(place.casefold(), {})

    def status_for(self, place: str, *, has_candidates: bool) -> SearchStatus:
        if has_candidates:
            return "found"
        key = place.casefold()
        latest = self._last_query.get(key)
        if key in self._exhausted_places or (latest is None and not self.remaining):
            return "budget_exhausted"
        if latest is None:
            return "not_searched"
        if latest.status == "error":
            return "error"
        return "found" if self.candidates_for(place) else "empty"
