"""站点读取共用的 HTTPS、跳转和响应体边界。"""

import asyncio
import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import SplitResult, urljoin, urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver

from ..models import AnalysisError


REDIRECT_STATUSES = {301, 302, 303, 307, 308}
MAX_BODY = 3 * 1024 * 1024


class PublicResolver(AbstractResolver):
    """只返回已校验的连接地址，仍使用原主机名校验证书。"""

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


def check_https_url(url: str) -> SplitResult:
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme == "https" and parsed.hostname
            and parsed.username is None and parsed.password is None and parsed.port in (None, 443)
        ):
            return parsed
    except ValueError:
        pass
    raise AnalysisError("UNSUPPORTED_GUIDE_URL", "请提供有效的 HTTPS 攻略链接", 422)


async def fetch_public_html(url: str, validate_target: Callable[[str], object]) -> tuple[str, str]:
    connector = aiohttp.TCPConnector(resolver=PublicResolver(), use_dns_cache=False)
    try:
        async with aiohttp.ClientSession(
            connector=connector,
            timeout=aiohttp.ClientTimeout(total=8),
            headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html"},
        ) as client, asyncio.timeout(15):
            for _ in range(5):
                # 每一跳由站点读取器核对主机与路径，连接地址也必须通过公网校验。
                validate_target(url)
                async with client.get(url, allow_redirects=False) as response:
                    if response.status in REDIRECT_STATUSES and response.headers.get("Location"):
                        url = urljoin(url, response.headers["Location"])
                        continue
                    if response.status in (401, 403):
                        raise AnalysisError("GUIDE_ACCESS_DENIED", "攻略网站限制访问此页面")
                    if response.status != 200 or response.content_type != "text/html":
                        raise AnalysisError("GUIDE_TEXT_UNAVAILABLE", "攻略网站未返回可读取的正文页面")
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(32768):
                        body.extend(chunk)
                        if len(body) > MAX_BODY:
                            raise AnalysisError("GUIDE_TOO_LARGE", "攻略页面超出读取大小限制")
                    return url, body.decode("utf-8", errors="replace")
    except (TimeoutError, aiohttp.ClientError):
        raise AnalysisError("GUIDE_FETCH_FAILED", "读取攻略失败，请检查链接或提供正文") from None
    except ValueError:
        raise AnalysisError("UNSUPPORTED_GUIDE_URL", "攻略链接或跳转地址无效", 422) from None
    raise AnalysisError("GUIDE_REDIRECT_LIMIT", "攻略链接的跳转次数过多")
