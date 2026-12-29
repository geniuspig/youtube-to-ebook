# YouTube to Ebook

把你订阅的 YouTube 频道过去 7 天的新长视频，自动改写为**独立成篇的中文深度杂志长文**，打包为中文排版优化的 **EPUB 电子书**，连同网页版、单篇 Markdown 与去重台账 `processed_videos.json` 直接发布到 GitHub 仓库。

核心特点：**零 AI API Key + 原生适配 Google Antigravity 云端（Remote Agents + Cloud Automations）**，无需额外网盘，也不依赖本地电脑开机。

## 核心能力

- **Antigravity 云端原生初始化**：仓库内置 [.agents/environment.json](.agents/environment.json)，每次云端拉起全新沙箱时自动执行 `python3 -m pip install -r requirements.txt`。
- **频道独立配置**：统一在 [channels.txt](channels.txt) 管理 `@handle`，推到 GitHub 后下周云端定时任务自动生效。
- **双引擎视频与字幕抓取**：YouTube Data API v3（免费 RSS 兜底）+ 字幕三层兜底（云端设 `TRANSCRIPT_PROVIDER=supadata` 优先走 Supadata，防止机房 IP 被拦）。
- **中文深度长文规范**：统一维护在 [prompts/article_prompt.md](prompts/article_prompt.md)，包含「核心看点」导读、自然中文特稿叙述、专有名词首现保留英文与原话金句。
- **GitHub 一站式交付与状态同步**：[ebook_builder.py](ebook_builder.py) 生成带封面、导读目录页与中文排版样式的 EPUB、HTML 网页版与单篇 Markdown 到 `newsletters/`，由 [scripts/sync_state.py](scripts/sync_state.py) 统一连同 `processed_videos.json` 推回 GitHub（若沙箱限制直推 `main`，自动改推 `issue/YYYY-MM-DD-<sha>` 分支并尝试用 `gh` 开 PR）。

## Antigravity 云端配置指南

### 1. 绑定仓库
在 Antigravity 云端打开或创建项目，关联 GitHub 仓库 `geniuspig/youtube-to-ebook`（沙箱会自动读取 `.agents/environment.json` 安装依赖）。

### 2. 配置环境变量（Project Settings → Environment）
```bash
YOUTUBE_API_KEY=<你的 YouTube Data API v3 Key>
SUPADATA_API_KEY=<你的 Supadata API Key>
TRANSCRIPT_PROVIDER=supadata
```
*(确保云端 GitHub 凭据可推送 `geniuspig/youtube-to-ebook`。)*

### 3. 创建 Cloud Automation（每周日 16:00 `Asia/Shanghai`，美国低峰期）
粘贴以下 Prompt：

> 请在当前仓库执行每周 `youtube-to-ebook` 流程：
> 1. 运行 `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly` 抓取过去 7 天未处理的长视频与字幕；若 `video_count` 为 0，直接汇报“本周无新视频”并结束。
> 2. 阅读 `prompts/article_prompt.md` 与 `work/weekly/manifest.json`，逐条读取视频简介与字幕，写出独立、详实的中文深度杂志长文 Markdown，分别写入对应 `article_file`。
> 3. 运行 `python3 main.py build --work-dir work/weekly` 生成 EPUB/HTML/Markdown 归档并更新 `processed_videos.json`。
> 4. 运行 `python3 scripts/sync_state.py`，将 `newsletters/` 与 `processed_videos.json` 提交并推送到 GitHub（直推失败时自动推分支并尝试开 PR）。
> 5. 汇报本周篇目清单、EPUB 仓库路径与 GitHub 推送/PR 结果。

## 本地调试（可选）

```bash
pip install -r requirements.txt
cp .env.example .env
python3 main.py status
python3 main.py fetch --days 7 --max-per-channel 1 --limit 1 --work-dir work/smoke_test
# 可选管理面板：pip install streamlit && python3 -m streamlit run dashboard.py
```

## 目录结构

```text
├── .agents/environment.json   # Antigravity 云端自动安装依赖配置
├── channels.txt               # 频道列表（唯一配置源）
├── prompts/article_prompt.md  # 中文深度长文写作规范
├── main.py                    # 分段式 CLI：fetch / build / status
├── get_videos.py              # YouTube API v3 + RSS 兜底抓取
├── get_transcripts.py         # Supadata / youtube-transcript-api / yt-dlp
├── ebook_builder.py           # 中文优化 EPUB / HTML / Markdown 归档构建
├── send_email.py              # 可选 Gmail SMTP 邮件发送
├── video_tracker.py           # UTF-8 已处理视频去重台账
├── scripts/sync_state.py      # 发布 newsletters/ 与 processed_videos.json 至 GitHub（含 PR 兜底）
├── dashboard.py               # 可选 Streamlit 管理面板
└── newsletters/               # 每周 EPUB / HTML / Markdown 归档（直接推送到 GitHub）
```

## License

MIT
