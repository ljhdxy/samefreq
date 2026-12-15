"""收藏存储：单个 JSON 文件，够个人项目用，不引数据库。

几个刻意的决定：
1. 存完整曲目快照而不是只存 id。Jamendo 曲库会下架曲目，只存 id 的话
   收藏列表迟早出现打不开的空条目，而"以后还能听"正是收藏的意义。
2. 写入走 临时文件 + 原子替换。直接覆盖原文件时，若中途进程被杀，
   文件会变成半截 JSON，收藏全丢。
3. 用asyncio.Lock 串行化读改写。单人使用本不需要，但 FastAPI 是并发的，
   连点两次收藏会触发两个协程同时读-改-写，后写的会吃掉先写的。
4. 文件损坏时记日志并当作空列表启动，绝不因一个坏文件让服务起不来。
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FILE = DATA_DIR / "favorites.json"

_lock = asyncio.Lock()

# 只保留契约里的字段，防止前端多传的临时字段污染存储
FIELDS = ("id", "name", "artist", "duration", "audio", "image", "shareurl", "tags", "vocal", "speed", "reason")


def _normalize(item: dict) -> dict | None:
    tid = str(item.get("id") or "").strip()
    name = str(item.get("name") or "").strip()
    if not tid or not name:
        return None
    record = {key: item.get(key) for key in FIELDS}
    record["id"] = tid
    record["name"] = name
    record["artist"] = str(record.get("artist") or "")
    record["duration"] = int(record.get("duration") or 0)
    record["audio"] = str(record.get("audio") or "")
    record["image"] = str(record.get("image") or "")
    record["shareurl"] = str(record.get("shareurl") or "")
    record["tags"] = [str(t) for t in (record.get("tags") or [])]
    record["vocal"] = str(record.get("vocal") or "")
    record["speed"] = str(record.get("speed") or "")
    record["reason"] = str(record.get("reason") or "")
    return record


def _read() -> list[dict]:
    if not FILE.exists():
        return []
    try:
        raw = json.loads(FILE.read_text("utf-8"))
    except Exception as exc:
        log.warning("收藏文件无法解析，按空列表处理：%s", exc)
        return []
    items = raw.get("favorites") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []
    return [r for r in (_normalize(i) for i in items if isinstance(i, dict)) if r]


def _write(items: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"favorites": items}, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(FILE)


async def list_all() -> list[dict]:
    async with _lock:
        return _read()


async def add(track: dict) -> list[dict]:
    """收藏一首，已存在则不重复添加。最近收藏排在最前。"""
    record = _normalize(track)
    if record is None:
        return await list_all()
    async with _lock:
        items = _read()
        if any(r["id"] == record["id"] for r in items):
            return items
        items.insert(0, record)
        _write(items)
        return items


async def remove(track_id: str) -> list[dict]:
    async with _lock:
        items = _read()
        kept = [r for r in items if r["id"] != str(track_id)]
        if len(kept) != len(items):
            _write(kept)
        return kept
