import argparse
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


def build_report(lines: list[str], days: int) -> str:
    groups = {"Features": [], "Fixes": [], "Other": []}
    for line in lines:
        commit_hash, date_str, author, msg = line.split("|", 3)
        entry = f"- {commit_hash} {msg} (*{author}*, {date_str})"
        lower = msg.lower()
        if lower.startswith(("feat", "add")):
            groups["Features"].append(entry)
        elif lower.startswith(("fix", "bug")):
            groups["Fixes"].append(entry)
        else:
            groups["Other"].append(entry)

    week_label = datetime.now().strftime("%Y-W%U")
    out = [f"# Weekly Report ({week_label}, last {days} days)", ""]
    for section, entries in groups.items():
        out.append(f"## {section}")
        out.extend(entries if entries else ["- No entries."])
        out.append("")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate weekly git changelog.")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("-o", "--output", type=Path, default=Path("reports/weekly.md"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    commits = get_git_commits(args.repo, args.days)
    report = build_report(commits, args.days)

    if args.dry_run:
        print(report)
        return

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"Saved to {args.output}")


if __name__ == "__main__":
    main()