"""macOS PlatformAdapter wrapping pinned vercel-labs/agent-desktop."""

from .agent_desktop_adapter import (
    AGENT_DESKTOP_PINNED_SHA,
    AGENT_DESKTOP_TYPING_SHA,
    AgentDesktopAdapter,
)

__all__ = [
    "AGENT_DESKTOP_PINNED_SHA",
    "AGENT_DESKTOP_TYPING_SHA",
    "AgentDesktopAdapter",
]
