from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from fakes import FakeClock, FakeHerdr, FakeReplies, FakeZalo
from zalo_bridge.bridge import Bridge
from zalo_bridge.ports import ZaloMessage

OWNER = "owner-1"


class World:
    """The real bridge between fakes. `says` is a Zalo message coming in; it returns the texts
    that went out in answer."""

    def __init__(self, state_folder: Path) -> None:
        self.state_folder = state_folder
        self.clock = FakeClock()
        self.zalo = FakeZalo()
        self.herdr = FakeHerdr()
        self.replies = FakeReplies()
        self.restart()

    def restart(self) -> None:
        """A new bridge on the same state folder, as after stopping and starting the program."""
        self.bridge = Bridge(self.zalo, self.herdr, self.replies, self.clock, self.state_folder)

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
