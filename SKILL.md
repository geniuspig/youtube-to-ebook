---
name: youtube-to-ebook
description: Zero-AI-key Antigravity Cloud pipeline that turns recent long-form YouTube videos into polished Chinese magazine-style EPUB ebooks, uploads them to Google Drive, and syncs processed_videos.json back to GitHub.
---

# YouTube to Ebook (Antigravity Cloud)

在 **Google Antigravity 云端（Remote Agents + Cloud Automations）** 每周自动把订阅 YouTube 频道过去 7 天的新长视频改写为**中文深度杂志长文 EPUB 电子书**，上传到 **Google Drive**，并把去重记录 `processed_videos.json` 同步回 GitHub。

## 流程架构

```text
Antigravity Cloud 沙箱（读取 .agents/environment.json 自动安装依赖）
  └─▶ python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly
        # YouTube Data API v3（RSS 兜底）+ 字幕引擎（Supadata 优先，免费引擎兜底）
        └─▶ Antigravity Agent（复用账号 AI 套餐，零 AI Key）
              # 按 prompts/article_prompt.md 写出中文深度长文 Markdown
              └─▶ python3 main.py build --work-dir work/weekly
                    # 生成中文排版 EPUB + HTML + Markdown 归档，更新 processed_videos.json
                    ├─▶ gdrive CLI 上传 EPUB 至 Google Drive（YouTube-to-Ebook）
                    └─▶ python3 scripts/sync_state.py（仅提交并推送 processed_videos.json）
```

## 常用命令

| 命令 | 说明 |
|------|------|
| `python3 main.py status` | 查看频道数、已处理数量、最新归档与脱敏 env 状态 |
| `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly` | 抓取最近 7 天未处理长视频及字幕 |
| `python3 main.py build --work-dir work/weekly` | 打包 `work/weekly/articles/*.md` 为 EPUB/HTML/MD |
| `python3 scripts/sync_state.py [--dry-run]` | 仅将 `processed_videos.json` 提交并推送回 GitHub（支持受保护分支 PR 兜底） |

## 云端环境变量（Project Settings → Environment）

- `YOUTUBE_API_KEY`（推荐）：YouTube Data API v3 Key
- `SUPADATA_API_KEY`（云端必配）：Supadata API Key（防止机房 IP 被 YouTube 拦字幕）
- `TRANSCRIPT_PROVIDER=supadata`
- `GDRIVE_FOLDER_NAME=YouTube-to-Ebook`

## 云端定时任务（推荐：每周日 16:00 `Asia/Shanghai`）

将以下 Prompt 粘贴至 Antigravity Cloud Automation：

> 请在当前仓库执行每周 `youtube-to-ebook` 流程：
> 1. 运行 `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly` 抓取过去 7 天未处理的长视频与字幕；若 `video_count` 为 0，直接汇报“本周无新视频”并结束。
> 2. 阅读 `prompts/article_prompt.md` 与 `work/weekly/manifest.json`，逐条读取视频简介与字幕，写出独立、详实的中文深度杂志长文 Markdown，分别写入对应 `article_file`。
> 3. 运行 `python3 main.py build --work-dir work/weekly` 生成 EPUB 并更新 `processed_videos.json`。
> 4. 使用 `gdrive` CLI 查找或创建 `YouTube-to-Ebook` 目录，上传生成的 `.epub` 并获取分享/查看链接。
> 5. 运行 `python3 scripts/sync_state.py`，仅将更新后的 `processed_videos.json` 同步回 GitHub（直推失败时自动推分支并尝试开 PR）。
> 6. 汇报本周篇目清单、EPUB Google Drive 链接与状态同步结果。
