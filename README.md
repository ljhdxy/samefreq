# 听什么（samefreq）

一句话找歌：输入心情、场景或一个歌名，从 [Jamendo](https://www.jamendo.com) 免费曲库挑出可播放的音乐，每首附一句推荐理由，并在播放时用语音念一段独白、自动压低音乐音量。

## 功能

- **一句话检索**：自然语言 → 大模型解析为标签/速度/人声 → Jamendo 五层放宽检索 → 大模型重排并写推荐理由
- **降级链**：未配置大模型时自动退回中文关键词规则匹配，接口不会 500
- **随歌换色**：从封面提取色相驱动全局配色，只变色相、明度与饱和度由 CSS 锁定，并带对比度守卫
- **收藏**：曲目完整快照存 `backend/data/favorites.json`（不引入数据库）
- **独白朗读**：按需生成 40–55 字独白，浏览器内置语音合成朗读，朗读期间音乐自动压低、读完恢复；播放条右侧按钮可随时开关

## 技术栈

- 后端：Python 3.12+ / FastAPI / uvicorn / httpx，依赖用 [uv](https://docs.astral.sh/uv/) 管理
- 前端：Vue 3 + TypeScript + Vite

## 目录

```
backend/
  app/
    config.py      配置（.env）
    jamendo.py     Jamendo 检索（五层放宽、去重）
    llm.py         大模型解析 / 重排 / 独白生成
    rules.py       中文关键词 → 标签映射（无模型时兜底）
    favorites.py   收藏存储（原子写 + 异步锁）
    main.py        HTTP 接口
  pyproject.toml
  .env.example
frontend/
  src/
    App.vue            页面编排（搜索、收藏、播放、独白）
    components/        SearchBox / TrackList / TrackCard / PlayerBar
    audio/narrator.ts  语音合成封装（分段、音色选择、取消与重排）
    theme/palette.ts   封面取色与对比度守卫
    api/search.ts      全部 HTTP 请求
    styles/tokens.css  设计变量
```

## 启动

后端：

```bash
cd backend
cp .env.example .env      # 按需填写下列变量
uv sync
uv run uvicorn app.main:app --reload
```

前端：

```bash
cd frontend
npm install
npm run dev               # 打开 http://localhost:5173
```

Vite 已配置 `/api` 代理到 `http://127.0.0.1:8000`。

## 环境变量（backend/.env）

| 变量 | 必填 | 说明 |
|---|---|---|
| `JAMENDO_CLIENT_ID` | 是 | 在 https://devportal.jamendo.com 注册应用获取 |
| `LLM_BASE_URL` | 否 | 兼容 OpenAI 协议的接口地址，如 `https://api.deepseek.com/v1` |
| `LLM_API_KEY` | 否 | 对应的 API Key |
| `LLM_MODEL` | 否 | 模型名 |
| `LLM_THINKING` | 否 | `disabled` 关闭思考链以省 token（默认不发送该字段） |
| `PORT` | 否 | 默认 8000 |

大模型三项留空时，搜索退回关键词规则模式，功能仍可用，只是理由由标签拼接、没有大模型重排。

## 说明

- 曲库来自 Jamendo，遵循 CC 授权，仅供个人非商业使用，每首曲目均保留署名链接。
- `backend/.env` 与 `backend/data/` 已在 `.gitignore` 中排除，请勿提交。
