"""只读取任务绑定的小红书链接及其公开笔记正文。"""

import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

from ..models import AnalysisError, normalize_guide_text
from .public_html import check_https_url, fetch_public_html


SHORT_HOSTS = {"xhslink.cn", "www.xhslink.cn", "xhslink.com", "www.xhslink.com"}
NOTE_HOSTS = {"xiaohongshu.com", "www.xiaohongshu.com"}
NOTE_PATH = re.compile(r"/(?:explore|discovery/item)/([0-9a-f]{24})/?")
SHORT_PATH = re.compile(r"/(?:[om]/)?[a-zA-Z0-9]+/?")
STATE_START = re.compile(r"window\.__INITIAL_STATE__\s*=\s*(?=\{)")
JS_UNDEFINED = re.compile(r'"(?:\\.|[^"\\])*"|\bundefined\b', re.DOTALL)


def check_url(url: str) -> str | None:
    parsed = check_https_url(url)
    if parsed.hostname in NOTE_HOSTS:
        if parsed.path == "/login" or parsed.path.startswith("/login/"):
            raise AnalysisError("GUIDE_LOGIN_REQUIRED", "小红书要求登录后才能读取此笔记")
        match = NOTE_PATH.fullmatch(parsed.path)
        if match:
            return match[1]
    if parsed.hostname in SHORT_HOSTS and SHORT_PATH.fullmatch(parsed.path):
        return None
    raise AnalysisError("UNSUPPORTED_GUIDE_URL", "请提供受支持的小红书笔记链接", 422)


class NoteMeta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            attrs = dict(attrs)
            key = attrs.get("property") or attrs.get("name")
            if key and attrs.get("content"):
                self.values.setdefault(key, attrs["content"])


def extract_note(html: str, note_id: str) -> str:
    # 小红书在初始状态中提供按笔记 ID 组织的数据，优先使用完整正文。
    state_start = STATE_START.search(html)
    if state_start:
        script = html[state_start.end():].split("</script>", 1)[0]
        normalized = JS_UNDEFINED.sub(
            lambda match: "null" if match[0] == "undefined" else match[0], script
        )
        try:
            state, _ = json.JSONDecoder().raw_decode(normalized)
            note = state["note"]["noteDetailMap"][note_id]["note"]
            if isinstance(note.get("desc"), str):
                title = note.get("title")
                text = "\n".join(
                    part.strip() for part in (title, note["desc"])
                    if isinstance(part, str) and part.strip()
                )
                if note["desc"].strip():
                    return normalize_guide_text(text)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            pass

    meta = NoteMeta()
    meta.feed(html)
    title = meta.values.get("og:title", "").strip()
    description = meta.values.get("og:description", "").strip()
    page_url = meta.values.get("og:url", "")
    if title and description and note_id in urlsplit(page_url).path:
        return normalize_guide_text(f"{title}\n{description}")
    raise AnalysisError("GUIDE_TEXT_UNAVAILABLE", "页面没有可读取的笔记正文")


class XiaohongshuReader:
    hosts = SHORT_HOSTS | NOTE_HOSTS

    def validate_url(self, url: str) -> None:
        check_url(url)

    async def read(self, url: str) -> str:
        final_url, html = await fetch_public_html(url, check_url)
        note_id = check_url(final_url)
        if note_id is None:
            raise AnalysisError("GUIDE_TEXT_UNAVAILABLE", "小红书短链未跳转至笔记正文")
        return extract_note(html, note_id)
