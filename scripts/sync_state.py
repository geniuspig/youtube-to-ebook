#!/usr/bin/env python3
"""
Publish weekly ebook archives (newsletters/) and processed_videos.json to GitHub.
Only stages SYNC_PATHS (never .env, work/, or logs/).

If direct push to main is blocked (e.g. branch protection / unattended sandbox),
automatically falls back to pushing an issue/YYYY-MM-DD-<sha> branch and opening
a pull request when the `gh` CLI is available.
"""

import argparse
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
SYNC_PATHS = ["processed_videos.json", "newsletters"]


def run_git(*args, check=False):
    return subprocess.run(
        ["git", *args],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
        check=check,
    )


def ensure_git_identity():
    name = run_git("config", "user.name").stdout.strip()
    email = run_git("config", "user.email").stdout.strip()
    if not name:
        run_git("config", "user.name", "YouTube to Ebook Bot")
    if not email:
        run_git("config", "user.email", "youtube-to-ebook@users.noreply.github.com")


def main():
    parser = argparse.ArgumentParser(description="Publish newsletters/ and processed_videos.json to GitHub")
    parser.add_argument("--dry-run", action="store_true", help="Inspect pending changes without committing or pushing")
    args = parser.parse_args()

    existing_paths = [p for p in SYNC_PATHS if (REPO_DIR / p).exists()]
    if not existing_paths:
        print("ℹ No processed_videos.json or newsletters/ found — nothing to publish.")
        return 0

    status = run_git("status", "--porcelain", "--", *existing_paths)
    if status.returncode != 0:
        print(f"✗ git status failed: {status.stderr.strip()}", file=sys.stderr)
        return 1

    if not status.stdout.strip():
        print("✓ newsletters/ and processed_videos.json are unchanged — nothing to publish.")
        return 0

    if args.dry_run:
        print(f"[dry-run] Pending changes to publish:\n{status.stdout.strip()}")
        return 0

    ensure_git_identity()
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    add_res = run_git("add", "--", *existing_paths)
    if add_res.returncode != 0:
        print(f"✗ git add failed: {add_res.stderr.strip()}", file=sys.stderr)
        return 1

    msg = f"chore: publish weekly ebook & update state ({date_str})"
    commit_res = run_git("commit", "-m", msg)
    if commit_res.returncode != 0:
        print(f"✗ git commit failed: {(commit_res.stderr or commit_res.stdout).strip()}", file=sys.stderr)
        return 1

    short_sha = run_git("rev-parse", "--short", "HEAD").stdout.strip() or "issue"
    print(f"✓ Committed {', '.join(existing_paths)} ({short_sha}).")

    push_res = run_git("push", "origin", "HEAD:main")
    if push_res.returncode == 0:
        print(f"✓ Published weekly ebook & state directly to origin/main ({short_sha}).")
        return 0

    print(f"⚠ Direct push to main failed: {(push_res.stderr or push_res.stdout).strip()[:200]}")
    branch = f"issue/{date_str}-{short_sha}"
    branch_res = run_git("push", "origin", f"HEAD:refs/heads/{branch}")
    if branch_res.returncode != 0:
        print(
            f"⚠ Fallback branch push failed: {(branch_res.stderr or branch_res.stdout).strip()[:200]}\n"
            "  Changes remain committed locally in this sandbox; push manually or check GitHub credentials."
        )
        return 1

    print(f"✓ Pushed fallback branch: {branch}")
    if shutil.which("gh"):
        pr_res = subprocess.run(
            [
                "gh", "pr", "create",
                "--base", "main",
                "--head", branch,
                "--title", msg,
                "--body", "Automated weekly EPUB publication and `processed_videos.json` state sync.",
            ],
            cwd=REPO_DIR,
            capture_output=True,
            text=True,
        )
        if pr_res.returncode == 0:
            print(f"✓ Opened PR: {pr_res.stdout.strip()}")
        else:
            print(f"⚠ Could not open PR automatically: {(pr_res.stderr or pr_res.stdout).strip()[:200]}")
    else:
        print("ℹ `gh` CLI not found; please merge the pushed issue branch into main.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
