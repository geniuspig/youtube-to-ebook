# YouTube to Ebook

把你订阅的 YouTube 频道过去 7 天的新长视频，自动改写为**独立成篇的中文深度杂志长文**，打包为中文排版优化的 **EPUB 电子书**，并同步上传到 **Google Drive**（可选尽力上传微信读书与 Gmail 邮寄）。

核心特点：**零 AI API Key** —— 配合 Antigravity 定时自动化，直接复用你当前账号的 AI 套餐完成长文写作。

## 核心能力

- **频道独立配置**：统一在 [channels.txt](channels.txt) 管理 `@handle`，每次定时任务自动 `git pull` 同步最新列表。
- **视频抓取双引擎**：优先使用 YouTube Data API v3（`uploads` 播放列表保证严格倒序 + 完整简介纠错），未配置或配额耗尽时自动降级到 **YouTube 免费 RSS**；自动过滤 Shorts，支持设置回溯天数与每频道上限。
- **字幕提取三层兜底**：默认 `youtube-transcript-api` → `yt-dlp` → `Supadata API`（云端 IP 被限流时填入 `SUPADATA_API_KEY` 即可切换）。
- **中文深度长文规范**：统一维护在 [prompts/article_prompt.md](prompts/article_prompt.md)，包含「核心看点」导读、自然中文特稿叙述、专有名词首现保留英文与原话金句。
- **独立归档交付**：[ebook_builder.py](ebook_builder.py) 自动产出带封面、导读目录页、中文字体样式的 EPUB，以及 HTML 网页版和单篇 Markdown 源稿，彻底与邮件解耦。
- **跨端去重同步**：`processed_videos.json` 取消忽略并采用 UTF-8 编码，方便本地 Mac 与云端 Antigravity Remote 共享已处理记录。

## 快速开始

### 1. 安装依赖

```bash
git clone https://github.com/geniuspig/youtube-to-ebook.git
cd youtube-to-ebook
pip install -r requirements.txt
```

### 2. 配置环境变量

```bash
cp .env.example .env
```

- `YOUTUBE_API_KEY`（推荐，免费）：在 Google Cloud Console 启用 YouTube Data API v3 后创建；不填也会自动走 RSS 兜底。
- `SUPADATA_API_KEY`（可选）：如果部署在云端机房 IP 且免费字幕引擎被限流，填入后自动兜底（也可设 `TRANSCRIPT_PROVIDER=supadata` 优先走 Supadata）。
- `GMAIL_ADDRESS` / `GMAIL_APP_PASSWORD`（可选）：仅在需要同时发邮件时填写。

### 3. 本地分步试跑

```bash
# 查看状态
python3 main.py status

# 抓取过去 7 天长视频与字幕（示例限制 1 条用于冒烟测试）
python3 main.py fetch --days 7 --max-per-channel 1 --limit 1 --work-dir work/smoke_test

# 在 Antigravity 中按 prompts/article_prompt.md 写出 work/smoke_test/articles/<video_id>.md 后打包
python3 main.py build --work-dir work/smoke_test --no-mark-processed
```

### 4. 云端（Antigravity Remote）一键部署与每周自动化

```bash
git clone https://github.com/geniuspig/youtube-to-ebook.git
cd youtube-to-ebook
bash scripts/cloud_bootstrap.sh
```

脚本会自动安装依赖、初始化 `.env`（请填入 `YOUTUBE_API_KEY`、`SUPADATA_API_KEY` 并保持 `TRANSCRIPT_PROVIDER=supadata`）、检查状态，并生成每周日 **16:00（`Asia/Shanghai`，对应美西周日凌晨低峰期）** 的定时任务配置 `~/.gemini/config/sidecars/youtube-to-ebook/sidecar.json`（默认 **DISABLED**，需在 Automations 面板手动开启）。

**云端首次手动试跑（整理上一周）Prompt（直接粘贴到云端对话）：**

> 请在当前仓库执行一次 `youtube-to-ebook` 流程：先 `git pull --ff-only`，运行 `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly`；按 `prompts/article_prompt.md` 将每条字幕改写为中文深度长文写入 `work/weekly/articles/<video_id>.md`；运行 `python3 main.py build --work-dir work/weekly` 生成 EPUB；用 `gdrive` CLI 上传到 `YouTube-to-Ebook` 目录并返回链接（微信读书若无头/未登录则优雅跳过）；如可推送则仅提交并推送 `processed_videos.json`。

### 5. 可选 Web 管理面板

```bash
pip install streamlit
python3 -m streamlit run dashboard.py
```

可用于可视化增删 `channels.txt`、编辑 `prompts/article_prompt.md`、查看归档与已处理记录。

## 目录结构

```text
├── channels.txt               # 频道列表（唯一配置源）
├── prompts/article_prompt.md  # 中文深度长文写作规范
├── main.py                    # 分段式 CLI：fetch / build / status
├── get_videos.py              # YouTube API v3 + RSS 兜底抓取
├── get_transcripts.py         # youtube-transcript-api → yt-dlp → Supadata
├── ebook_builder.py           # 中文优化 EPUB / HTML / Markdown 归档构建
├── send_email.py              # 可选 Gmail SMTP 邮件发送
├── video_tracker.py           # UTF-8 已处理视频去重台账
├── write_articles.py          # 可选旧版 Anthropic API 写作脚本
├── dashboard.py               # 可选 Streamlit 管理面板
├── scripts/setup_automation.py# 生成 Antigravity 定时自动化配置
└── newsletters/               # 本地归档输出（不入 Git）
```

## License

MIT
