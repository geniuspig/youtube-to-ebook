---
name: youtube-to-ebook
description: Zero-AI-key pipeline that turns recent long-form YouTube videos into polished Chinese magazine-style EPUB ebooks and syncs them to Google Drive (with best-effort WeRead upload).
---

# YouTube to Ebook

将订阅的 YouTube 频道过去 7 天内的新长视频自动整理成**中文深度杂志长文 EPUB 电子书**，通过 Antigravity 定时自动化直接复用账号 AI 套餐（零 AI API Key）。

## 流程架构

```text
git pull (同步最新代码与 channels.txt)
  └─▶ python3 main.py fetch       # YouTube API v3（RSS 兜底）+ 字幕双引擎（youtube-transcript-api → yt-dlp → Supadata）
        └─▶ Antigravity Agent     # 按 prompts/article_prompt.md 写出中文深度长文 Markdown
              └─▶ python3 main.py build   # 打包中文排版 EPUB + HTML + Markdown 归档，更新 processed_videos.json
                    ├─▶ Google Drive（主交付：YouTube-to-Ebook 目录）
                    ├─▶ 微信读书（尽力而为：未登录/扫码过期时优雅跳过）
                    └─▶ Gmail SMTP（可选，配置凭据后启用）
```

## 常用命令

| 命令 | 说明 |
|------|------|
| `python3 main.py status` | 查看频道数、已处理数量、最新归档与脱敏 env 状态 |
| `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly` | 抓取最近 7 天未处理长视频及字幕 |
| `python3 main.py build --work-dir work/weekly` | 将 `work/weekly/articles/*.md` 打包为 EPUB/HTML/MD |
| `python3 scripts/setup_automation.py` | 生成 Antigravity 定时任务配置（每周日 16:00 北京时间） |

## 关键文件

- `channels.txt`：唯一频道配置源（每行一个 `@handle`，支持 `#` 注释）。
- `prompts/article_prompt.md`：中文深度杂志长文写作规范。
- `processed_videos.json`：已处理视频去重台账（UTF-8，建议随 Git 同步，避免本地/云端重复处理）。
- `work/`：临时中转目录（字幕与草稿，已被 `.gitignore` 忽略）。
- `newsletters/`：本地归档目录（EPUB、HTML、单篇 Markdown 与 JSON 元数据）。
- `dashboard.py`：可选 Streamlit 管理面板（`pip install streamlit && python3 -m streamlit run dashboard.py`）。

## 云端（Antigravity Remote）一键部署

```bash
git clone https://github.com/geniuspig/youtube-to-ebook.git && cd youtube-to-ebook
bash scripts/cloud_bootstrap.sh
```

1. 按提示补全 `.env` 中的 `YOUTUBE_API_KEY`、`SUPADATA_API_KEY` 和 `TRANSCRIPT_PROVIDER=supadata`。
2. 在云端 Antigravity Automations 面板中手动开启 **YouTube to Ebook Weekly**（默认 DISABLED，每周日 16:00 `Asia/Shanghai` 执行）。
3. **云端首次手动试跑（整理上一周）Prompt**：
   > 请在当前仓库执行一次 `youtube-to-ebook` 流程：先 `git pull --ff-only`，运行 `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly`；按 `prompts/article_prompt.md` 将每条字幕改写为中文深度长文写入 `work/weekly/articles/<video_id>.md`；运行 `python3 main.py build --work-dir work/weekly` 生成 EPUB；用 `gdrive` CLI 上传到 `YouTube-to-Ebook` 目录并返回链接（微信读书若无头/未登录则优雅跳过）；如可推送则仅提交并推送 `processed_videos.json`。
