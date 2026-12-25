from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from aiohttp import web

from fakes import FakeClock, FakeHerdr, FakeZalo
from pipe import HerdrPipe
from zaloweb import Server
from zalo_bridge.bridge import Bridge
from zalo_bridge.claude import ClaudeReplies
from zalo_bridge.ports import Agent, AgentsChanged, StateChanged, ZaloMessage
from zalo_bridge.settings import read_settings

OWNER = "owner-1"
TOKEN = "1459232241454765289:" + "RCgNxpkzTvAAHf3kJd9sLq2mN8pR4tV6wX0yZ1bC3dE5fGhIjKlMnOpQrStUv"


class World:
    """The real bridge between fakes. `says` is a Zalo message coming in; it returns the texts
    that went out in answer."""

    def __init__(self, state_folder: Path) -> None:
        self.state_folder = state_folder
        self.settings_file = state_folder.parent / "settings.toml"
        self.clock = FakeClock()
        self.zalo = FakeZalo()
        self.herdr = FakeHerdr()
        self.projects = state_folder.parent / "projects"        # of Claude Code
        self.sessions: dict[str, str] = {}                      # by terminal
        self.restart()

    def restart(self) -> None:
        """A new bridge on the same state folder, as after stopping and starting the program."""
        self.bridge = Bridge(self.zalo, self.herdr, ClaudeReplies(self.projects, most_bytes=300_000), self.clock,
                             self.state_folder, read_settings(self.settings_file), [TOKEN])

    def agent(self, terminal: str, name: str = "", state: str = "idle", folder: str = "D:\\work",
              pane: str = "", kind: str = "claude", project: str = "") -> None:
        """Open an agent, or change the one in that terminal."""
        self.changes = getattr(self, "changes", 0) + 1
        new = Agent(terminal, pane or f"pane-of-{terminal}", name, kind, state, self.changes, folder,
                    self.sessions.get(terminal), project=project)
        agents = self.herdr.agents
        for index, agent in enumerate(agents):
            if agent.terminal_id == terminal:
                agents[index] = new
                return
        agents.append(new)

    def close(self, terminal: str) -> None:
        self.herdr.agents = [agent for agent in self.herdr.agents if agent.terminal_id != terminal]

    def reply(self, terminal: str, *records: str | dict, folder: str = "D--work") -> None:
        """Give the agent a session with this transcript: a prompt, then replies or raw records."""
        session = self.sessions[terminal] = str(uuid.uuid4())
        lines = [{"type": "user", "message": {"content": "do it"}}]
        lines += [record if isinstance(record, dict) else
                  {"type": "assistant", "message": {"content": [{"type": "text", "text": record}]}}
                  for record in records]
        path = self.projects / folder / f"{session}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        self.herdr.agents = [replace(agent, session_id=session) if agent.terminal_id == terminal else agent
                             for agent in self.herdr.agents]

    async def turns(self, terminal: str, state: str) -> None:
        """The agent's state changes, and Herdr says so."""
        [agent] = [agent for agent in self.herdr.agents if agent.terminal_id == terminal]
        self.agent(terminal, agent.name, state, agent.folder, agent.pane_id, agent.kind, agent.project)
        await self.bridge.on_event(StateChanged(agent.pane_id, state))

    def shows(self, terminal: str, screen: str) -> None:
        self.herdr.screens[f"pane-of-{terminal}"] = screen

    async def asks(self, terminal: str, screen: str, state: str = "blocked") -> list[str]:
        """A dialog appears. Returns the texts that went out."""
        self.shows(terminal, screen)
        before = len(self.zalo.sent)
        await self.turns(terminal, state)
        await self.passes(1.5)
        return [text for _, text in self.zalo.sent[before:]]

    async def passes(self, seconds: float) -> list[str]:
        """Time passes. Returns the texts that went out meanwhile."""
        before = len(self.zalo.sent)
        for _ in range(int(seconds * 2)):
            self.clock.advance(0.5)
            await self.bridge.on_time()
        return [text for _, text in self.zalo.sent[before:]]

    async def finish(self, terminal: str, state: str = "done", seconds: float = 6) -> list[str]:
        """The agent works for ten seconds and stops. Returns the texts that went out."""
        before = len(self.zalo.sent)
        await self.turns(terminal, "working")
        await self.passes(10)
        await self.turns(terminal, state)
        await self.passes(seconds)
        return [text for _, text in self.zalo.sent[before:]]

    async def connects(self) -> None:
        await self.bridge.on_event(AgentsChanged())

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
    await paired.connects()
    paired.zalo.sent.clear()
    paired.herdr.calls.clear()
    return paired


@pytest.fixture
async def server():
    server = Server()
    app = web.Application()
    app.router.add_post("/bot{token}/{method}", server.answer)
    runner = web.AppRunner(app, shutdown_timeout=0.1, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    server.address = "http://127.0.0.1:%d" % runner.addresses[0][1]
    yield server
    await runner.cleanup()


@pytest.fixture
async def pipe():
    pipe = HerdrPipe()
    await pipe.start()
    yield pipe
    await pipe.stop()
