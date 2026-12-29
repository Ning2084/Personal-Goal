"""把经纬度反查成可读地址。优先高德 Web 服务，没有 Key 时用公开逆地理。"""

from __future__ import annotations

import logging

import httpx

from goalos.config import settings

log = logging.getLogger("goalos.geo")


class GeoError(ValueError):
    pass


def _check_coord(lat: float, lng: float) -> None:
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise GeoError("坐标超出范围")


async def reverse_geocode(lat: float, lng: float) -> dict[str, str | float]:
    _check_coord(lat, lng)
    address = await _amap(lat, lng)
    provider = "amap"
    if not address:
        address = await _bigdata(lat, lng)
        provider = "bigdatacloud"
    if not address:
        address = f"已定位（{lat:.5f}, {lng:.5f}）"
        provider = "coords"
    return {"address": address, "lat": lat, "lng": lng, "provider": provider}


async def _amap(lat: float, lng: float) -> str | None:
    key = (settings.amap_web_key or "").strip()
    if not key:
        return None
    url = "https://restapi.amap.com/v3/geocode/regeo"
    params = {"key": key, "location": f"{lng},{lat}", "extensions": "base", "output": "json"}
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        log.warning("amap reverse failed: %s", exc)
        return None
    if str(data.get("status")) != "1":
        log.warning("amap reverse status=%s info=%s", data.get("status"), data.get("info"))
        return None
    regeo = data.get("regeocode") or {}
    formatted = regeo.get("formatted_address")
    if isinstance(formatted, str) and formatted.strip():
        return formatted.strip()
    return None


async def _bigdata(lat: float, lng: float) -> str | None:
    url = "https://api.bigdatacloud.net/data/reverse-geocode-client"
    params = {"latitude": lat, "longitude": lng, "localityLanguage": "zh"}
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        log.warning("fallback reverse failed: %s", exc)
        return None
    parts: list[str] = []
    for key in ("principalSubdivision", "city", "locality", "localityInfo"):
        if key == "localityInfo":
            continue
        raw = data.get(key)
        if isinstance(raw, str) and raw.strip() and raw.strip() not in parts:
            parts.append(raw.strip())
    return "".join(parts) or None
