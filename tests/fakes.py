"""Stand-ins for everything outside the bridge. They record all that goes out."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from zalo_bridge.ports import Agent, AgentGone, HerdrError, ZaloError


WIDTH = 182
RULE = "─" * WIDTH
INPUT_BOX = f"{RULE}\n❯\n{RULE}\n  ⏸ manual mode on"


class FakeClock:
    def __init__(self) -> None:
        self.time = datetime(2026, 12, 26, 3, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.time

    def advance(self, seconds: float) -> None:
        self.time += timedelta(seconds=seconds)


class FakeZalo:
    """Records what Zalo accepted. An error in `refuse` is raised by the next send."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []                   # chat, text
        self.files: list[tuple[str, str, bytes, str]] = []      # chat, name, data, caption
        self.refuse: list[ZaloError] = []

    async def send_text(self, chat_id: str, text: str) -> None:
        assert 0 < len(text) <= 2000, "Zalo takes 1 to 2000 characters"
        self._maybe_refuse()
        self.sent.append((chat_id, text))

    async def send_file(self, chat_id: str, name: str, data: bytes, caption: str) -> None:
        self._maybe_refuse()
        self.files.append((chat_id, name, data, caption))

    def _maybe_refuse(self) -> None:
        if self.refuse:
            raise self.refuse.pop(0)


class FakeHerdr:
    """Holds agents and screens, and records every call, prompt and key.
    A pane without a screen shows Claude Code's input box. A screen can hold colours.

    `refuse`, when set, is raised by every call; `refuse_in` holds errors for single methods."""

    def __init__(self) -> None:
        self.agents: list[Agent] = []
        self.screens: dict[str, str] = {}                       # by pane
        self.refuse: HerdrError | None = None
        self.refuse_in: dict[str, HerdrError] = {}
        self.calls: list[str] = []
        self.prompts: list[tuple[str, str]] = []                # pane, text
        self.keys: list[tuple[str, str]] = []                   # pane, "esc" or a digit

    async def list_agents(self) -> list[Agent]:
        self._called("list_agents")
        return list(self.agents)

    async def read_screen(self, pane_id: str, *, colours: bool = False) -> str:
        self._called("read_screen", pane_id)
        screen = self.screens.get(pane_id, INPUT_BOX)
        return screen if colours else re.sub("\x1b\\[[0-9;]*m", "", screen)

    async def prompt(self, pane_id: str, text: str) -> None:
        self._called("prompt", pane_id)
        self.prompts.append((pane_id, text))

    async def press_esc(self, pane_id: str) -> None:
        self._called("press_esc", pane_id)
        self.keys.append((pane_id, "esc"))

    async def press_digit(self, pane_id: str, digit: int) -> None:
        assert type(digit) is int and 1 <= digit <= 9
        self._called("press_digit", pane_id)
        self.keys.append((pane_id, str(digit)))

    def _called(self, method: str, pane_id: str | None = None) -> None:
        self.calls.append(method)
        if self.refuse:
            raise self.refuse
        if method in self.refuse_in:
            raise self.refuse_in[method]
        if pane_id is not None and all(agent.pane_id != pane_id for agent in self.agents):
            raise AgentGone(pane_id)


def recorded(name: str) -> str:
    """A screen of Claude Code 2.1.358. With a name that ends in ".ansi", one with its colours."""
    file = name if name.endswith(".ansi") else f"{name}.txt"
    return (Path(__file__).parent / "dialogs" / file).read_text(encoding="utf-8")
