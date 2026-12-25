from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from fakes import FakeClock, FakeHerdr, FakeReplies, FakeZalo
from zalo_bridge.bridge import Bridge
from zalo_bridge.ports import Agent, ZaloMessage
from zalo_bridge.settings import read_settings

OWNER = "owner-1"


class World:
    """The real bridge between fakes. `says` is a Zalo message coming in; it returns the texts
    that went out in answer."""

    def __init__(self, state_folder: Path) -> None:
        self.state_folder = state_folder
        self.settings_file = state_folder.parent / "settings.toml"
        self.clock = FakeClock()
        self.zalo = FakeZalo()
        self.herdr = FakeHerdr()
        self.replies = FakeReplies()
        self.restart()

    def restart(self) -> None:
        """A new bridge on the same state folder, as after stopping and starting the program."""
        self.bridge = Bridge(self.zalo, self.herdr, self.replies, self.clock, self.state_folder,
                             read_settings(self.settings_file))

    def agent(self, terminal: str, name: str = "", state: str = "idle", folder: str = "D:\\work",
              pane: str = "") -> None:
        """Open an agent, or change the one in that terminal."""
        new = Agent(terminal, pane or f"pane-of-{terminal}", name, "claude", state, folder=folder)
        agents = self.herdr.agents
        for index, agent in enumerate(agents):
            if agent.terminal_id == terminal:
                agents[index] = new
                return
        agents.append(new)

    def close(self, terminal: str) -> None:
        self.herdr.agents = [agent for agent in self.herdr.agents if agent.terminal_id != terminal]

    async def says(self, text: str, user: str = OWNER, chat: str | None = None, private: bool = True,
                   age: float = 0) -> list[str]:
        """`chat` is the user's own private chat when left out; `age` is in seconds."""
        return await self.receives(text, self.clock.now() - timedelta(seconds=age), user, chat, private)

    async def receives(self, text: str, sent_at: datetime | None, user: str = OWNER, chat: str | None = None,
                       private: bool = True) -> list[str]:
        before = len(self.zalo.sent)
        await self.bridge.on_message(ZaloMessage(user, chat or f"chat-of-{user}", private, text, sent_at))
        return [text for _, text in self.zalo.sent[before:]]

    async def pair(self, user: str = OWNER) -> list[str]:
        return await self.says(self.bridge.pairing.new_code(), user)

    async def is_paired(self, user: str = OWNER) -> bool:
        return bool(await self.says("help", user))


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path / "state")


@pytest.fixture
async def paired(world: World) -> World:
    await world.pair()
    world.zalo.sent.clear()
    return world


@pytest.fixture
async def two(paired: World) -> World:
    """Agents 1, Paper, and 2, Team."""
    paired.agent("t1", "Paper")
    paired.agent("t2", "Team", "working")
    await paired.says("list")
    paired.zalo.sent.clear()
    paired.herdr.calls.clear()
    return paired
