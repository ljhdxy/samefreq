"""中文关键词 → Jamendo 检索条件的降级映射。

没有大模型 key 时，全靠这张表把"下雨天的深夜"翻译成 Jamendo 能懂的标签。
表里的标签全部取自 Jamendo 的封闭词表（genres / instruments / moods），
自造标签不会报错，只会静默返回空列表——这是这套接口最阴的坑之一。
"""

from __future__ import annotations

# kw 里放中文口语的全部常见写法；tags 放 Jamendo 标签（fuzzytags 是 OR，多写几个能提高召回）
RULES: list[dict] = [
    {"kw": ["悲伤", "难过", "失落", "伤心", "心碎", "想哭", "哭"], "tags": ["sad", "melancholic", "sorrow"], "vi": "vocal", "speed": "low"},
    {"kw": ["孤独", "寂寞", "一个人", "独自", "孤单"], "tags": ["melancholic", "ambient", "mellow"], "vi": "", "speed": "verylow"},
    {"kw": ["忧郁", "emo", "低落", "丧", "压抑"], "tags": ["melancholic", "sad", "dark"], "vi": "", "speed": "verylow"},
    {"kw": ["开心", "高兴", "快乐", "愉快", "好心情", "雀跃"], "tags": ["happy", "upbeat", "fun"], "vi": "", "speed": "high"},
    {"kw": ["放松", "轻松", "舒服", "慵懒", "松弛", "发呆"], "tags": ["chill", "relaxing", "mellow"], "vi": "", "speed": "low"},
    {"kw": ["睡前", "深夜", "失眠", "晚安", "凌晨", "夜里", "半夜"], "tags": ["calm", "ambient", "dreamy"], "vi": "instrumental", "speed": "verylow"},
    {"kw": ["下雨", "雨天", "雨", "阴天"], "tags": ["melancholic", "piano", "chill"], "vi": "", "speed": "low"},
    {"kw": ["咖啡", "午后", "下午茶", "下午", "brunch"], "tags": ["lounge", "jazz", "chill"], "vi": "", "speed": "low"},
    {"kw": ["工作", "专注", "写代码", "编程", "学习", "看书", "写东西", "办公室", "加班"], "tags": ["instrumental", "ambient", "lofi"], "vi": "instrumental", "speed": "low"},
    {"kw": ["运动", "健身", "跑步", "撸铁", "出汗"], "tags": ["energetic", "electronic", "rock"], "vi": "", "speed": "high"},
    {"kw": ["派对", "聚会", "蹦迪", "夜店", "嗨"], "tags": ["dance", "electronic", "fun"], "vi": "", "speed": "high"},
    {"kw": ["浪漫", "恋爱", "约会", "甜蜜", "表白"], "tags": ["romantic", "love", "soul"], "vi": "vocal", "speed": "low"},
    {"kw": ["治愈", "温暖", "安慰", "疗愈", "被抱着"], "tags": ["soft", "acoustic", "hopeful"], "vi": "", "speed": "low"},
    {"kw": ["古风", "国风", "中国风", "江湖", "侠"], "tags": ["classical", "world", "strings"], "vi": "instrumental", "speed": "low"},
    {"kw": ["钢琴", "琴声"], "tags": ["piano", "classical", "calm"], "vi": "instrumental", "speed": ""},
    {"kw": ["吉他", "木吉他"], "tags": ["guitar", "acoustic", "folk"], "vi": "", "speed": ""},
    {"kw": ["纯音乐", "无人声", "不要人声", "轻音乐", "纯器乐", "背景音乐"], "tags": ["instrumental", "ambient", "calm"], "vi": "instrumental", "speed": ""},
    {"kw": ["爵士", "jazz", "蓝调"], "tags": ["jazz", "lounge"], "vi": "", "speed": ""},
    {"kw": ["摇滚", "rock", "乐队", "朋克"], "tags": ["rock", "electricguitar"], "vi": "", "speed": "high"},
    {"kw": ["电子", "电音", "edm", "合成器"], "tags": ["electronic", "synthesizer"], "vi": "", "speed": "high"},
    {"kw": ["说唱", "嘻哈", "rap", "hiphop", "饶舌"], "tags": ["hiphop", "urban"], "vi": "vocal", "speed": "medium"},
    {"kw": ["古典", "交响", "巴赫", "莫扎特", "奏鸣曲"], "tags": ["classical", "orchestra", "piano"], "vi": "instrumental", "speed": ""},
    {"kw": ["史诗", "宏大", "燃", "震撼", "战场"], "tags": ["epic", "orchestra", "soundtrack"], "vi": "instrumental", "speed": "medium"},
    {"kw": ["紧张", "悬疑", "惊悚", "压迫", "推理"], "tags": ["dark", "mysterious", "soundtrack"], "vi": "instrumental", "speed": "low"},
    {"kw": ["清晨", "早上", "早晨", "醒来", "通勤"], "tags": ["acoustic", "bright", "calm"], "vi": "", "speed": "medium"},
    {"kw": ["黄昏", "傍晚", "夕阳", "落日", "收工"], "tags": ["chill", "melancholic", "acoustic"], "vi": "", "speed": "low"},
    {"kw": ["开车", "兜风", "自驾", "公路", "高速"], "tags": ["rock", "electronic", "indie"], "vi": "", "speed": "medium"},
    {"kw": ["旅行", "旅途", "出发", "远方", "火车"], "tags": ["folk", "indie", "world"], "vi": "", "speed": "medium"},
    {"kw": ["冥想", "瑜伽", "正念", "助眠", "白噪音"], "tags": ["ambient", "meditative", "newage"], "vi": "instrumental", "speed": "verylow"},
    {"kw": ["节日", "圣诞", "过年", "新年", "春节"], "tags": ["holiday", "christmas", "happy"], "vi": "", "speed": "medium"},
    {"kw": ["随便", "都行", "来点", "不知道听什么", "推荐"], "tags": ["pop", "electronic", "chill", "rock"], "vi": "", "speed": ""},
]

