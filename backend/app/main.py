"""HTTP 层：健康检查 + 一句话搜索。

降级链（任何一环断掉都不许 500）：
  未配 client_id      → mode=unconfigured，前端显示配置引导
  LLM 解析失败        → rules.rule_parse
  LLM 重排失败/超时   → 按 Jamendo 返回顺序取前 want 条，理由由规则拼
  检索仍为空          → mode=empty，前端提示换个说法
"""

from __future__ import annotations

import logging
from difflib import SequenceMatcher

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import favorites, jamendo, llm, rules
from .config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("tingshenme")

app = FastAPI(title="听什么 API", version="0.1.0")

# 只放行本机 dev server，不用 "*"：client_id 不能透到前端，所有请求都必须走后端
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # 堆栈只进日志，客户端拿中文提示，避免把内部结构暴露出去
    log.exception("未捕获异常 %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"ok": False, "mode": "empty", "message": "服务内部出错了，请查看后端日志", "tracks": []},
    )


class SearchIn(BaseModel):
    query: str = Field(default="", max_length=200)
    want: int = Field(default=15, ge=1, le=20)


class FavoriteIn(BaseModel):
    """收藏入参就是一条曲目快照，字段与前端 Track 对齐。"""

    id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=300)
    artist: str = ""
    duration: int = 0
    audio: str = ""
    image: str = ""
    shareurl: str = ""
    tags: list[str] = []
    vocal: str = ""
    speed: str = ""
    reason: str = ""
    monologue: str = ""


class MonologueIn(BaseModel):
    """独白入参：听众原话 + 这一首的元数据。"""

    query: str = Field(default="", max_length=200)
    id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=300)
    artist: str = ""
    tags: list[str] = []
    vocal: str = ""
    speed: str = ""
    reason: str = ""


def _response(**overrides) -> dict:
    base = {
        "ok": True,
        "mode": "empty",
        "vibe": "",
        "seed": "",
        "explain": "",
        "tags": [],
        "tracks": [],
    }
    base.update(overrides)
    return base


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "jamendo": settings.jamendo_ready, "llm": settings.llm_ready}


@app.post("/api/search")
async def search(body: SearchIn) -> dict:
    query = (body.query or "").strip()
    want = body.want

    if not settings.jamendo_ready:
        return _response(
            mode="unconfigured",
            explain="尚未配置 JAMENDO_CLIENT_ID：去 devportal.jamendo.com 申请后填入 backend/.env",
        )

    if not query:
        return _response(mode="empty", ok=False, message="先输入一句话，比如「下雨天的深夜」")

    # 1. 解析：优先大模型，失败立刻退到关键词规则
    plan = await llm.parse_query(query) if llm.enabled() else None
    parsed_by_llm = plan is not None
    if plan is None:
        plan = rules.rule_parse(query)
        log.info("解析降级为规则：query=%s tags=%s", query, plan["fuzzytags"])
    else:
        log.info("解析由大模型完成：query=%s plan=%s", query, plan)

    # 2. 歌名模式：先找种子曲目，用它的标签找相似，并排除种子自身
    seed_name = ""
    exclude_id = ""
    if plan["is_song_title"] and plan["song_title"]:
        seed = await jamendo.find_seed(plan["song_title"])
        if seed:
            seed_name = seed["name"]
            exclude_id = seed["id"]
            similar = [t for t in seed["tags"] if t][:4]
            if similar:
                plan["fuzzytags"] = similar
            log.info("歌名模式命中种子：%s (id=%s) 相似标签=%s", seed_name, exclude_id, similar)
        else:
            log.info("歌名模式未命中种子，退回情绪检索：%s", plan["song_title"])

    # 3. 检索：五层放宽，累积到 45 条候选
    # limit=30 而不是 20：每层多拿 10 条不会多花一次调用额度，但能让池子少堆一层。
    # 实测（三个查询各跑一轮）Jamendo 段从 3.0s 降到 2.2s，调用次数 3 次 → 2 次
    candidates = await jamendo.search(
        fuzzytags=plan["fuzzytags"],
        vocalinstrumental=plan["vocalinstrumental"],
        speed=plan["speed"],
        durationbetween=plan["durationbetween"],
        limit=30,
        exclude_id=exclude_id,
    )
    if not candidates:
        return _response(
            mode="empty",
            seed=seed_name,
            explain="曲库暂时没有匹配的结果，换个说法试试",
            tags=plan["fuzzytags"],
        )

    # 4. 重排：失败就保持 Jamendo 原顺序，理由用规则拼
    # 放宽层是整批拉的，最后一层会把候选冲到 57 条左右。这里裁到池目标再喂模型：
    # 45 条已是 want 的 3 倍，多出的只会线性增加输入 token 和重排耗时，对排序质量没有帮助
    pool = candidates[: jamendo.POOL_TARGET]
    ranked = await llm.rank_tracks(query, plan, pool, want) if llm.enabled() else None

    if ranked:
        tracks = ranked["tracks"][:want]
        vibe = ranked["vibe"] or plan["explain"]
        mode = "llm"
    else:
        tracks = [{**t, "reason": rules.describe(t)} for t in candidates[:want]]
        vibe = plan["explain"]
        mode = "llm-parse-rule-rank" if parsed_by_llm else "rule"

    log.info("返回 %d 条，mode=%s", len(tracks), mode)
    return _response(
        mode=mode,
        vibe=vibe,
        seed=seed_name,
        explain=plan["explain"],
        tags=plan["fuzzytags"],
        tracks=tracks,
    )


