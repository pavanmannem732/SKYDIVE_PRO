"""Read-only Microsoft Teams CLI for listing groups and generating 10-line project briefs."""

from __future__ import annotations

import argparse
import os
from typing import Callable, List, Optional, Sequence

from dotenv import load_dotenv

from skydive.teams_reader import (
    ALLOWED_GRAPH_SCOPES,
    DEFAULT_MAX_GROUPS_PER_RUN,
    DEFAULT_READ_WINDOW_DAYS,
    ExtractionReport,
    ReadOnlyTeamsGraphClient,
    TeamsGroup,
    extract_requirements_from_messages,
)


def format_ten_line_brief(topic: str, report: ExtractionReport) -> List[str]:
    """Format an ExtractionReport into at most 10 concise lines with source IDs."""
    lines: List[str] = [
        f"Project Brief: {topic} (groups: {', '.join(report.groups_read) or 'none'})",
        f"Summary: {len(report.requirements)} requirements, {len(report.conflicts)} conflicts, "
        f"{len(report.injection_warnings)} ignored injections.",
    ]
    for req in report.requirements[:6]:
        lines.append(
            f"- [{req.requirement_id} | {req.status} | msg:{req.source_message_id}] {req.requirement_text}"
        )
    if report.conflicts:
        c = report.conflicts[0]
        lines.append(f"- Conflict ({c.topic}): {' vs '.join(c.requirement_ids)}")
    while len(lines) < 10:
        lines.append("- (No additional requirements in selected window.)")
    return lines[:10]


def run_teams_brief(
    client: ReadOnlyTeamsGraphClient,
    query: str = "certiva",
    days: int = DEFAULT_READ_WINDOW_DAYS,
    max_groups: int = DEFAULT_MAX_GROUPS_PER_RUN,
    select_fn: Optional[Callable[[List[TeamsGroup]], List[TeamsGroup]]] = None,
) -> List[str]:
    """List matching Teams groups, confirm selection, extract requirements, and return 10-line brief."""
    all_groups = client.list_teams_and_chats()
    q = query.strip().lower()
    matching = [g for g in all_groups if q in g.name.lower() or q in g.team_name.lower()] if q else all_groups

    if not matching:
        return [f"No Teams channels or group chats matched {query!r}."]

    if select_fn is not None:
        selected = select_fn(matching)
    else:
        print(f"\nMatching Teams channels/chats for {query!r}:")
        for idx, g in enumerate(matching, start=1):
            prefix = f"{g.team_name} / " if g.team_name else ""
            print(f"  [{idx}] {prefix}{g.name} ({g.kind})")
        raw = input("Enter numbers to read (comma-separated, max 5): ").strip()
        indices = [int(x.strip()) - 1 for x in raw.split(",") if x.strip().isdigit()]
        selected = [matching[i] for i in indices if 0 <= i < len(matching)]

    if not selected:
        return ["No groups selected; nothing read."]

    selected = selected[:max_groups]
    messages_by_group = {
        grp.name: client.read_group_messages(grp, days=days) for grp in selected
    }
    report = extract_requirements_from_messages(
        selected_groups=selected,
        messages_by_group=messages_by_group,
        max_groups=max_groups,
    )
    return format_ten_line_brief(query or "Teams", report)


def main(argv: Optional[Sequence[str]] = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="SkyDive Read-Only Teams Project Brief")
    parser.add_argument("--query", default="certiva", help="Filter teams/chats by name")
    parser.add_argument("--days", type=int, default=DEFAULT_READ_WINDOW_DAYS, help="Read window (1-30 days)")
    args = parser.parse_args(argv)

    token = os.environ.get("GRAPH_ACCESS_TOKEN", "").strip()
    if not token:
        print(
            "Error: GRAPH_ACCESS_TOKEN is not set.\n"
            f"Obtain a delegated read-only Microsoft Graph token with scopes: {', '.join(ALLOWED_GRAPH_SCOPES)}\n"
            "Set GRAPH_ACCESS_TOKEN in .env and re-run (screen-reading Teams is disabled on work accounts)."
        )
        return 1

    client = ReadOnlyTeamsGraphClient(access_token=token, scopes=ALLOWED_GRAPH_SCOPES, is_work_account=True)
    brief = run_teams_brief(client, query=args.query, days=args.days)
    print("\n" + "\n".join(brief))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

