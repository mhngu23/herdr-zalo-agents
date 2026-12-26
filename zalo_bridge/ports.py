"""What the bridge needs from the outside: Zalo, Herdr, the reply reader and the clock.

The bridge knows only these. The real ones call the network and the disk; the tests use fakes.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


# --- Zalo ---

@dataclass(frozen=True)
class ZaloMessage:
    user_id: str
    chat_id: str
    private: bool               # True only when Zalo says so: anything else counts as a group
    text: str                   # "" for a message without text
    sent_at: datetime | None    # with a time zone; None when Zalo gave no usable time


class ZaloError(Exception):
    """Zalo refused a call, or it could not be made. Must never hold the address of the call,
    which contains the token."""

    def __init__(self, code: int | None, description: str = "") -> None:
        super().__init__(f"{description} (error {code})" if code else description)
        self.code = code


class ZaloPort(Protocol):
    """Every method raises ZaloError when Zalo refuses or can't be reached."""

    async def next_message(self) -> ZaloMessage | None:
        """The next message, or None when none came in time."""

    async def send_text(self, chat_id: str, text: str) -> None:
        """Send at most 2000 characters, as plain text: nothing in it may be taken for formatting.
        Returns once Zalo has accepted them."""

    async def send_file(self, chat_id: str, name: str, data: bytes, caption: str) -> None: ...


# --- Herdr ---

@dataclass(frozen=True)
class Agent:
    terminal_id: str            # who this is; a pane can get another agent later
    pane_id: str                # where it is, for the calls below
    name: str
    kind: str                   # "claude", "codex", ...
    state: str                  # "working", "idle", "done", "blocked" or "unknown"
    state_change: int = 0       # Herdr's number for the last change of state; answers depend on it
    folder: str = ""
    session_id: str | None = None       # Claude Code's id of the session, when Herdr knows it
    foreground_folder: str = ""         # of the program that runs in the pane, when Herdr knows it
    project: str = ""                   # the last part of `folder`


@dataclass(frozen=True)
class StateChanged:
    pane_id: str
    state: str


@dataclass(frozen=True)
class AgentsChanged:
    """Agents came or went, or the connection is new: what was known must be listed again."""


HerdrEvent = StateChanged | AgentsChanged


class HerdrError(Exception):
    """Herdr can't be reached, or it refused a call. Must never hold the text of a prompt, since
    it is logged."""


class AgentGone(HerdrError):
    pass


class AgentBlocked(HerdrError):
    """Herdr refused a prompt because the agent waits at a dialog. Nothing was typed."""


class HerdrPort(Protocol):
    """Every method raises HerdrError. There is no way here to press any other key."""

    async def list_agents(self) -> list[Agent]: ...

    async def read_screen(self, pane_id: str, *, colours: bool = False) -> str:
        """What the screen shows now, with every line as wide as the pane, as plain text. Not an older
        part that somebody scrolled to on the PC. With `colours`, the terminal's codes are left in it."""

    async def prompt(self, pane_id: str, text: str) -> None: ...

    async def press_esc(self, pane_id: str) -> None: ...

    async def press_digit(self, pane_id: str, digit: int) -> None:
        """Press one key, 1 to 9."""

    def events(self) -> AsyncIterator[HerdrEvent]:
        """Never ends: it reconnects by itself and then gives AgentsChanged."""


# --- The rest ---

class ReplyReader(Protocol):
    def last_reply(self, agent: Agent) -> str | None:
        """The last reply in the transcript of the agent's own session. "" when the agent wrote none since
        the last prompt, None when that can't be told."""


class Clock(Protocol):
    def now(self) -> datetime:
        """The time in UTC, with its time zone."""
