"""Jamendo v3.0 检索层。

改代码前先读这三条，全是踩过的坑：

1. 多值参数用 "+" 连接，不是逗号。例如 include=musicinfo+licenses、fuzzytags=jazz+chill。
   用逗号时 Jamendo 会把整串当成一个标签值，参数被静默忽略，返回结果和默认查询一模一样。
   而且 httpx 的 params= 会把 "+" 编码成 %2B，所以这里手写 query 串（见 _url）。

2. fuzzytags 是 OR 逻辑，tags 是 AND 逻辑。氛围推荐一律用 fuzzytags；
   用 tags 找 "jazz+chill" 几乎必然返回空列表。

3. audio 字段本身就是可直接播放的流地址，不做二次转码、不落盘缓存
   （Jamendo 条款明确禁止缓存音频文件，前端也只能把 URL 直接赋给 audio.src）。
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import httpx

from .config import settings

log = logging.getLogger(__name__)

API = "https://api.jamendo.com/v3.0/tracks/"
TIMEOUT = httpx.Timeout(12.0, connect=6.0)
# 候选池上限 45：够大模型挑，又不至于把 prompt 撑爆
POOL_TARGET = 45


def _url(params: dict[str, Any]) -> str:
    """手写 query 串，保住 "+" 作为多值分隔符不被编码成 %2B。"""
    parts = []
    for key, value in params.items():
        if value is None or value == "":
            continue
        parts.append(f"{key}={quote(str(value), safe='+,')}")
    return API + "?" + "&".join(parts)


def _norm(raw: dict) -> dict | None:
    """把 Jamendo 原始结构压成接口契约里的扁平结构；缺关键字段的直接丢弃。"""
    tid = str(raw.get("id") or "").strip()
    name = str(raw.get("name") or "").strip()
    audio = str(raw.get("audio") or "").strip()
    if not (tid and name and audio):
        return None

    musicinfo = raw.get("musicinfo") or {}
    tags_obj = musicinfo.get("tags") or {}
    merged = list(tags_obj.get("genres") or []) + list(tags_obj.get("vartags") or [])
    seen: set[str] = set()
    tags: list[str] = []
    for tag in merged:
        tag = str(tag).strip().lower()
        if tag and tag not in seen:
            seen.add(tag)
            tags.append(tag)

    return {
        "id": tid,
        "name": name,
        "artist": str(raw.get("artist_name") or "").strip(),
        "duration": int(raw.get("duration") or 0),
        "audio": audio,
        "image": str(raw.get("image") or "").strip(),
        "shareurl": str(raw.get("shareurl") or f"https://www.jamendo.com/track/{tid}").strip(),
        "tags": tags[:6],
        "vocal": str(musicinfo.get("vocalinstrumental") or "").strip(),
        "speed": str(musicinfo.get("speed") or "").strip(),
    }


async def _get(client: httpx.AsyncClient, **params: Any) -> list[dict]:
    if not settings.jamendo_ready:
        return []

    query: dict[str, Any] = {
        "client_id": settings.jamendo_client_id,
        "format": "json",
        "audioformat": "mp32",
        "imagesize": "300",
        "include": "musicinfo+licenses",
        **params,
    }
    url = _url(query)
    try:
        resp = await client.get(url)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # 网络抖动、额度用尽、client_id 非法，都不能让接口 500
        log.warning("jamendo 请求失败：%s", exc)
        return []

    if isinstance(payload.get("headers"), dict):
        # 注意：headers.status 是字符串 "success"/"failed"，不是 0/1。
        # 早先按数字判断导致成功也刷 WARNING，日志里全是假警报。
        head = payload["headers"]
        if str(head.get("status", "")).lower() != "success":
            log.warning("jamendo 调用失败 code=%s：%s", head.get("code"), head.get("error_message"))

    tracks = [t for t in (_norm(r) for r in (payload.get("results") or [])) if t]
    label = params.get("fuzzytags") or params.get("namesearch") or params.get("order")
    log.info("jamendo query=%s -> %d 条", label, len(tracks))
    return tracks


async def search(
    fuzzytags: list[str] | None = None,
    vocalinstrumental: str = "",
    speed: str = "",
    durationbetween: str = "",
    limit: int = 20,
    exclude_id: str = "",
) -> list[dict]:
    """五层放宽检索，按顺序执行、累积去重，达到 45 条即停止。

    放宽的动因：氛围类标签在免费曲库里覆盖很稀疏，一次 AND 式收紧必然空列表。
    宁可给出一堆"没那么准但能听"的候选，也不要让用户看到空页面。
    """
    tags = [t.strip().lower() for t in (fuzzytags or []) if t and t.strip()]

    layers: list[dict[str, Any]] = []
    if tags:
        layers.append({
            "fuzzytags": "+".join(tags),
            "vocalinstrumental": vocalinstrumental,
            "speed": speed,
            "durationbetween": durationbetween,
        })
        layers.append({
            "fuzzytags": "+".join(tags),
            "vocalinstrumental": vocalinstrumental,
            "speed": speed,
        })
        layers.append({"fuzzytags": "+".join(tags)})
        layers.append({"fuzzytags": tags[0]})
    # 第 5 层：不带任何风格维度，按热度取，保证不返回空列表
    layers.append({"order": "popularity_total"})

    # 去掉参数完全相同的层：durationbetween / speed / 人声任一为空时，
    # 前后两层的 query 会一模一样，白等一次往返（约 1 秒）也白烧一次额度
    unique_layers: list[dict[str, Any]] = []
    seen_keys: set[tuple] = set()
    for layer in layers:
        key = tuple(sorted((k, v) for k, v in layer.items() if v))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique_layers.append(layer)

    collected: dict[str, dict] = {}
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        for layer in unique_layers:
            if len(collected) >= POOL_TARGET:
                break
            rows = await _get(client, limit=limit, **layer)
            fresh = 0
            for row in rows:
                if row["id"] == exclude_id or row["id"] in collected:
                    continue
                collected[row["id"]] = row
                fresh += 1
            log.info(
                "放宽层 [%s] 拉回 %d 条，新增 %d，累计 %d",
                layer.get("fuzzytags") or f"order={layer.get('order')}",
                len(rows), fresh, len(collected),
            )

    return list(collected.values())


async def find_seed(name: str) -> dict | None:
    """歌名模式：先用 namesearch 找到种子曲目，再拿它的标签找相似。"""
    name = (name or "").strip()
    if not name:
        return None
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        rows = await _get(client, namesearch=name, limit=3, order="popularity_total")
    if not rows:
        log.info("namesearch 未命中：%s", name)
        return None
    return rows[0]
