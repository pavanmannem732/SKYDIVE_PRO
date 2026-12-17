"""Dedicated-profile Chrome/Edge R&D research module (G10-01 to G10-09)."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Sequence
from urllib.parse import quote_plus, urlparse

logger = logging.getLogger(__name__)

MAX_OPEN_TABS = 10

AD_DOMAINS = (
    "googleadservices.com",
    "doubleclick.net",
    "googlesyndication.com",
    "adservice.google.com",
    "ads.bing.com",
)

WALL_PATTERNS = re.compile(
    r"(verify you are human|captcha|recaptcha|hcaptcha|cloudflare turnstile|"
    r"sign in to continue|log in to view|enter your password)",
    re.IGNORECASE,
)


def is_everyday_browser_profile(profile_dir: Path | str) -> bool:
    """Return True if profile_dir points to the user's everyday Chrome or Edge profile."""
    resolved = str(Path(profile_dir).expanduser().resolve()).lower()
    local_app_data = os.environ.get("LOCALAPPDATA", "").lower()
    forbidden_roots = [
        os.path.join(local_app_data, "google", "chrome", "user data"),
        os.path.join(local_app_data, "microsoft", "edge", "user data"),
    ]
    return any(root and resolved.startswith(root) for root in forbidden_roots)


def validate_research_profile(profile_dir: Path | str) -> Path:
    """Ensure browser R&D uses an isolated research profile, never the everyday profile (G10-08)."""
    if is_everyday_browser_profile(profile_dir):
        raise PermissionError(
            "Refused: Browser R&D must use a dedicated research profile, not your everyday Chrome/Edge profile."
        )
    p = Path(profile_dir).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_ad_or_sponsored_url(url: str) -> bool:
    """Return True if URL belongs to an ad network or sponsored click tracker (G10-06)."""
    parsed = urlparse(url.lower())
    host = parsed.netloc
    if any(host == d or host.endswith("." + d) for d in AD_DOMAINS):
        return True
    if "/aclick?" in url.lower() or "adurl=" in parsed.query:
        return True
    return False


def detect_login_or_captcha(title: str, body_text: str) -> bool:
    """Detect login walls or CAPTCHA gates so the agent stops without bypassing (G10-05, G10-07)."""
    combined = f"{title}\n{body_text}"
    return bool(WALL_PATTERNS.search(combined))


@dataclass
class ResearchClaim:
    """A single R&D finding tied to a live source URL."""

    requirement_id: str
    query: str
    source_url: str
    title: str
    snippet: str
    verified: bool
    status: str  # "verified" | "unverified" | "blocked_auth_or_captcha" | "skipped_ad"


@dataclass
class ResearchSummary:
    """Aggregated R&D results for a requirement."""

    requirement_id: str
    query: str
    claims: List[ResearchClaim] = field(default_factory=list)


def verify_claim_against_page(claim_text: str, page_text: str) -> bool:
    """Verify that key terms of the claim appear on the fetched page (G10-03, G10-04)."""
    tokens = [w for w in re.findall(r"[a-z0-9]{4,}", claim_text.lower())][:6]
    if not tokens:
        return False
    lower_page = page_text.lower()
    hits = sum(1 for t in tokens if t in lower_page)
    return hits >= max(1, len(tokens) // 2)


def research_urls_in_browser(
    requirement_id: str,
    query: str,
    urls: Sequence[str],
    profile_dir: Path | str = ".research_profile",
    browser_channel: str = "msedge",
    max_tabs: int = MAX_OPEN_TABS,
) -> ResearchSummary:
    """Open URLs in an isolated Chrome/Edge profile, extract text, verify claims, and close tabs."""
    if max_tabs < 1 or max_tabs > MAX_OPEN_TABS:
        raise ValueError(f"max_tabs must be 1..{MAX_OPEN_TABS}, got {max_tabs}")

    safe_profile = validate_research_profile(profile_dir)
    summary = ResearchSummary(requirement_id=requirement_id, query=query)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(safe_profile),
            channel=browser_channel,
            headless=False,
        )
        try:
            for url in list(urls)[:max_tabs]:
                if is_ad_or_sponsored_url(url):
                    summary.claims.append(
                        ResearchClaim(
                            requirement_id=requirement_id,
                            query=query,
                            source_url=url,
                            title="",
                            snippet="Skipped sponsored/ad URL.",
                            verified=False,
                            status="skipped_ad",
                        )
                    )
                    continue

                page = context.new_page()
                try:
                    resp = page.goto(url, wait_until="domcontentloaded", timeout=15000)
                    status_code = resp.status if resp else 0
                    title = page.title()
                    body_text = page.inner_text("body")[:4000] if page.locator("body").count() else ""

                    if detect_login_or_captcha(title, body_text):
                        logger.warning("Login/CAPTCHA wall on %s; stopping on this tab.", url)
                        summary.claims.append(
                            ResearchClaim(
                                requirement_id=requirement_id,
                                query=query,
                                source_url=url,
                                title=title,
                                snippet="Stopped: login or CAPTCHA wall encountered.",
                                verified=False,
                                status="blocked_auth_or_captcha",
                            )
                        )
                        continue

                    snippet = " ".join(body_text.split())[:300]
                    ok = (200 <= status_code < 400) and verify_claim_against_page(query, body_text)
                    summary.claims.append(
                        ResearchClaim(
                            requirement_id=requirement_id,
                            query=query,
                            source_url=url,
                            title=title,
                            snippet=snippet,
                            verified=ok,
                            status="verified" if ok else "unverified",
                        )
                    )
                except Exception as exc:
                    summary.claims.append(
                        ResearchClaim(
                            requirement_id=requirement_id,
                            query=query,
                            source_url=url,
                            title="",
                            snippet=f"Navigation error: {exc}",
                            verified=False,
                            status="unverified",
                        )
                    )
                finally:
                    page.close()
        finally:
            context.close()

    return summary


def build_search_url(query: str, engine: str = "duckduckgo") -> str:
    """Build a search URL for R&D queries."""
    q = quote_plus(query)
    if engine == "bing":
        return f"https://www.bing.com/search?q={q}"
    return f"https://duckduckgo.com/?q={q}"

