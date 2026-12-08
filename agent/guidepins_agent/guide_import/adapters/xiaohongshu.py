"""只读取任务绑定的小红书链接及其公开笔记正文。"""

import asyncio
import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver

from ..models import AnalysisError, normalize_guide_text


SHORT_HOSTS = {"xhslink.cn", "www.xhslink.cn", "xhslink.com", "www.xhslink.com"}
NOTE_HOSTS = {"xiaohongshu.com", "www.xiaohongshu.com"}
NOTE_PATH = re.compile(r"/(?:explore|discovery/item)/([0-9a-f]{24})/?")
SHORT_PATH = re.compile(r"/(?:[om]/)?[a-zA-Z0-9]+/?")
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
MAX_BODY = 3 * 1024 * 1024
STATE_START = re.compile(r"window\.__INITIAL_STATE__\s*=\s*(?=\{)")
JS_UNDEFINED = re.compile(r'"(?:\\.|[^"\\])*"|\bundefined\b', re.DOTALL)


class PublicResolver(AbstractResolver):
    """返回已校验的真实连接地址，连接时沿用原主机名校验证书。"""

    async def resolve(self, host, port=0, family=socket.AF_UNSPEC):
        answers = await asyncio.get_running_loop().getaddrinfo(
            host, port, family=family, type=socket.SOCK_STREAM
        )
        records = []
        for address_family, _, proto, _, endpoint in answers:
            address = ipaddress.ip_address(endpoint[0])
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            if not address.is_global or address.is_multicast:
                raise OSError("攻略主机解析到了非公网地址")
            records.append({
                "hostname": host,
                "host": endpoint[0],
                "port": port,
                "family": address_family,
                "proto": proto,
                "flags": socket.AI_NUMERICHOST,
            })
        return records

    async def close(self):
        pass


def check_url(url: str) -> str | None:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
    ):
        raise AnalysisError("UNSUPPORTED_GUIDE_URL", "请提供小红书 HTTPS 笔记链接", 422)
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
    def validate_url(self, url: str) -> None:
        check_url(url)

    async def read(self, url: str) -> str:
        return await read_article(url)

async def read_article(url: str) -> str:
    connector = aiohttp.TCPConnector(resolver=PublicResolver(), use_dns_cache=False)
    try:
        async with aiohttp.ClientSession(
            connector=connector,
            timeout=aiohttp.ClientTimeout(total=8),
            headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html"},
        ) as client, asyncio.timeout(15):
            for _ in range(5):
                note_id = check_url(url)
                async with client.get(url, allow_redirects=False) as response:
                    if response.status in REDIRECT_STATUSES and response.headers.get("Location"):
                        url = urljoin(url, response.headers["Location"])
                        continue
                    if response.status in (401, 403):
                        raise AnalysisError("GUIDE_ACCESS_DENIED", "小红书限制访问此笔记")
                    if response.status != 200 or note_id is None or response.content_type != "text/html":
                        raise AnalysisError("GUIDE_TEXT_UNAVAILABLE", "小红书未返回笔记正文页面")

                    body = bytearray()
                    async for chunk in response.content.iter_chunked(32768):
                        body.extend(chunk)
                        if len(body) > MAX_BODY:
                            raise AnalysisError("GUIDE_TOO_LARGE", "攻略页面超出读取大小限制")
                    return extract_note(body.decode("utf-8", errors="replace"), note_id)
    except (TimeoutError, aiohttp.ClientError):
        raise AnalysisError("GUIDE_FETCH_FAILED", "读取小红书攻略失败，请检查链接后重试") from None
    except ValueError:
        raise AnalysisError("UNSUPPORTED_GUIDE_URL", "小红书链接或跳转地址无效", 422) from None
    raise AnalysisError("GUIDE_REDIRECT_LIMIT", "小红书攻略链接的跳转次数过多")
