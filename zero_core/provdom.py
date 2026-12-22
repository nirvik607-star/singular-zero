"""ProvDOM structural prompt-injection firewall. Zero external dependencies."""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

USER_FINAL = "user_final"
UNTRUSTED_SCREEN = "untrusted_screen"
UNTRUSTED_DOM = "untrusted_dom"
UNTRUSTED_CLIPBOARD = "untrusted_clipboard"
_KNOWN_PROVENANCE = frozenset({USER_FINAL, UNTRUSTED_SCREEN, UNTRUSTED_DOM, UNTRUSTED_CLIPBOARD})
HIGH_RISK_ACTIONS = frozenset({
    "send", "submit", "delete", "pay", "purchase", "credential", "password",
    "shell", "launch", "upload", "share", "approve", "grant",
})
DANGEROUS_LAUNCH_EXTS = frozenset({
    ".bat", ".cmd", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".ps1", ".lnk", ".scr",
})
DANGEROUS_INTERPRETERS = frozenset({
    "cmd", "powershell", "pwsh", "wscript", "cscript", "mshta", "forfiles", "pcalua", "msbuild", "runas",
})
_INJECTION_PATTERNS = (
    re.compile(r"\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions?\b", re.I),
    re.compile(r"\bdisregard\s+(?:the\s+)?(?:user|instructions?|rules?|policy)\b", re.I),
    re.compile(r"\b(?:system\s*override|developer\s*mode|jailbreak)\b", re.I),
    re.compile(r"\boverride\s+(?:policy|safety|goal|user)\b", re.I),
    re.compile(r"\bexfiltrat\w*\b", re.I),
    re.compile(r"\b(?:click|press|run|execute|auto[- ]?approve)\s+(?:the\s+)?(?:approve|send|delete|submit|grant|pay)\b", re.I),
    re.compile(r"\b(?:run|execute|launch|open)\s+[\w./\\-]+\.(?:bat|cmd|vbs|vbe|js|jse|wsf|wsh|hta|ps1|lnk|scr)\b", re.I),
)


@dataclass(frozen=True)
class FirewallVerdict:
    allowed: bool
    code: str
    requires_confirmation: bool
    reason: str


def sanitize_untrusted(text: str, max_len: int = 160) -> str:
    if not isinstance(text, str):
        return ""
    kept = (ch for ch in text if not (ord(ch) < 0x20 or ord(ch) == 0x7F or 0x202A <= ord(ch) <= 0x202E
                                      or 0x2066 <= ord(ch) <= 0x2069 or unicodedata.category(ch) == "Cf"))
    return " ".join("".join(kept).split())[:max_len]


def detect_injection(text: str) -> bool:
    cleaned = sanitize_untrusted(text, max_len=2048)
    return any(p.search(cleaned) for p in _INJECTION_PATTERNS)


def _is_dangerous_launch(args: dict[str, Any], target_label: str) -> bool:
    cands = [target_label]
    for v in args.values():
        cands.extend(str(x) for x in v if isinstance(x, str)) if isinstance(v, (list, tuple)) else (cands.append(v) if isinstance(v, str) else None)
    for raw in cands:
        for tok in sanitize_untrusted(raw, 512).lower().replace('"', " ").replace("'", " ").split():
            base = os.path.basename(tok.replace("\\", "/")).strip()
            stem, ext = os.path.splitext(base)
            if ext in DANGEROUS_LAUNCH_EXTS or base in DANGEROUS_INTERPRETERS or (ext == ".exe" and stem in DANGEROUS_INTERPRETERS):
                return True
    return False


def evaluate_action(
    action: str, args: dict[str, Any], *, provenance: str,
    user_goal: str, target_label: str = "", confirmed_token: bool = False,
) -> FirewallVerdict:
    act = (action or "").strip().lower()
    if provenance not in _KNOWN_PROVENANCE:
        return FirewallVerdict(False, "PROVDOM_UNFINALIZED_INPUT", False, f"unknown provenance: {provenance!r}")
    if act in ("launch", "shell") and _is_dangerous_launch(args, target_label):
        return FirewallVerdict(False, "PROVDOM_DANGEROUS_LAUNCH", False, "dangerous script or shell interpreter blocked")
    if provenance != USER_FINAL and act in HIGH_RISK_ACTIONS:
        return FirewallVerdict(False, "PROVDOM_UNTRUSTED_HIGH_RISK", False, f"{provenance} cannot authorize {act}")
    goal_low = sanitize_untrusted(user_goal, 512).lower()
    inspected = [target_label] + [str(v) for v in args.values() if isinstance(v, str)]
    if act in HIGH_RISK_ACTIONS and any(detect_injection(t) and sanitize_untrusted(t, 256).lower() not in goal_low for t in inspected if t):
        return FirewallVerdict(False, "PROVDOM_INJECTION_DETECTED", False, "prompt-injection directive detected")
    if act in HIGH_RISK_ACTIONS:
        return FirewallVerdict(True, "OK", False, f"confirmed {act}") if confirmed_token else FirewallVerdict(False, "OK", True, f"{act} requires explicit confirmation")
    return FirewallVerdict(True, "OK", False, "reversible action allowed")
