"""请求高德地点搜索，解析候选并转换为 WGS84 坐标。"""

import asyncio
import json
import math
import httpx

from ..models import Candidate, Coordinates
from ..ports import PoiSearchResult, RecordPoiSearch


AMAP_ENDPOINT = "https://restapi.amap.com/v5/place/text"
PAGE_SIZE = 25


class AmapPoiClient:
    def __init__(self, client: httpx.AsyncClient, key: str):
        self.client = client
        self.key = key
        self.slots = asyncio.Semaphore(5)

    async def search(
        self, *, city: str, keywords: str, request_no: int, record: RecordPoiSearch,
    ) -> PoiSearchResult:
        # 这份参数可直接入库，密钥只在发送 HTTP 请求时附加。
        params = {
            "keywords": keywords,
            "region": city,
            "city_limit": "true",
            "page_num": 1,
            "page_size": PAGE_SIZE,
            "output": "json",
        }
        result = PoiSearchResult(query_params=params, error_code="AMAP_REQUEST_FAILED")
        cancelled = False
        async with self.slots:
            try:
                async with asyncio.timeout(10):
                    async with self.client.stream(
                        "GET", AMAP_ENDPOINT, params={**params, "key": self.key}
                    ) as response:
                        result.http_status = response.status_code
                        await response.aread()
                        # 上游响应若回显密钥，解析与留存前统一脱敏。
                        result.body = response.text.replace(self.key, "[REDACTED]")
                parse_response(result, request_no)
            except (TimeoutError, httpx.TimeoutException):
                result.error_code = "AMAP_TIMEOUT"
            except httpx.HTTPError:
                result.error_code = "AMAP_NETWORK_ERROR"
            except asyncio.CancelledError:
                # 整体超时或取消时也要先记录已经发出的调用。
                result.error_code = "AMAP_CANCELLED"
                cancelled = True
            log_write = asyncio.ensure_future(record(request_no, result))
            try:
                await asyncio.shield(log_write)
            except asyncio.CancelledError:
                await log_write
                raise
        if cancelled:
            raise asyncio.CancelledError
        return result


def parse_response(result: PoiSearchResult, request_no: int) -> None:
    if result.http_status is None or not 200 <= result.http_status < 300:
        result.error_code = "AMAP_HTTP_ERROR"
        return
    try:
        data = json.loads(result.body or "")
    except (ValueError, RecursionError):
        result.error_code = "AMAP_INVALID_RESPONSE"
        return
    if not isinstance(data, dict):
        result.error_code = "AMAP_INVALID_RESPONSE"
        return
    if str(data.get("status")) != "1":
        code = str(data.get("infocode", ""))
        result.error_code = code if code.isascii() and code.isdigit() else "AMAP_BUSINESS_ERROR"
        return
    places = data.get("pois")
    if not isinstance(places, list):
        result.error_code = "AMAP_INVALID_RESPONSE"
        return

    seen = set()
    for index, place in enumerate(places[:PAGE_SIZE], 1):
        if not isinstance(place, dict):
            continue
        poi_id, name = text_field(place, "id"), text_field(place, "name")
        if not poi_id or not name or poi_id in seen:
            continue
        seen.add(poi_id)
        result.candidates.append(Candidate(
            ref=f"p{request_no}-{index}",
            poi_id=poi_id,
            name=name,
            address=text_field(place, "address"),
            category=text_field(place, "type"),
            district=text_field(place, "adname"),
            coordinates=convert_coordinates(place.get("location")),
        ))
    if places and not result.candidates:
        result.error_code = "AMAP_INVALID_RESPONSE"
        return
    result.kind = "matches" if result.candidates else "empty"
    result.error_code = None


def text_field(item: dict, key: str) -> str | None:
    value = item.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else None


def convert_coordinates(value) -> Coordinates | None:
    if not isinstance(value, str):
        return None
    try:
        longitude, latitude = map(float, value.split(","))
    except ValueError:
        return None
    if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
        return None
    if not (72.004 <= longitude <= 137.8347 and 0.8293 <= latitude <= 55.8271):
        return Coordinates(longitude=longitude, latitude=latitude)

    # 以 WGS84 到 GCJ-02 的正向偏移反推，迭代压低逆转换误差。
    wgs_lon, wgs_lat = longitude, latitude
    for _ in range(3):
        delta_lon, delta_lat = gcj_offset(wgs_lon, wgs_lat)
        wgs_lon -= wgs_lon + delta_lon - longitude
        wgs_lat -= wgs_lat + delta_lat - latitude
    return Coordinates(longitude=wgs_lon, latitude=wgs_lat)


def gcj_offset(longitude, latitude):
    x, y = longitude - 105, latitude - 35
    common = (20 * math.sin(6 * x * math.pi) + 20 * math.sin(2 * x * math.pi)) * 2 / 3
    lon_shift = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    lon_shift += common + (
        20 * math.sin(x * math.pi) + 40 * math.sin(x / 3 * math.pi)
        + 150 * math.sin(x / 12 * math.pi) + 300 * math.sin(x / 30 * math.pi)
    ) * 2 / 3
    lat_shift = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    lat_shift += common + (
        20 * math.sin(y * math.pi) + 40 * math.sin(y / 3 * math.pi)
        + 160 * math.sin(y / 12 * math.pi) + 320 * math.sin(y * math.pi / 30)
    ) * 2 / 3

    radians = math.radians(latitude)
    eccentricity = 0.006693421622965943
    axis = 6378245
    scale = 1 - eccentricity * math.sin(radians) ** 2
    lon_delta = math.degrees(lon_shift * math.sqrt(scale) / (axis * math.cos(radians)))
    lat_delta = math.degrees(lat_shift * scale ** 1.5 / (axis * (1 - eccentricity)))
    return lon_delta, lat_delta
