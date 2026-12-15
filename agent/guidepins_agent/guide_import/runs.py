"""按任务 ID 管理分析协程及提前到达的停止请求。"""

import asyncio
from time import monotonic
from uuid import UUID

from .analysis import GuideImportService
from .models import AnalysisError, AnalyzeRequest, AnalyzeResponse


class GuideImportRuns:
    def __init__(self, service: GuideImportService):
        self._service = service
        self._running: dict[UUID, asyncio.Task[AnalyzeResponse]] = {}
        self._stopped: dict[UUID, float] = {}

    async def analyze(self, request: AnalyzeRequest) -> AnalyzeResponse:
        task_id = request.task_id
        self._expire_stop_requests()
        if task_id in self._stopped:
            raise self._cancelled()
        if task_id in self._running:
            raise AnalysisError("TASK_IN_PROGRESS", "攻略任务正在分析", 409)

        task = asyncio.create_task(self._service.analyze(request))
        self._running[task_id] = task
        try:
            result = await task
            if task_id in self._stopped:
                raise self._cancelled()
            return result
        except asyncio.CancelledError:
            if task_id in self._stopped:
                raise self._cancelled() from None
            raise
        finally:
            del self._running[task_id]

    def stop(self, task_id: UUID) -> None:
        self._expire_stop_requests()
        task = self._running.get(task_id)
        if task_id in self._stopped or (task is not None and task.done()):
            return

        # 停止请求可能先于分析请求到达。短期保留停止标记，让迟到的分析直接结束。
        self._stopped[task_id] = monotonic() + 300
        if len(self._stopped) > 1024:
            del self._stopped[next(iter(self._stopped))]
        if task is not None:
            task.cancel()

    def _expire_stop_requests(self) -> None:
        now = monotonic()
        while self._stopped:
            task_id = next(iter(self._stopped))
            if self._stopped[task_id] > now:
                break
            del self._stopped[task_id]

    @staticmethod
    def _cancelled() -> AnalysisError:
        return AnalysisError("ANALYSIS_CANCELLED", "攻略分析已停止", 409)
