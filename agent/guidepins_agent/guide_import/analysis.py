"""攻略分析用例及每次分析独有的正文和预览状态。"""

import asyncio

from .models import (
    AnalysisError, AnalyzeRequest, AnalyzeResponse, GuideDecisions, PlacePreview, normalize_guide_text,
)
from .poi_search import PoiSearch
from .ports import AgentRunner, ArticleReader, PoiHistory, PoiProvider


class GuideImportService:
    def __init__(
        self, *, reader: ArticleReader, agent: AgentRunner,
        poi: PoiProvider, history: PoiHistory, timeout: int,
    ):
        self._reader = reader
        self._agent = agent
        self._poi = poi
        self._history = history
        self._timeout = timeout

    async def analyze(self, request: AnalyzeRequest) -> AnalyzeResponse:
        self._reader.validate_url(str(request.guide_url))
        try:
            async with asyncio.timeout(self._timeout):
                async with self._history.task_session(request.task_id) as record:
                    searches = PoiSearch(self._poi, record, request.city_adcode, request.poi_budget)
                    task = _AnalysisTask(request, self._reader, searches)
                    decision = await self._agent.run(
                        city=request.city_adcode,
                        budget=request.poi_budget,
                        read_guide=task.read_guide,
                        search_poi=task.search_poi,
                    )
                    return task.build_preview(decision)
        except TimeoutError:
            raise AnalysisError("ANALYSIS_TIMEOUT", "攻略分析超时，请缩短搜索范围后重试", 504) from None


class _AnalysisTask:
    def __init__(self, request: AnalyzeRequest, reader: ArticleReader, searches: PoiSearch):
        self._request = request
        self._reader = reader
        self._searches = searches
        self._article: str | None = None
        self._article_lock = asyncio.Lock()

    async def read_guide(self) -> str:
        async with self._article_lock:
            if self._article is None:
                if self._request.guide_text is not None:
                    self._article = normalize_guide_text(self._request.guide_text)
                else:
                    self._article = await self._reader.read(str(self._request.guide_url))
            return self._article

    async def search_poi(self, place: str, evidence: str, keywords: str) -> dict[str, object]:
        if self._article is None:
            return {"status": "read_guide_first", "remaining": self._searches.remaining}
        if not self._valid_evidence(place, evidence):
            return {"status": "invalid_evidence", "remaining": self._searches.remaining}
        return await self._searches.search(place, keywords)

    def _valid_evidence(self, name: str, evidence: str) -> bool:
        return (
            self._article is not None and evidence in self._article
            and name.casefold() in evidence.casefold()
        )

    def build_preview(self, decision: GuideDecisions) -> AnalyzeResponse:
        if self._article is None:
            raise AnalysisError("INVALID_AGENT_OUTPUT", "模型未返回有效的攻略分析结果")
        previews = []
        processed = set()
        for place in decision.places:
            key = place.name.casefold()
            if key in processed or not self._valid_evidence(place.name, place.evidence):
                raise AnalysisError("INVALID_AGENT_EVIDENCE", "模型返回了重复地点或无法核对的原文证据")
            processed.add(key)

            by_ref = self._searches.candidates_for(place.name)
            if any(ref not in by_ref for ref in place.candidate_refs):
                raise AnalysisError("INVALID_AGENT_CANDIDATE", "模型引用了其他地点或本任务未查询到的候选")
            if place.recommended_ref is not None and by_ref[place.recommended_ref].coordinates is None:
                raise AnalysisError("INVALID_AGENT_CANDIDATE", "模型推荐了没有有效坐标的候选")
            candidates = [by_ref[ref] for ref in place.candidate_refs]
            if len({candidate.poi_id for candidate in candidates}) != len(candidates):
                raise AnalysisError("INVALID_AGENT_CANDIDATE", "模型重复引用了同一个 POI")

            previews.append(PlacePreview(
                name=place.name,
                evidence=place.evidence,
                description=place.description,
                status=place.status,
                search_status=self._searches.status_for(place.name, has_candidates=bool(candidates)),
                candidates=candidates,
                recommended_ref=place.recommended_ref,
                reason=place.reason,
            ))

        incomplete = {"budget_exhausted", "not_searched", "error"}
        partial = any(place.search_status in incomplete for place in previews)
        return AnalyzeResponse(
            task_id=self._request.task_id,
            status="partial" if partial else "complete",
            places=previews,
            poi_queries_used=len(self._searches.queries),
            poi_budget_remaining=self._searches.remaining,
            queries=self._searches.queries,
        )
