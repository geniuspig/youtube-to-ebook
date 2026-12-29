---
name: youtube-to-ebook
description: Zero-AI-key Antigravity Cloud pipeline that turns recent long-form YouTube videos into polished Chinese magazine-style EPUB ebooks (YYYY年第W周-AI长文周刊), optionally uploads them to WeRead Web, and publishes archives + processed_videos.json to GitHub.
---

# YouTube to Ebook (Antigravity Cloud)

在 **Google Antigravity 云端（Remote Agents + Cloud Automations）** 每周自动把订阅 YouTube 频道过去 7 天的新长视频改写为**中文深度杂志长文 EPUB 电子书**（默认命名 `YYYY年第W周-AI长文周刊.epub`），可选上传至**微信读书网页端**，并连同 HTML 网页版、单篇 Markdown 与去重记录 `processed_videos.json` 直接发布到 GitHub 仓库。

## 流程架构

```text
Antigravity Cloud 沙箱（读取 .agents/environment.json 自动安装依赖）
  └─▶ python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly
        # YouTube Data API v3（RSS 兜底）+ 字幕引擎（配置 SUPADATA_API_KEY 后自动优先 Supadata）
        └─▶ Antigravity Agent（复用账号 AI 套餐，零 AI Key）
              # 按 prompts/article_prompt.md 写出中文深度长文 Markdown
              └─▶ python3 main.py build --work-dir work/weekly
                    # 生成 YYYY年第W周-AI长文周刊.epub 等归档，更新 processed_videos.json
                    # 自动尝试上传微信读书（失败或登录超时会降级跳过并提示“登录可能已过期”）
                    └─▶ python3 scripts/sync_state.py
                          # 发布 newsletters/ 与 processed_videos.json 至 GitHub（受保护分支自动开 PR）
```

## 常用命令

| 命令 | 说明 |
|------|------|
| `python3 main.py status` | 查看频道数、已处理数量、最新归档与脱敏 env 状态 |
| `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly` | 抓取最近 7 天未处理长视频及字幕 |
| `python3 main.py build --work-dir work/weekly [--skip-weread]` | 打包为 `YYYY年第W周-AI长文周刊.epub` 等并尝试上传微信读书（失败自动降级） |
| `python3 main.py weread-login` | 微信扫码一次，生成长期 `WEREAD_AUTH` JSON |
| `python3 main.py upload-weread [epub_path] [--check]` | 手动上传 EPUB 至微信读书或检查 `WEREAD_AUTH` 登录态 |
| `python3 scripts/sync_state.py [--dry-run]` | 将 `newsletters/` 与 `processed_videos.json` 提交并推送回 GitHub |

## 云端环境变量（Project Settings → Environment）

- `SUPADATA_API_KEY`（云端必配）：Supadata API Key（防止机房 IP 被 YouTube 拦字幕；配置后自动优先走 Supadata，无需手配 `TRANSCRIPT_PROVIDER`）
- `YOUTUBE_API_KEY`（可选推荐）：YouTube Data API v3 Key（不填自动降级免费 RSS）
- `WEREAD_AUTH`（可选）：运行 `python3 main.py weread-login` 扫码生成的 JSON（`{"vid":"...","deviceId":"...","refreshToken":"..."}`；失效时自动降级跳过并提示登录可能已过期）

## 云端定时任务（推荐：每周日 16:00 `Asia/Shanghai`）

将以下 Prompt 粘贴至 Antigravity Cloud Automation：

> 请在当前仓库执行每周 `youtube-to-ebook` 流程：
> 1. 运行 `python3 main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly` 抓取过去 7 天未处理的长视频与字幕；若 `video_count` 为 0，直接汇报“本周无新视频”并结束。
> 2. 阅读 `prompts/article_prompt.md` 与 `work/weekly/manifest.json`，逐条读取视频简介与字幕，写出独立、详实的中文深度杂志长文 Markdown，分别写入对应 `article_file`。
> 3. 运行 `python3 main.py build --work-dir work/weekly` 生成 `YYYY年第W周-AI长文周刊.epub` 等归档、更新 `processed_videos.json`，并自动尝试上传微信读书（若登录过期/失败会自动降级跳过并提示，不要阻塞，继续下一步）。
> 4. 运行 `python3 scripts/sync_state.py`，将 `newsletters/` 与 `processed_videos.json` 提交并推送到 GitHub（直推失败时自动推分支并尝试开 PR）。
> 5. 汇报本周篇目清单、EPUB 仓库路径、GitHub 推送/PR 结果，以及微信读书上传结果（如已降级或提示登录可能过期请重点提醒）。
