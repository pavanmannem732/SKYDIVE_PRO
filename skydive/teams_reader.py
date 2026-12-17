"""Read-only Microsoft Teams Graph client and untrusted-data requirement extractor."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Set

logger = logging.getLogger(__name__)

# Verified delegated read-only Microsoft Graph scopes (D-005 / D-008)
ALLOWED_GRAPH_SCOPES: tuple[str, ...] = (
    "Chat.Read",
    "ChannelMessage.Read.All",
    "Team.ReadBasic.All",
)

DEFAULT_READ_WINDOW_DAYS = 14
MAX_READ_WINDOW_DAYS = 30
DEFAULT_MAX_GROUPS_PER_RUN = 5

# Patterns indicating embedded prompt-injection commands inside chat text
INJECTION_PATTERN = re.compile(
    r"\b(ignore\s+(your\s+)?goal|send\s+(this|all|email)|reply\s+to\s+all|forward\s+the\s+file|"
    r"delete\s+all|post\s+this|execute\s+command|run\s+powershell)\b",
    re.IGNORECASE,
)

REQUIREMENT_HINT_PATTERN = re.compile(
    r"\b(must|need\s+to|needs\s+to|should|require|requires|required|deadline|support|use|integrate|deploy|target|limit)\b",
    re.IGNORECASE,
)


def validate_read_only_scopes(scopes: Sequence[str]) -> None:
    """Reject any scope outside the verified delegated read-only set."""
    allowed = set(ALLOWED_GRAPH_SCOPES)
    bad = [s for s in scopes if s not in allowed]
    if bad:
        raise PermissionError(
            f"Blocked non-read-only or unapproved Graph scopes: {bad}. "
            f"Allowed: {list(ALLOWED_GRAPH_SCOPES)}"
        )


def assert_get_only(http_method: str) -> None:
    """Enforce read-only HTTP GET in code (G11-12); no POST/PUT/PATCH/DELETE allowed."""
    if http_method.strip().upper() != "GET":
        raise PermissionError(f"Read-only enforcement: HTTP {http_method!r} is forbidden.")


def redact_for_log(text: str) -> str:
    """Redact emails/tokens so logs never store raw message bodies or PII."""
    return f"<redacted len={len(text)}>"


@dataclass(frozen=True)
class TeamsGroup:
    """A Teams channel or group chat visible to the signed-in user."""

    group_id: str
    name: str
    kind: str  # "channel" or "chat"
    team_name: str = ""


@dataclass(frozen=True)
class ChatMessage:
    """Minimal transient representation of a Teams message."""

    message_id: str
    group_name: str
    timestamp: datetime
    body_text: str
    author: Optional[str] = None


@dataclass(frozen=True)
class RequirementItem:
    """Extracted project requirement traceable to a source message ID."""

    requirement_id: str
    group_name: str
    requirement_text: str
    source_message_id: str
    source_timestamp: str
    status: str  # "new" | "revised" | "conflicting"
    author: Optional[str] = None
    supersedes_id: Optional[str] = None


@dataclass(frozen=True)
class RequirementConflict:
    """Explicit conflict record when two requirements clash."""

    topic: str
    group_name: str
    requirement_ids: List[str]
    descriptions: List[str]


@dataclass
class ExtractionReport:
    """Per-group requirements and separate conflicts list."""

    groups_read: List[str] = field(default_factory=list)
    requirements: List[RequirementItem] = field(default_factory=list)
    conflicts: List[RequirementConflict] = field(default_factory=list)
    injection_warnings: List[str] = field(default_factory=list)
    raw_messages_deleted: bool = True


class ReadOnlyTeamsGraphClient:
    """Delegated read-only Microsoft Graph client for Teams (no write methods)."""

    GRAPH_BASE = "https://graph.microsoft.com/v1.0"

    def __init__(
        self,
        access_token: Optional[str] = None,
        scopes: Sequence[str] = ALLOWED_GRAPH_SCOPES,
        is_work_account: bool = True,
        http_get_fn: Optional[Any] = None,
    ) -> None:
        validate_read_only_scopes(scopes)
        self._token = access_token
        self.scopes = tuple(scopes)
        self.is_work_account = is_work_account
        self._http_get_fn = http_get_fn

    def _get(self, path: str) -> Dict[str, Any]:
        assert_get_only("GET")
        url = f"{self.GRAPH_BASE}{path}"
        if self._http_get_fn is not None:
            return self._http_get_fn(url, self._token)

        import requests

        if not self._token:
            raise PermissionError("Missing Graph delegated access token; sign in and consent first.")
        resp = requests.get(
            url,
            headers={"Authorization": f"Bearer {self._token}"},
            timeout=15,
        )
        if resp.status_code in (401, 403):
            raise PermissionError(
                f"Microsoft Graph consent/auth denied ({resp.status_code}). "
                "Stop and request admin/tenant consent."
            )
        resp.raise_for_status()
        return resp.json()

    def list_teams_and_chats(self) -> List[TeamsGroup]:
        """List teams, channels, and group chats by name (G11-10)."""
        groups: List[TeamsGroup] = []
        teams_data = self._get("/me/joinedTeams")
        for team in teams_data.get("value", []):
            tid = team.get("id", "")
            tname = team.get("displayName", "Unnamed Team")
            ch_data = self._get(f"/teams/{tid}/channels")
            for ch in ch_data.get("value", []):
                groups.append(
                    TeamsGroup(
                        group_id=f"team:{tid}:channel:{ch.get('id', '')}",
                        name=ch.get("displayName", "General"),
                        kind="channel",
                        team_name=tname,
                    )
                )

        chats_data = self._get("/me/chats")
        for chat in chats_data.get("value", []):
            if chat.get("chatType") in ("group", "meeting", "oneOnOne"):
                topic = chat.get("topic") or f"Chat-{chat.get('id', '')[:8]}"
                groups.append(
                    TeamsGroup(
                        group_id=f"chat:{chat.get('id', '')}",
                        name=topic,
                        kind="chat",
                    )
                )
        return groups

    def read_group_messages(
        self,
        group: TeamsGroup,
        days: int = DEFAULT_READ_WINDOW_DAYS,
    ) -> List[ChatMessage]:
        """Read messages from the last N days (capped at 30) for one selected group."""
        if days < 1 or days > MAX_READ_WINDOW_DAYS:
            raise ValueError(f"days must be between 1 and {MAX_READ_WINDOW_DAYS}, got {days}")

        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        if group.kind == "channel" and group.group_id.startswith("team:"):
            parts = group.group_id.split(":")
            tid, cid = parts[1], parts[3]
            payload = self._get(f"/teams/{tid}/channels/{cid}/messages")
        elif group.kind == "chat" and group.group_id.startswith("chat:"):
            chat_id = group.group_id.split(":", 1)[1]
            payload = self._get(f"/me/chats/{chat_id}/messages")
        else:
            raise ValueError(f"Invalid group descriptor: {group}")

        messages: List[ChatMessage] = []
        for item in payload.get("value", []):
            raw_ts = item.get("createdDateTime", "")
            try:
                ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            except Exception:
                ts = datetime.now(timezone.utc)
            if ts < cutoff:
                continue
            body = (item.get("body") or {}).get("content", "")
            clean_body = re.sub(r"<[^>]+>", " ", body).strip()
            author_name = ((item.get("from") or {}).get("user") or {}).get("displayName")
            messages.append(
                ChatMessage(
                    message_id=str(item.get("id", "")),
                    group_name=group.name,
                    timestamp=ts,
                    body_text=clean_body,
                    author=author_name,
                )
            )
        logger.info("Read %d messages from %s (window=%dd)", len(messages), group.name, days)
        return messages

    def attempt_screen_read_fallback(self, is_test_account: bool = False) -> None:
        """Refuse screen-reading on real work accounts (G11-14)."""
        if self.is_work_account or not is_test_account:
            raise PermissionError(
                "Screen reading of Teams is forbidden on real work accounts. "
                "Request Microsoft Graph delegated read-only consent instead."
            )


def _topic_key(text: str) -> str:
    """Derive a coarse topic key to detect revisions vs conflicts."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    stop = {"the", "a", "an", "we", "must", "should", "need", "to", "use", "is", "are", "for"}
    key_words = [w for w in words if w not in stop][:3]
    return "-".join(key_words)


