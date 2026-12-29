#!/usr/bin/env python3
"""
Generate Antigravity Scheduled Automation config (sidecar.json) for youtube-to-ebook.
Works cross-platform on both local macOS and cloud Linux Antigravity Remote hosts.

Note: Never modifies ~/.gemini/config/config.json. New automations always start DISABLED
until the user explicitly enables them in the Automations dashboard or card.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

SIDECAR_ID = "youtube-to-ebook"
DISPLAY_NAME = "YouTube to Ebook Weekly"
DEFAULT_CRON = "CRON_TZ=Asia/Shanghai 0 16 * * 0"


def build_prompt(repo_dir, python_bin, gdrive_folder="YouTube-to-Ebook"):
    return (
        f"请在仓库 {repo_dir} 中执行每周 YouTube to Ebook 自动化流程（零 AI Key 模式）：\n"
        f"1. 如果工作区干净且存在 Git 远程，先执行 `git pull --ff-only` 拉取最新代码和 channels.txt（拉取失败则继续使用本地版本并说明）。\n"
        f"2. 运行 `{python_bin} main.py fetch --days 7 --max-per-channel 3 --work-dir work/weekly` 抓取过去 7 天内未处理的长视频与字幕。\n"
        f"   - 若 `work/weekly/manifest.json` 中 `video_count` 为 0，直接汇报“本周无新视频”并结束。\n"
        f"3. 阅读 `{repo_dir}/prompts/article_prompt.md`，逐条读取 `work/weekly/manifest.json` 中每条视频的标题、频道、发布时间、简介与对应字幕文件，"
        f"按照写作规范写出独立、详实、可读性极佳的中文杂志长文，分别写入对应的 `article_file`（即 `work/weekly/articles/<video_id>.md`）。\n"
        f"4. 运行 `{python_bin} main.py build --work-dir work/weekly`，生成中文优化排版 EPUB、HTML 与 Markdown 归档，并自动更新 `processed_videos.json`。\n"
        f"5. 使用 `gdrive` CLI 将生成的 `.epub` 上传到 Google Drive 的 `{gdrive_folder}` 目录（先 `gdrive readonly search --name-exact \"{gdrive_folder}\"`，"
        f"不存在则 `gdrive mutate mkdir \"{gdrive_folder}\"`，再 `gdrive mutate upload <epub_path> --parent <folder_id>`）。\n"
        f"6. 微信读书尽力而为上传：若云端为无头环境、无浏览器工具或未登录/需要扫码，则直接优雅跳过并在最终汇报中提醒用户，绝不视为报错或阻塞主流程。\n"
        f"7. 如果 `processed_videos.json` 有变更，且当前云端环境已配置 Git 身份与远程推送权限，仅暂存并提交 `processed_videos.json`（严禁提交 `.env`、`work/` 或 `newsletters/`）并尝试 `git push`；若无推送权限或未配置身份则跳过并提示。\n"
        f"8. 汇报本周篇目清单、EPUB 本地路径、Google Drive 上传结果与微信读书状态。"
    )


def build_sidecar_config(repo_dir, python_bin, cron, gdrive_folder, model="pro", gdrive_verified=False):
    repo_uri = repo_dir.as_uri()
    access_grants = [
        "command(git pull)",
        "command(git status)",
        "command(git add processed_videos.json)",
        "command(git commit)",
        "command(git push)",
        f"command({python_bin} main.py fetch)",
        f"command({python_bin} main.py build)",
        f"command({python_bin} main.py status)",
        "command(gdrive readonly search)",
        "command(gdrive readonly url)",
        "command(gdrive mutate mkdir)",
        "command(gdrive mutate upload)",
    ]
    if python_bin != "python3":
        access_grants.extend([
            "command(python3 main.py fetch)",
            "command(python3 main.py build)",
        ])
    if gdrive_verified and "command(gdrive readonly url)" not in access_grants:
        access_grants.append("command(gdrive readonly url)")

    return {
        "builtin": "schedule",
        "args": [
            cron,
            "agentapi",
            "new-conversation",
            f"--model={model}",
            "--",
            build_prompt(repo_dir, python_bin, gdrive_folder),
        ],
        "restart_policy": "always",
        "display_name": DISPLAY_NAME,
        "description": (
            f"每周日 16:00（Asia/Shanghai，美国低峰期）自动拉取最新代码与 channels.txt，"
            f"抓取过去 7 天长视频与字幕，用账号 AI 套餐写中文深度长文、打包 EPUB 并上传 Google Drive（微信读书尽力上传）。"
        ),
        "agent_permissions": {
            "workspace_uris": [repo_uri],
            "access_grants": access_grants,
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Create Antigravity sidecar.json for YouTube to Ebook")
    parser.add_argument(
        "--output",
        default=str(Path.home() / ".gemini" / "config" / "sidecars" / SIDECAR_ID / "sidecar.json"),
        help="Target path for sidecar.json",
    )
    parser.add_argument("--cron", default=DEFAULT_CRON, help=f"Cron expression (default: {DEFAULT_CRON})")
    parser.add_argument("--model", default="pro", help="Agent model tier (default: pro)")
    parser.add_argument("--gdrive-folder", default=os.getenv("GDRIVE_FOLDER_NAME", "YouTube-to-Ebook"))
    parser.add_argument("--gdrive-verified", action="store_true")
    args = parser.parse_args()

    repo_dir = Path(__file__).resolve().parent.parent
    python_bin = shutil.which("python3") or sys.executable
    config = build_sidecar_config(
        repo_dir=repo_dir,
        python_bin=python_bin,
        cron=args.cron,
        gdrive_folder=args.gdrive_folder,
        model=args.model,
        gdrive_verified=args.gdrive_verified,
    )

    out_path = Path(args.output).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote automation config (DISABLED by default): {out_path}")
    print(f"Repo:   {repo_dir}")
    print(f"Python: {python_bin}")
    print(f"Cron:   {args.cron}")


if __name__ == "__main__":
    main()
