import argparse
import csv
import subprocess
from datetime import datetime
from pathlib import Path


def get_git_commits(repo: Path, days: int) -> list[str]:
    cmd = [
        "git",
        "-C",
        str(repo),
        "log",
        f"--since={days} days ago",
        "--pretty=format:%h|%ad|%an|%s",
        "--date=short",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return [line for line in result.stdout.strip().splitlines() if line]


def load_csv_tasks(csv_path: Path | None) -> list[dict[str, str]]:
    if csv_path is None or not csv_path.exists():
        return []
    with csv_path.open(mode="r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return [row for row in reader if any(v.strip() for v in row.values() if v)]


def build_report(lines: list[str], csv_tasks: list[dict[str, str]], days: int) -> str:
    groups = {"Features": [], "Fixes": [], "Other": []}

    for line in lines:
        commit_hash, date_str, author, msg = line.split("|", 3)
        entry = f"- [git] {commit_hash} {msg} (*{author}*, {date_str})"
        lower = msg.lower()
        if lower.startswith(("feat", "add")):
            groups["Features"].append(entry)
        elif lower.startswith(("fix", "bug")):
            groups["Fixes"].append(entry)
        else:
            groups["Other"].append(entry)

    for task in csv_tasks:
        title = (task.get("title") or "").strip()
        if not title:
            continue
        category = (task.get("category") or "Other").strip().capitalize()
        if category not in groups:
            category = "Other"
        owner = (task.get("owner") or "team").strip()
        date_str = (task.get("date") or "n/a").strip()
        status = (task.get("status") or "done").strip()
        entry = f"- [csv] {title} — *{status}* (*{owner}*, {date_str})"
        groups[category].append(entry)

    week_label = datetime.now().strftime("%Y-W%U")
    out = [f"# Weekly Report ({week_label}, last {days} days)", ""]
    for section, entries in groups.items():
        out.append(f"## {section}")
        out.extend(entries if entries else ["- No entries."])
        out.append("")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate weekly git + CSV changelog.")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--csv", type=Path, default=Path("tasks.csv"))
    parser.add_argument("-o", "--output", type=Path, default=Path("reports/weekly.md"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    commits = get_git_commits(args.repo, args.days)
    csv_tasks = load_csv_tasks(args.csv)
    report = build_report(commits, csv_tasks, args.days)

    if args.dry_run:
        print(report)
        return

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"Saved to {args.output}")


if __name__ == "__main__":
    main()