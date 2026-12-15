"""大模型层：查询解析 + 结果重排。

只用 OpenAI 兼容协议（{base_url}/chat/completions），厂商靠 .env 切换，
代码里不出现任何厂商专有字段或 SDK。

两条铁律：
1. 两个函数在异常时一律返回 None，绝不把异常抛到接口层——降级由 main.py 负责。
2. rank_tracks 拿到 id 后必须回查候选集合，凡不在集合里的 id 直接丢弃。
   模型编造歌名是稳定行为，这是唯一防线。
"""

from __future__ import annotations

import json
import logging
import re

import httpx

from .config import settings
from .rules import describe

log = logging.getLogger(__name__)

SPEED_OK = {"verylow", "low", "medium", "high", "veryhigh"}
VI_OK = {"vocal", "instrumental"}

# Jamendo 封闭标签词表。必须内嵌进 system prompt：
# 让模型自由发挥标签，结果必然是空列表（服务端只认这些词）。
VOCAB = """genres: acoustic, ambient, blues, classical, dance, easy-listening, electronic, folk, funk, hiphop, holiday, jazz, latin, lounge, metal, newage, pop, punk, reggae, rock, soul, soundtrack, trip-hop, world
instruments: acousticguitar, bass, cello, drums, electricguitar, electricpiano, flute, guitar, harmonica, harp, orchestra, organ, percussion, piano, rhodes, saxophone, strings, synthesizer, trumpet, viola, violin
moods: ambient, background, bright, calm, christmas, dark, deep, dreamy, energetic, epic, fun, happy, heavy, hopeful, inspiring, love, meditative, melancholic, mellow, mysterious, peaceful, positive, powerful, relaxing, romantic, sad, sentimental, soft, sorrow, space, uplifting"""

PARSE_SYSTEM = f"""你是音乐检索助手，只做一件事：把用户的一句话翻译成 Jamendo API 的检索条件。

只输出一个 JSON 对象，不要 markdown 代码块，不要任何解释文字。结构：
{{"is_song_title": false, "song_title": "", "fuzzytags": [], "vocalinstrumental": "", "speed": "", "durationbetween": "", "explain": ""}}

字段规则：
- is_song_title：用户说的是某个具体歌名（如"晴天""海阔天空""Shape of You"）时为 true，并把歌名原样放进 song_title；描述心情、场景、风格时为 false。
- fuzzytags：1-4 个英文小写标签，只能从下面的词表里选，不得自造、不得输出中文、不得输出整句。
- vocalinstrumental：只能是 "vocal" 或 "instrumental"。用户提到"纯音乐""不要人声""轻音乐""纯器乐"时填 instrumental，其余留空字符串。
- speed：只能是 "verylow" / "low" / "medium" / "high" / "veryhigh"。睡前、深夜、安静、专注、冥想类描述倾向 low 或 verylow；运动、派对倾向 high。
- durationbetween：形如 "120_360"（秒），不确定就留空字符串。
- explain：一句中文，说明你怎么理解这句话，不超过 30 字。

标签词表（只能用这些词）：
{VOCAB}"""

RANK_SYSTEM = """你是音乐编辑，从候选曲目里替用户挑歌。

候选是真实存在的 Jamendo 曲目，字段：id（曲目 id）、name（曲名）、artist（艺术家）、tags（标签）、voc（是否人声）、speed（速度档）、sec（时长秒）。

要求：
1. 只能从候选里挑，id 必须原样复制。绝对不要编造 id 或曲名——不存在于候选的 id 会被程序丢弃。
2. 按贴合度从高到低排序，挑出 want 首；候选不足时全部返回。
3. 每条给一句中文推荐理由，30 字以内，要具体到乐器、节奏、情绪，不要写"很适合你""值得一听"这类空话。
4. 只输出一个 JSON 对象，不要代码块，不要解释文字：
{"picks": [{"id": "曲目id", "reason": "中文理由"}], "vibe": "一句话概括这批歌的整体气质"}"""


def enabled() -> bool:
    return bool(
        settings.llm_api_key.strip()
        and settings.llm_base_url.strip()
        and settings.llm_model.strip()
    )


def _loads(text: str) -> dict | None:
    """模型经常裹一层 ```json，这里剥掉再取第一个完整对象。"""
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


