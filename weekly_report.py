#!/usr/bin/env python3
"""Generate a recurring weekly report & changelog from Git history."""

from future import annotations

import argparse
import datetime as dt
import json
import os
import re
import smtplib
import subprocess
import urllib.request
from collections import defaultdict
from email.message import EmailMessage
from pathlib import Path

CATEGORY_MAP = {
    "feat": "Features",
    "fix": "Fixes",
    "perf": "Performance",
    "refactor": "Refactors",
    "docs": "Documentation",
    "test": "Tests",
    "chore": "Chores",
    "ci": "CI/CD",
}

CONVENTIONAL_RE = re.compile(
    r"^(?P<type>[a-z]+)(?:\((?P<scope>[^)]+)\))?(?P<breaking>!)?:\s*(?P<desc>.+)$"
)


def run_git(repo: Path, args: list[str]) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def get_commits(repo: Path, since_iso: str, until_iso: str) -> list[dict]:
    sep = "\x1f"
    rec_sep = "\x1e"
    fmt = f"%h{sep}%an{sep}%ad{sep}%s{rec_sep}"
    raw = run_git(
        repo,
        [
            "log",
            f"--since={since_iso}",
            f"--until={until_iso}",
            "--date=short",
            f"--pretty=format:{fmt}",
            "--no-merges",
        ],
    )
    commits = []
    for entry in raw.split(rec_sep):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split(sep)
        if len(parts) < 4:
            continue
        sha, author, date, subject = parts[0], parts[1], parts[2], parts[3]
        match = CONVENTIONAL_RE.match(subject.strip())
        if match:
            ctype = match.group("type")
            scope = match.group("scope")
            breaking = bool(match.group("breaking"))
            desc = match.group("desc").strip()
        else:
            ctype, scope, breaking, desc = "other", None, False, subject.strip()

        commits.append(
            {
                "sha": sha,
                "author": author,
                "date": date,
                "type": ctype,
                "scope": scope,
                "breaking": breaking,
                "desc": desc,
            }
        )
    return commits


def render_markdown(
    project_name: str,
    start_date: dt.date,
    end_date: dt.date,
    commits: list[dict],
) -> str:
    grouped: dict[str, list[dict]] = defaultdict(list)
    breaking_items: list[dict] = []
    authors: dict[str, int] = defaultdict(int)

    for c in commits:
        section = CATEGORY_MAP.get(c["type"], "Other Changes")
        grouped[section].append(c)
        authors[c["author"]] += 1
        if c["breaking"]:
            breaking_items.append(c)

    iso_year, iso_week, _ = end_date.isocalendar()
    lines = [
        f"# Weekly Report & Changelog — {project_name}",
        f"Period: {start_date.isoformat()} to {end_date.isoformat()} (ISO Week {iso_year}-W{iso_week:02d})",
        "",
        "## Summary",
        f"- Total commits: {len(commits)}",
        f"- Contributors: {len(authors)}",
        f"- Breaking changes: {len(breaking_items)}",
        "",
    ]

    if breaking_items:
        lines.append("## Breaking Changes")
        for c in breaking_items:
            scope = f"{c['scope']}: " if c["scope"] else ""
            lines.append(f"- {scope}{c['desc']} ({c['sha']})")
        lines.append("")

    ordered_sections = list(CATEGORY_MAP.values()) + ["Other Changes"]
    lines.append("## Changelog")
    has_changelog = False
    for section in ordered_sections:
        items = grouped.get(section)
        if not items:
            continue
        has_changelog = True
        lines.append(f"### {section}")
        for c in items:
            scope = f"{c['scope']}: " if c["scope"] else ""
            lines.append(f"- {scope}{c['desc']} — *{c['author']}* ({c['sha']})")
        lines.append("")

    if not has_changelog:
        lines.append("_No commits recorded in this period._\n")
[12/29/2026 8:50 PM] Abla: if authors:
        lines.append("## Contributors")
        for author, count in sorted(authors.items(), key=lambda x: (-x[1], x[0])):
            noun = "commit" if count == 1 else "commits"
            lines.append(f"- {author}: {count} {noun}")
        lines.append("")

    return "\n".join(lines)


def send_slack_webhook(webhook_url: str, markdown: str, report_path: Path) -> None:
    max_chars = 3500
    body = markdown if len(markdown) <= max_chars else markdown[:max_chars] + "\n…(truncated)"
    payload = {
        "text": f"Weekly report saved to {report_path.name}",
        "blocks": [
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": body},
            }
        ],
    }
    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        if resp.status < 200 or resp.status >= 300:
            raise RuntimeError(f"Slack webhook returned HTTP {resp.status}")


def send_email_report(
    subject: str,
    markdown: str,
    report_path: Path,
    to_addrs: list[str],
) -> None:
    host = os.environ.get("SMTP_HOST")
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    sender = os.environ.get("SMTP_FROM") or user

    if not host or not sender or not to_addrs:
        raise ValueError("Email requires SMTP_HOST, SMTP_FROM (or SMTP_USER), and --email-to.")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(to_addrs)
    msg.set_content(markdown)
    msg.add_attachment(
        markdown.encode("utf-8"),
        maintype="text",
        subtype="markdown",
        filename=report_path.name,
    )

    with smtplib.SMTP(host, port, timeout=20) as smtp:
        smtp.ehlo()
        smtp.starttls()
        if user and password:
            smtp.login(user, password)
        smtp.send_message(msg)


def main() -> None:
    parser = argparse.ArgumentParser(description=doc)
    parser.add_argument("--repo", type=Path, default=Path("."), help="Path to git repo")
    parser.add_argument("--days", type=int, default=7, help="Lookback window in days")
    parser.add_argument("--out-dir", type=Path, default=Path("reports"), help="Output folder")
    parser.add_argument("--name", type=str, default=None, help="Project display name")
    parser.add_argument(
        "--slack-webhook",
        type=str,
        default=os.environ.get("SLACK_WEBHOOK_URL"),
        help="Slack incoming webhook URL (or set SLACK_WEBHOOK_URL)",
    )
    parser.add_argument(
        "--email-to",
        nargs="+",
        default=[a.strip() for a in os.environ.get("REPORT_EMAIL_TO", "").split(",") if a.strip()],
        help="Recipient email address(es) (or set REPORT_EMAIL_TO)",
    )
    args = parser.parse_args()

    repo = args.repo.resolve()
    project_name = args.name or repo.name
    now = dt.datetime.now().astimezone()
    end_date = now.date()
    start_date = (now - dt.timedelta(days=args.days)).date()

    commits = get_commits(
        repo=repo,
        since_iso=f"{start_date.isoformat()}T00:00:00",
        until_iso=now.isoformat(),
    )

    markdown = render_markdown(project_name, start_date, end_date, commits)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_file = args.out_dir / f"weekly-report-{end_date.isoformat()}.md"
    out_file.write_text(markdown, encoding="utf-8")
    print(f"Wrote {out_file} ({len(commits)} commits)")

    if args.slack_webhook:
        send_slack_webhook(args.slack_webhook, markdown, out_file)
        print("Sent report to Slack webhook")

    if args.email_to:
        subject = f"Weekly Report — {project_name} ({end_date.isoformat()})"
        send_email_report(subject, markdown, out_file, args.email_to)
        print(f"Sent report email to {', '.join(args.email_to)}")


if __name__ == "__main__":
    main()