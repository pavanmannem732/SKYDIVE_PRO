"""App allowlist, privacy exclusions, and sensitive-action guardrails."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional, Set

from skydive.uia_grounding import UIElement

ALLOWED_PROCESSES: Set[str] = {
    "notepad.exe",
    "explorer.exe",
    "systemsettings.exe",
    "applicationframehost.exe",  # Hosts Windows Settings UWP frame
}

EXCLUDED_PRIVACY_PROCESSES: Set[str] = {
    "keepass.exe",
    "1password.exe",
    "bitwarden.exe",
    "lastpass.exe",
    "dashlane.exe",
}

SENSITIVE_UI_KEYWORDS = re.compile(
    r"\b(delete|remove|erase|format|save\s+as|overwrite|send|submit|pay|checkout|purchase|restart|shut\s*down|sign\s*out)\b",
    re.IGNORECASE,
)

SENSITIVE_HOTKEYS = {
    ("ctrl", "shift", "s"),
    ("alt", "f4"),
    ("shift", "delete"),
    ("shift", "del"),
}


@dataclass(frozen=True)
class PolicyDecision:
    """Result of evaluating a proposed agent action against safety policy."""

    allowed: bool
    requires_confirmation: bool
    reason: str


def is_process_excluded(process_name: str) -> bool:
    """Return True if the process is on the privacy exclusion list."""
    return process_name.strip().lower() in EXCLUDED_PRIVACY_PROCESSES


def is_process_allowed(process_name: str, allowlist: Optional[Set[str]] = None) -> bool:
    """Return True if the foreground process is in the allowed app set."""
    allowed = allowlist if allowlist is not None else ALLOWED_PROCESSES
    return process_name.strip().lower() in allowed


def evaluate_action_policy(
    action: str,
    process_name: str,
    window_title: str,
    element: Optional[UIElement] = None,
    keys: Optional[list[str]] = None,
    allowlist: Optional[Set[str]] = None,
) -> PolicyDecision:
    """Check app allowlist and sensitive-action rules before execution."""
    proc = process_name.strip().lower()

    if is_process_excluded(proc):
        return PolicyDecision(
            allowed=False,
            requires_confirmation=False,
            reason=f"Blocked: {proc} is on the privacy exclusion list.",
        )

    if not is_process_allowed(proc, allowlist=allowlist):
        return PolicyDecision(
            allowed=False,
            requires_confirmation=False,
            reason=f"Blocked: {proc} is not in the allowed app list ({sorted(allowlist or ALLOWED_PROCESSES)}).",
        )

    if action == "press_keys" and keys:
        norm_keys = tuple(k.strip().lower() for k in keys)
        if norm_keys in SENSITIVE_HOTKEYS or norm_keys == ("delete",) or norm_keys == ("del",):
            return PolicyDecision(
                allowed=True,
                requires_confirmation=True,
                reason=f"Sensitive hotkey {list(norm_keys)} in {window_title!r} requires confirmation.",
            )

    if element is not None:
        meta = f"{element.name} {element.automation_id}".strip()
        if SENSITIVE_UI_KEYWORDS.search(meta):
            return PolicyDecision(
                allowed=True,
                requires_confirmation=True,
                reason=f"Sensitive UI target {element.name!r} in {proc} requires confirmation.",
            )

    return PolicyDecision(allowed=True, requires_confirmation=False, reason="OK")


def cli_confirm(reason: str) -> bool:
    """Interactive CLI confirmation prompt for sensitive actions."""
    try:
        ans = input(f"\n[CONFIRMATION REQUIRED] {reason}\nProceed? [y/N]: ").strip().lower()
        return ans in {"y", "yes"}
    except EOFError:
        return False


def confirm_or_block(
    decision: PolicyDecision,
    confirm_fn: Optional[Callable[[str], bool]] = None,
) -> tuple[bool, str]:
    """Resolve a PolicyDecision using confirm_fn when confirmation is required."""
    if not decision.allowed:
        return False, decision.reason
    if not decision.requires_confirmation:
        return True, "OK"
    fn = confirm_fn or cli_confirm
    if fn(decision.reason):
        return True, "Confirmed by user"
    return False, f"Cancelled by user: {decision.reason}"