async def _chat(
    system: str,
    user: str,
    max_tokens: int,
    timeout: float = 25.0,
    temperature: float = 0.2,
) -> dict | None:
    if not enabled():
        return None
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": settings.llm_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        # 结构化任务（翻标签、排序）要稳定，用低温；写独白这类创作任务必须调高，
        # 否则同一句话在不同曲目上会收敛成同一段文字
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    # 思考型模型默认会先生成一大段推理再回答，那部分同样按输出 token 计费，
    # 而这两个任务（翻标签、挑 15 首）用不上推理链，所以默认关掉。
    # 设 LLM_THINKING=default 可不发该字段，兼容不认它的厂商。
    if settings.llm_thinking in ("disabled", "enabled"):
        body["thinking"] = {"type": settings.llm_thinking}

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=body, headers=headers)
            resp.raise_for_status()
            payload = resp.json()
        content = payload["choices"][0]["message"]["content"]
        usage = payload.get("usage") or {}
        if usage:
            # 把 token 消耗打进日志，便于核对成本而不是靠猜
            log.info(
                "LLM tokens 输入 %s（命中缓存 %s）/ 输出 %s",
                usage.get("prompt_tokens", "?"),
                usage.get("prompt_cache_hit_tokens", 0),
                usage.get("completion_tokens", "?"),
            )
        return _loads(content)
    except Exception as exc:
        # 鉴权失败、模型名写错、超时、返回非 JSON，统统算"这条链路不可用"，交给上层降级
        log.warning("LLM 调用失败，走降级：%s", exc)
        return None


def _clean_plan(raw: dict) -> dict:
    """清洗模型输出：非法枚举值置空，标签截断到 4 个，时长格式必须严格匹配。"""
    tags = raw.get("fuzzytags")
    if isinstance(tags, str):
        tags = re.split(r"[,，、\s]+", tags)
    if not isinstance(tags, list):
        tags = []

    clean_tags: list[str] = []
    for tag in tags:
        tag = str(tag).strip().lower()
        if tag and tag not in clean_tags:
            clean_tags.append(tag)

    speed = str(raw.get("speed") or "").strip().lower()
    vi = str(raw.get("vocalinstrumental") or "").strip().lower()
    duration = str(raw.get("durationbetween") or "").strip()

    return {
        "is_song_title": bool(raw.get("is_song_title")),
        "song_title": str(raw.get("song_title") or "").strip()[:80],
        "fuzzytags": clean_tags[:4],
        "vocalinstrumental": vi if vi in VI_OK else "",
        "speed": speed if speed in SPEED_OK else "",
        "durationbetween": duration if re.fullmatch(r"\d+_\d+", duration) else "",
        "explain": str(raw.get("explain") or "").strip()[:60],
    }


async def parse_query(query: str) -> dict | None:
    # 整个函数体都包在 try 里：清洗逻辑自己也可能抛（模型返回奇怪类型），
    # 而这里的契约是"任何情况都不许把异常抛到接口层"
    try:
        raw = await _chat(PARSE_SYSTEM, query, max_tokens=400)
        if raw is None:
            return None
        plan = _clean_plan(raw)
        if not plan["is_song_title"] and not plan["fuzzytags"] and not plan["vocalinstrumental"]:
            # 模型什么都没给（既没歌名也没标签），等同于解析失败，让上层用规则兜底
            log.warning("LLM 解析结果为空，降级规则匹配")
            return None
        return plan
    except Exception as exc:
        log.warning("LLM 解析异常，降级规则匹配：%s", exc)
        return None


MONOLOGUE_SYSTEM = """你在做一个深夜电台。听众说了一句话，你为他挑了一首歌，现在要对他说一段独白。

要求：
1. 40-55 个汉字，两三句话，口语，像对着一个人说，不要播音腔。
2. 这两三句里至少有一句要落在这首歌的具体声音上——乐器、鼓点、人声、质地。
   但只能用"声音线索"里能支撑的说法：标签没提到具体乐器时，不要点名钢琴、吉他、萨克斯，
   改写成质地和形态（厚的一层、干的颗粒、低频垫在下面、几乎不动、一直往上走）。
   宁可写虚的质地，也不要把乐器写错——听众正在听，写错立刻就会被发现。
3. 只写天气、路灯、杯子这类场景是不够的：那条街配哪首歌都成立。场景最多占一句。
4. 呼应听众那句话（时间、处境、情绪），但不要复述它。
5. 不要提曲名、艺术家、风格标签；不要说"下面这首""这首歌""为你播放""让我们一起"。
6. 不要用感叹号。不要总结，不要劝人振作。
7. 写完后自检一遍：这段话换到另一首歌上是否也成立？成立就重写，直到只有这一首能对上。
8. 只输出一个 JSON 对象，不要代码块，不要解释：{"monologue": "独白文本"}"""