# ---- 独白：按需生成，播放时朗读 ----

# 同一句需求 + 同一首歌，内容不会变，缓存起来避免重复烧 token（重启即失效）
_mono_cache: dict[str, str] = {}
_MONO_CACHE_MAX = 300
# 同一句话下已经生成过的独白。模型在相似输入下会给出同一段，用它来查重
_mono_recent: dict[str, list[str]] = {}
_MONO_RECENT_MAX = 24


def _too_similar(text: str, others: list[str]) -> bool:
    return any(SequenceMatcher(None, text, o).ratio() > 0.75 for o in others)


def _fallback_monologue(body: MonologueIn) -> str:
    """没配模型时的兜底：不装腔，把用户原话和推荐理由拼成两句能读的话。"""
    scene = body.query.strip()
    reason = body.reason.strip().rstrip("。")
    if scene and reason:
        return f"{scene}。{reason}。声音不用大，让它自己走。"
    if reason:
        return f"{reason}。声音不用大，让它自己走。"
    if scene:
        return f"{scene}。先听着，别的等会儿再说。"
    return ""


@app.post("/api/monologue")
async def make_monologue(body: MonologueIn) -> dict:
    key = f"{body.query.strip()}|{body.id}"
    if key in _mono_cache:
        return {"ok": True, "monologue": _mono_cache[key], "cached": True}

    query = body.query.strip()
    payload = {
        "name": body.name,
        "artist": body.artist,
        "tags": body.tags,
        "vocal": body.vocal,
        "speed": body.speed,
        "reason": body.reason,
    }
    recent = _mono_recent.setdefault(query, [])
    text = await llm.monologue(query, payload)

    # 和同一句话下已经生成过的独白撞车时重写一次。
    # 这一步是被真实反馈逼出来的：温度调到 0.95 后多数情况已经不同，
    # 但风格相近的两首歌依然会收敛到同一段，用户换歌听到同样的独白就是 bug。
    if text and _too_similar(text, recent):
        log.info("独白与已用过的说法接近，重写一次")
        retry = await llm.monologue(query, payload, avoid=recent)
        if retry and not _too_similar(retry, recent):
            text = retry

    if not text:
        text = _fallback_monologue(body)

    if text:
        if len(_mono_cache) >= _MONO_CACHE_MAX:
            _mono_cache.pop(next(iter(_mono_cache)))
        _mono_cache[key] = text
        recent.append(text)
        if len(recent) > _MONO_RECENT_MAX:
            recent.pop(0)
        # 查询种类也不能无限增长
        if len(_mono_recent) > 60:
            _mono_recent.pop(next(iter(_mono_recent)))
        log.info("独白生成《%s》%d 字", body.name, len(text))
    return {"ok": bool(text), "monologue": text}


# ---- 收藏：单用户、无登录，存在 backend/data/favorites.json ----


@app.get("/api/favorites")
async def get_favorites() -> dict:
    return {"ok": True, "tracks": await favorites.list_all()}


@app.post("/api/favorites")
async def add_favorite(track: FavoriteIn) -> dict:
    # 三个接口都返回完整列表，前端直接整体替换即可，不必自己维护增删逻辑
    items = await favorites.add(track.model_dump())
    log.info("收藏 %s（现有 %d 条）", track.name, len(items))
    return {"ok": True, "tracks": items}


@app.delete("/api/favorites/{track_id}")
async def remove_favorite(track_id: str) -> dict:
    items = await favorites.remove(track_id)
    log.info("取消收藏 %s（现有 %d 条）", track_id, len(items))
    return {"ok": True, "tracks": items}
