"""服务间契约和模型输出使用的结构分别在此定义。"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, model_validator
from pydantic.alias_generators import to_camel


PlaceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Evidence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
QueryKeyword = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
PoiRef = Annotated[str, StringConstraints(min_length=1, max_length=32)]
ResultKind = Literal["matches", "empty", "error"]
SearchStatus = Literal["found", "empty", "error", "not_searched", "budget_exhausted"]
MAX_GUIDE_TEXT = 20000
MAX_PLACES = 5
MAX_QUERIES_PER_PLACE = 2
MAX_PREVIEW_CANDIDATES = 5


def normalize_guide_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()[:MAX_GUIDE_TEXT]


# 接口字段序列化为 camelCase，Python 代码使用 snake_case。
class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class AnalyzeRequest(ApiModel):
    task_id: UUID
    guide_url: HttpUrl | None = None
    city_adcode: Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{3}00$")]
    poi_budget: int = Field(default=30, strict=True, ge=1, le=30)
    # 调用方可直接提供正文，供链接读取受限时分析。
    guide_text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_GUIDE_TEXT)
    ] | None = None

    @model_validator(mode="after")
    def require_source(self) -> "AnalyzeRequest":
        if self.guide_url is None and self.guide_text is None:
            raise ValueError("请提供攻略链接或正文")
        if self.guide_url is not None and (
            self.guide_url.scheme != "https" or self.guide_url.username is not None
            or self.guide_url.password is not None
        ):
            raise ValueError("请提供有效的 HTTPS 攻略链接")
        return self


# 模型只提交匹配判断和候选引用，预览候选由实际查询结果回填。
class PlaceDecision(BaseModel):
    name: PlaceName
    evidence: Evidence
    description: str | None = Field(default=None, max_length=400)
    status: Literal["matched", "needs_confirmation", "unresolved"]
    candidate_refs: list[PoiRef] = Field(default_factory=list, max_length=MAX_PREVIEW_CANDIDATES)
    recommended_ref: PoiRef | None = None
    reason: str = Field(min_length=1, max_length=400)

    @model_validator(mode="after")
    def check_selection(self) -> "PlaceDecision":
        if len(set(self.candidate_refs)) != len(self.candidate_refs):
            raise ValueError("候选引用必须唯一")
        if self.status == "matched":
            if self.recommended_ref not in self.candidate_refs:
                raise ValueError("匹配地点需要推荐列表中的候选")
        elif self.recommended_ref is not None:
            raise ValueError("待确认或未匹配地点不能推荐候选")
        if self.status == "needs_confirmation" and not self.candidate_refs:
            raise ValueError("待确认地点需要候选")
        if self.status == "unresolved" and self.candidate_refs:
            raise ValueError("未匹配地点应使用空候选列表")
        return self


class GuideDecisions(BaseModel):
    places: list[PlaceDecision] = Field(max_length=MAX_PLACES)


# 攻略导入对外返回统一的 WGS84 坐标。
class Coordinates(ApiModel):
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)


class Candidate(ApiModel):
    # ref 用于本次任务内引用，poi_id 用于识别高德的同一个地点。
    ref: str
    poi_id: str
    name: str
    address: str | None
    category: str | None
    district: str | None
    coordinates: Coordinates | None


# 每次外部查询尝试在预览中对应一条简要记录。
class SearchTrace(ApiModel):
    request_no: int
    place: str
    keywords: str
    status: ResultKind
    candidate_count: int
    error_code: str | None = None


class PlacePreview(ApiModel):
    name: str
    evidence: str
    description: str | None
    # 匹配状态来自模型判断，查询状态来自工具执行记录。
    status: Literal["matched", "needs_confirmation", "unresolved"]
    search_status: SearchStatus
    candidates: list[Candidate]
    recommended_ref: str | None
    reason: str


class AnalyzeResponse(ApiModel):
    task_id: UUID
    status: Literal["complete", "partial"]
    places: list[PlacePreview]
    poi_queries_used: int
    poi_budget_remaining: int
    queries: list[SearchTrace]
    warning: str | None = Field(default=None, max_length=200)


class AnalysisError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
