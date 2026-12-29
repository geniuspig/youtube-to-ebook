#!/usr/bin/env python3
"""
Safely commit and push processed_videos.json back to GitHub from Antigravity Cloud.
Only touches processed_videos.json (never .env, work/, or newsletters/).

If direct push to main is blocked (e.g. branch protection / unattended sandbox),
automatically falls back to pushing a state/YYYY-MM-DD-<sha> branch and opening
a pull request when the `gh` CLI is available.
"""

import argparse
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = "processed_videos.json"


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
    parser = argparse.ArgumentParser(description="Sync processed_videos.json to GitHub")
    parser.add_argument("--dry-run", action="store_true", help="Inspect state without committing or pushing")
    args = parser.parse_args()

    state_path = REPO_DIR / STATE_FILE
    if not state_path.exists():
        print(f"ℹ {STATE_FILE} does not exist yet — nothing to sync.")
        return 0

    status = run_git("status", "--porcelain", STATE_FILE)
    if status.returncode != 0:
        print(f"✗ git status failed: {status.stderr.strip()}", file=sys.stderr)
        return 1

    if not status.stdout.strip():
        print(f"✓ {STATE_FILE} is unchanged — nothing to sync.")
        return 0

    if args.dry_run:
        print(f"[dry-run] {STATE_FILE} has pending changes:\n{status.stdout.strip()}")
        return 0

    ensure_git_identity()
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    add_res = run_git("add", "--", STATE_FILE)
    if add_res.returncode != 0:
        print(f"✗ git add failed: {add_res.stderr.strip()}", file=sys.stderr)
        return 1

    msg = f"chore: update {STATE_FILE} ({date_str})"
    commit_res = run_git("commit", "-m", msg)
    if commit_res.returncode != 0:
        print(f"✗ git commit failed: {(commit_res.stderr or commit_res.stdout).strip()}", file=sys.stderr)
        return 1

    short_sha = run_git("rev-parse", "--short", "HEAD").stdout.strip() or "state"
    print(f"✓ Committed {STATE_FILE} ({short_sha}).")

    push_res = run_git("push", "origin", "HEAD:main")
    if push_res.returncode == 0:
        print(f"✓ Pushed {STATE_FILE} directly to origin/main.")
        return 0

    print(f"⚠ Direct push to main failed: {(push_res.stderr or push_res.stdout).strip()[:200]}")
    branch = f"state/{date_str}-{short_sha}"
    branch_res = run_git("push", "origin", f"HEAD:refs/heads/{branch}")
    if branch_res.returncode != 0:
        print(
            f"⚠ Fallback branch push failed: {(branch_res.stderr or branch_res.stdout).strip()[:200]}\n"
            "  State remains committed locally in this sandbox; push manually or check GitHub credentials."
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
                "--body", f"Automated sync of `{STATE_FILE}` after weekly EPUB build.",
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
        print("ℹ `gh` CLI not found; please merge the pushed state branch into main.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