# 标签 → 中文描述，用于降级模式下拼推荐理由（没有大模型时 reason 不能是空的）
# 词条按 Jamendo 实际返回的标签补全：只覆盖 genres 会漏掉 peaceful / atmospheric 这类
# 高频 mood，导致理由全塌缩成同一句。
TAG_CN = {
    # 器乐 / 编制
    "piano": "钢琴线条", "guitar": "吉他", "acousticguitar": "木吉他", "acoustic": "原声乐器",
    "strings": "弦乐", "violin": "小提琴", "cello": "大提琴", "viola": "中提琴",
    "orchestra": "管弦编制", "saxophone": "萨克斯", "trumpet": "小号", "flute": "长笛",
    "harp": "竖琴", "organ": "管风琴", "percussion": "打击乐", "drums": "鼓组",
    "synthesizer": "合成器", "electricguitar": "电吉他", "electricpiano": "电钢琴",
    "rhodes": "电钢音色", "harmonica": "口琴", "bass": "低频线条", "instrumental": "纯器乐",
    # 情绪 / 气质
    "sad": "底色偏沉", "melancholic": "情绪低回", "sorrow": "带点苦涩", "dark": "色调偏暗",
    "mysterious": "氛围悬着", "calm": "很安静", "peaceful": "平静", "neutral": "不抢戏",
    "chill": "松弛", "relaxing": "不催人", "mellow": "柔和", "soft": "质地轻",
    "dreamy": "有漂浮感", "ambient": "氛围铺底", "atmospheric": "有空间感", "soundscape": "声景",
    "space": "空旷", "deep": "有下沉感", "background": "适合垫在背后", "nature": "自然采样",
    "meditative": "冥想气质", "meditation": "冥想取向", "newage": "新世纪",
    "happy": "明亮", "upbeat": "轻快", "fun": "有点闹", "funny": "俏皮", "energetic": "有劲",
    "uplifting": "往上走", "hopeful": "留了点亮色", "inspiring": "提气", "positive": "正向",
    "powerful": "有力量", "epic": "气势足", "heavy": "压得沉", "serious": "严肃",
    "weird": "古怪", "sentimental": "略带感伤", "romantic": "缠绵", "love": "写情感",
    "sexy": "暧昧", "erotic": "暧昧", "documentary": "纪录感",
    # 风格
    "jazz": "爵士语汇", "lounge": "沙发音乐", "electronic": "电子纹理", "rock": "失真吉他",
    "hiphop": "说唱律动", "classical": "古典结构", "folk": "民谣叙事", "indie": "独立气质",
    "pop": "流行旋律", "soundtrack": "配乐感", "world": "民族色彩", "lofi": "低保真颗粒",
    "trip-hop": "缓拍律动", "dance": "舞曲骨架", "bright": "音色明亮", "urban": "都市节奏",
    "holiday": "节日气氛", "christmas": "圣诞音色",
}

SPEED_CN = {
    "verylow": "几乎不动", "low": "放得很慢", "medium": "中速推进",
    "high": "节奏偏快", "veryhigh": "冲得很猛",
}


def rule_parse(query: str) -> dict:
    """规则版 parse_query：返回结构必须与 llm.parse_query 完全一致，上层才能无差别使用。"""
    q = (query or "").lower()
    hits = [r for r in RULES if any(k.lower() in q for k in r["kw"])]

    tags: list[str] = []
    vi = ""
    speed = ""
    for rule in hits:
        for tag in rule.get("tags", []):
            if tag not in tags:
                tags.append(tag)
        vi = vi or rule.get("vi", "")
        speed = speed or rule.get("speed", "")

    if hits:
        # 一条规则里的关键词常有同义重叠（"下雨"/"雨"/"雨天"），每条规则只取命中的最长词，
        # 否则这句解释会读成"深夜、下雨、雨天"这种重复话
        picked = []
        for rule in hits:
            got = [k for k in rule["kw"] if k.lower() in q]
            if got:
                picked.append(max(got, key=len))
        explain = "按关键词理解：" + "、".join(dict.fromkeys(picked))
    else:
        explain = "没识别到明确的风格词，直接按热度兜底挑一轮"

    return {
        "is_song_title": False,
        "song_title": "",
        "fuzzytags": tags[:4],
        "vocalinstrumental": vi,
        "speed": speed,
        "durationbetween": "",
        "explain": explain[:80],
    }


def describe(track: dict) -> str:
    """给单曲拼一句中文推荐理由。信息全部来自 Jamendo 元数据，不允许编造。"""
    # 先挑出能翻译成中文的标签，再截断：只按位置取前 3 个，
    # 遇到 peaceful / atmospheric 这类未收录词就会把整句让给一个通用词
    parts = [TAG_CN[tag] for tag in (track.get("tags") or []) if tag in TAG_CN][:3]
    speed_cn = SPEED_CN.get(track.get("speed") or "")
    if speed_cn:
        parts.append(speed_cn)
    if track.get("vocal") == "instrumental":
        parts.append("没有人声")
    if not parts:
        return "风格不张扬，当背景音乐放着刚好"
    return "，".join(parts[:4])
