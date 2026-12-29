# YouTube to Ebook

把你订阅的 YouTube 频道过去 7 天的新长视频，自动改写为**独立成篇的中文深度杂志长文**，打包为中文排版优化的 **EPUB 电子书**（默认命名 `YYYY年第W周-AI长文周刊.epub`），连同网页版、单篇 Markdown 与去重台账 `processed_videos.json` 直接发布到 GitHub 仓库，并可选自动上传到**微信读书网页端**。

核心特点：**零 AI API Key + 原生适配 Google Antigravity 云端（Remote Agents + Cloud Automations）**，无需额外网盘，也不依赖本地电脑开机。

## 核心能力

- **Antigravity 云端原生初始化**：仓库内置 [.agents/environment.json](.agents/environment.json)，每次云端拉起全新沙箱时自动执行 `python3 -m pip install -r requirements.txt`。
- **频道独立配置**：统一在 [channels.txt](channels.txt) 管理 `@handle`，推到 GitHub 后下周云端定时任务自动生效。
- **双引擎视频与字幕抓取**：YouTube Data API v3（`X-Goog-Api-Key` 请求头，免费 RSS 兜底）+ 字幕三层兜底（只要配置了 `SUPADATA_API_KEY` 就会自动优先走 Supadata，防止机房 IP 被拦，无需额外配置 `TRANSCRIPT_PROVIDER`）。
- **中文深度长文规范**：统一维护在 [prompts/article_prompt.md](prompts/article_prompt.md)，包含「核心看点」导读、自然中文特稿叙述、专有名词首现保留英文与原话金句。
- **统一周刊命名与 GitHub 一站式交付**：[ebook_builder.py](ebook_builder.py) 按 `Asia/Shanghai` ISO 周生成 `YYYY年第W周-AI长文周刊`（例如 `2026年第53周-AI长文周刊.epub`）及同名 HTML/JSON/`_articles/` 目录到 `newsletters/`（同周重复构建自动加 `_2` 防覆盖），由 [scripts/sync_state.py](scripts/sync_state.py) 连同 `processed_videos.json` 推回 GitHub（若沙箱限制直推 `main`，自动改推 `issue/YYYY-MM-DD-<sha>` 分支并尝试用 `gh` 开 PR）。
- **微信读书自动上传与无阻塞降级（可选）**：[weread_uploader.py](weread_uploader.py) 走微信读书墨水屏接口（`i.weread.qq.com`）：运行 `python3 main.py weread-login` 微信扫码一次拿到长期 `refreshToken`，存入 `WEREAD_AUTH`；每次运行现换 `accessToken` 并直传腾讯云 COS 入书架（零额外依赖）。未配置、登录过期或触发 `-2041` 安全验证时会自动**降级跳过**并明确提示 **「登录可能已过期」**，绝不阻塞打包与 GitHub 发布。

## Antigravity 云端配置指南

### 1. 绑定仓库
在 Antigravity 云端打开或创建项目，关联 GitHub 仓库 `geniuspig/youtube-to-ebook`（沙箱会自动读取 `.agents/environment.json` 安装依赖）。

### 2. 配置环境变量（Project Settings → Environment）
```bash
SUPADATA_API_KEY=<你的 Supadata API Key（云端必需，配置后自动优先走 Supadata）>
YOUTUBE_API_KEY=<你的 YouTube Data API v3 Key（可选推荐，不填自动降级免费 RSS）>
WEREAD_AUTH=<可选：运行 python3 main.py weread-login 扫码生成的 {"vid":"...","deviceId":"...","refreshToken":"..."} JSON>
```
*(确保云端 GitHub 凭据可推送 `geniuspig/youtube-to-ebook`。)*

### 3. 创建 Cloud Automation（每周日 16:00 `Asia/Shanghai`，美国低峰期）
粘贴以下 Prompt：

> 请在当前仓库执行每周 `youtube-to-ebook` 流程：
> 1. 运行 `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly` 抓取过去 7 天未处理的长视频与字幕；若 `video_count` 为 0，直接汇报“本周无新视频”并结束。
> 2. 阅读 `prompts/article_prompt.md` 与 `work/weekly/manifest.json`，逐条读取视频简介与字幕，写出独立、详实的中文深度杂志长文 Markdown，分别写入对应 `article_file`。
> 3. 运行 `python3 main.py build --work-dir work/weekly` 生成 `YYYY年第W周-AI长文周刊.epub` 等归档、更新 `processed_videos.json`，并自动尝试上传微信读书（若登录过期/失败会自动降级跳过并提示，不要阻塞，继续下一步）。
> 4. 运行 `python3 scripts/sync_state.py`，将 `newsletters/` 与 `processed_videos.json` 提交并推送到 GitHub（直推失败时自动推分支并尝试开 PR）。
> 5. 汇报本周篇目清单、EPUB 仓库路径、GitHub 推送/PR 结果，以及微信读书上传结果（如已降级或提示登录可能过期请重点提醒）。

## 本地调试（可选）

```bash
pip install -r requirements.txt
cp .env.example .env
python3 main.py status
python3 main.py fetch --days 7 --max-per-channel 1 --limit 1 --work-dir work/smoke_test
python3 main.py weread-login                        # 微信扫码一次，生成 WEREAD_AUTH JSON
python3 main.py upload-weread --check              # 检查 WEREAD_AUTH 登录态
python3 main.py upload-weread                      # 上传 newsletters/ 最新 EPUB 到微信读书
python3 main.py build --work-dir work/weekly --skip-weread  # 打包但跳过微信读书上传
```

## 目录结构

```text
├── .agents/environment.json   # Antigravity 云端自动安装依赖配置
├── channels.txt               # 频道列表（唯一配置源）
├── prompts/article_prompt.md  # 中文深度长文写作规范
├── main.py                    # 分段式 CLI：fetch / build / weread-login / upload-weread / status
├── get_videos.py              # YouTube API v3（Header Auth）+ RSS 兜底抓取
├── get_transcripts.py         # Supadata / youtube-transcript-api / yt-dlp
├── ebook_builder.py           # 中文优化 EPUB / HTML / Markdown 归档构建
├── weread_uploader.py         # 微信读书墨水屏 API 上传、扫码登录与无阻塞降级
├── video_tracker.py           # UTF-8 已处理视频去重台账
├── scripts/sync_state.py      # 发布 newsletters/ 与 processed_videos.json 至 GitHub（含 PR 兜底）
└── newsletters/               # 每周 EPUB / HTML / Markdown 归档（直接推送到 GitHub）
```

## License

MIT
