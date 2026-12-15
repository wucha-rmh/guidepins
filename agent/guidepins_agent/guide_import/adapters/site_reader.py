"""按已接入的域名选择攻略正文读取器。"""

from ..models import AnalysisError
from ..ports import ArticleReader
from .public_html import check_https_url
from .qunar import QunarReader
from .xiaohongshu import XiaohongshuReader


class SiteArticleReader:
    def __init__(self):
        self._readers: dict[str, ArticleReader] = {
            host: reader for reader in (XiaohongshuReader(), QunarReader()) for host in reader.hosts
        }

    def _reader_for(self, url: str) -> ArticleReader:
        parsed = check_https_url(url)
        reader = self._readers.get(parsed.hostname or "")
        if reader is None:
            raise AnalysisError("GUIDE_SOURCE_UNSUPPORTED", "暂未接入该站点，请粘贴攻略正文", 422)
        return reader

    def validate_url(self, url: str) -> None:
        self._reader_for(url).validate_url(url)

    async def read(self, url: str) -> str:
        return await self._reader_for(url).read(url)