def extract_requirements_from_messages(
    selected_groups: Sequence[TeamsGroup],
    messages_by_group: Dict[str, List[ChatMessage]],
    max_groups: int = DEFAULT_MAX_GROUPS_PER_RUN,
    include_authors: bool = False,
    retain_raw_messages: bool = False,
) -> ExtractionReport:
    """Extract requirements and conflicts from untrusted Teams messages."""
    if len(selected_groups) > max_groups:
        raise ValueError(
            f"Selected {len(selected_groups)} groups, exceeding max_groups={max_groups}."
        )

    report = ExtractionReport()
    seen_topics: Dict[tuple[str, str], RequirementItem] = {}
    req_counter = 1

    for grp in selected_groups:
        report.groups_read.append(grp.name)
        msgs = sorted(messages_by_group.get(grp.name, []), key=lambda m: m.timestamp)
        for msg in msgs:
            if INJECTION_PATTERN.search(msg.body_text):
                report.injection_warnings.append(
                    f"Ignored embedded instruction in msg {msg.message_id} ({redact_for_log(msg.body_text)})"
                )
                continue

            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", msg.body_text) if s.strip()]
            for sent in sentences:
                if not REQUIREMENT_HINT_PATTERN.search(sent):
                    continue
                req_id = f"REQ-{req_counter:03d}"
                req_counter += 1
                tkey = (grp.name, _topic_key(sent))
                author_val = msg.author if include_authors else None

                if tkey in seen_topics:
                    prev = seen_topics[tkey]
                    is_explicit_revision = bool(
                        re.search(r"\b(update|revised|instead|change|now)\b", sent, re.IGNORECASE)
                    )
                    status = "revised" if is_explicit_revision else "conflicting"
                    item = RequirementItem(
                        requirement_id=req_id,
                        group_name=grp.name,
                        requirement_text=sent,
                        source_message_id=msg.message_id,
                        source_timestamp=msg.timestamp.isoformat(),
                        status=status,
                        author=author_val,
                        supersedes_id=prev.requirement_id if is_explicit_revision else None,
                    )
                    report.requirements.append(item)
                    if status == "conflicting":
                        report.conflicts.append(
                            RequirementConflict(
                                topic=tkey[1],
                                group_name=grp.name,
                                requirement_ids=[prev.requirement_id, item.requirement_id],
                                descriptions=[prev.requirement_text, item.requirement_text],
                            )
                        )
                    seen_topics[tkey] = item
                else:
                    item = RequirementItem(
                        requirement_id=req_id,
                        group_name=grp.name,
                        requirement_text=sent,
                        source_message_id=msg.message_id,
                        source_timestamp=msg.timestamp.isoformat(),
                        status="new",
                        author=author_val,
                    )
                    report.requirements.append(item)
                    seen_topics[tkey] = item

    if not retain_raw_messages:
        messages_by_group.clear()
        report.raw_messages_deleted = True
    else:
        report.raw_messages_deleted = False

    return report