def _mono_text(raw: dict | None) -> str:
    if not raw:
        return ""
    text = str(raw.get("monologue") or "").strip()
    # 模型偶尔会用引号把整段括起来，或者带上多余的前缀
    return text.strip("“”\"'「」 \n\t")


async def monologue(query: str, track: dict, avoid: list[str] | None = None) -> str | None:
    """为单首歌写一段可朗读的独白。

    按需生成而不是搜索时批量生成：实测批量 15 段会让搜索多等 4-6 秒，
    而这 15 段里用户通常只听开头两三首。
    """
    if not enabled():
        return None

    desc: dict = {
        "听众说": query.strip() or "随便听听",
        "曲名": track.get("name", ""),
        "艺术家": track.get("artist", ""),
        "标签": (track.get("tags") or [])[:4],
        "人声": track.get("vocal", ""),
        "速度": track.get("speed", ""),
        "编辑给的理由": track.get("reason", ""),
    }
    # 同一句话下已经用过的独白：模型在低温/相似输入下会写出同一段，必须显式让它避开
    if avoid:
        desc["已经用过的说法（必须换完全不同的切入角度和句式）"] = avoid[-3:]

    text = _mono_text(
        await _chat(
            MONOLOGUE_SYSTEM,
            json.dumps(desc, ensure_ascii=False),
            max_tokens=320,
            timeout=15.0,
            temperature=0.95,  # 创作任务，温度低了必然重复
        )
    )

    # 过短的独白通常意味着模型既没写够句子、也没写声音（实测出现过 17 字的空话）。
    # 只补一次，补不出来就用短的，不做无限重试
    if text and len(text) < 30:
        desc["上一次的写法（不要重复）"] = text
        desc["补充要求"] = "上一版太短了。这次写到 45 字左右，必须点出这首歌的声音，换一种完全不同的写法。"
        text = (
            _mono_text(
                await _chat(
                    MONOLOGUE_SYSTEM,
                    json.dumps(desc, ensure_ascii=False),
                    max_tokens=320,
                    timeout=15.0,
                    temperature=0.95,
                )
            )
            or text
        )

    if len(text) < 8:
        return None
    return text[:160]


async def rank_tracks(query: str, plan: dict, candidates: list[dict], want: int) -> dict | None:
    if not candidates:
        return None

    try:
        compact = [
            {
                "id": t["id"],
                "name": t["name"],
                "artist": t["artist"],
                "tags": t["tags"][:4],
                "voc": t["vocal"],
                "speed": t["speed"],
                "sec": t["duration"],
            }
            for t in candidates
        ]
        user = json.dumps(
            {"need": query, "understanding": plan.get("explain", ""), "want": want, "candidates": compact},
            ensure_ascii=False,
        )

        raw = await _chat(RANK_SYSTEM, user, max_tokens=2000)
        if raw is None:
            return None

        picks = raw.get("picks")
        if not isinstance(picks, list) or not picks:
            log.warning("LLM 重排未返回 picks，降级按 Jamendo 顺序取")
            return None

        by_id = {t["id"]: t for t in candidates}
        used: set[str] = set()
        tracks: list[dict] = []
        dropped = 0

        for pick in picks:
            if not isinstance(pick, dict):
                continue
            tid = str(pick.get("id") or "").strip()
            track = by_id.get(tid)
            if track is None or tid in used:
                dropped += 1  # 模型编的 id，丢弃
                continue
            used.add(tid)
            reason = str(pick.get("reason") or "").strip()[:60] or describe(track)
            tracks.append({**track, "reason": reason})
            if len(tracks) >= want:
                break

        if dropped:
            log.warning("丢弃 %d 个不在候选集合里的 id（模型编造）", dropped)
        if not tracks:
            return None

        return {
            "tracks": tracks,
            "vibe": str(raw.get("vibe") or "").strip()[:60],
        }
    except Exception as exc:
        log.warning("LLM 重排异常，降级按 Jamendo 顺序取：%s", exc)
        return None
