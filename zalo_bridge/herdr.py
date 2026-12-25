"""Calls Herdr over its named pipe and follows its events.

One JSON object a line, and a connection of its own for each call. Checked against the schema of Herdr
0.9.5, protocol 22. Which events to follow, and how agents are named, comes from herdr-telegram-agents
(see mask.py)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator

from zalo_bridge.ports import (Agent, AgentBlocked, AgentGone, AgentsChanged, HerdrError, HerdrEvent,
                               StateChanged)

log = logging.getLogger(__name__)

PIPES = "\\\\.\\pipe\\"             # those of this PC only
PROTOCOL = 22
SECONDS = 10
LONGEST_LINE = 16 * 1024 * 1024
DELAYS = (0.25, 10.0)               # before connecting again: the first, and the longest
STABLE = 5                          # seconds a connection must last for the delays to start over
LEFT_OVER = 0.1                     # seconds in which an old connection may still give events
STATES = {"idle", "working", "blocked", "done"}
COME_AND_GO = {"pane_agent_detected", "pane_closed", "pane_exited", "pane_moved"}


def pipe_path(socket_path: str) -> str:
    """The pipe for the path that Herdr gives its panes in HERDR_SOCKET_PATH."""
    path = socket_path.strip().replace("/", "\\")
    return path if path.lower().startswith(PIPES) else PIPES + path.lstrip("\\")


class Herdr:
    """ports.HerdrPort. Errors hold Herdr's code but not its message, which may repeat a prompt."""

    def __init__(self, socket_path: str, *, seconds: float = SECONDS, delays: tuple[float, float] = DELAYS) -> None:
        self._path, self._seconds, self._delays = pipe_path(socket_path), seconds, delays
        self._sleep = asyncio.sleep

    async def version(self) -> tuple[str, int]:
        """Herdr's version and the one of its protocol."""
        pong = await self._call("ping")
        return _plain(pong.get("version")), pong.get("protocol")

    async def list_agents(self) -> list[Agent]:
        agents = await self._listed()
        if not agents:
            return []
        workspaces = await self._labels("workspace.list", "workspaces", "workspace_id")
        tabs = await self._labels("tab.list", "tabs", "tab_id")
        return [_agent(agent, workspaces, tabs) for agent in agents]

    async def read_screen(self, pane_id: str) -> str:
        read = (await self._call("agent.read", target=pane_id, source="visible", format="text",
                                 strip_ansi=True)).get("read")
        if not isinstance(read, dict) or not isinstance(read.get("text"), str) or read.get("pane_id") != pane_id:
            raise HerdrError("agent.read: no screen in the answer")
        pane = (await self._call("pane.get", pane_id=pane_id)).get("pane")
        scroll = pane.get("scroll") if isinstance(pane, dict) else None
        if isinstance(scroll, dict) and scroll.get("offset_from_bottom"):
            raise HerdrError("the pane is scrolled up on the PC, so its live screen can't be read")
        return read["text"]

    async def prompt(self, pane_id: str, text: str) -> None:
        # Herdr doesn't take it for an agent that it only watches. Then it isn't typed in as keys
        # either, because Herdr would not check for a dialog first.
        await self._call("agent.prompt", target=pane_id, text=text)

    async def press_esc(self, pane_id: str) -> None:
        await self._press(pane_id, "esc")

    async def press_digit(self, pane_id: str, digit: int) -> None:
        if type(digit) is not int or not 1 <= digit <= 9:
            raise ValueError("not a digit from 1 to 9")
        await self._press(pane_id, str(digit))

    async def _press(self, pane_id: str, key: str) -> None:
        await self._call("agent.send_keys", target=pane_id, keys=[key])

    async def events(self) -> AsyncIterator[HerdrEvent]:
        loop = asyncio.get_running_loop()
        first, longest = self._delays
        delay, told = first, False
        while True:
            started = None
            try:
                async for event in self._follow():
                    if started is None:
                        started, told = loop.time(), False
                        log.info("Connected to Herdr.")
                    yield event
            except HerdrError as error:
                if not told:
                    log.error("No connection to Herdr (%s). Trying again until it is back.", error)
                    told = True
            if started is not None and loop.time() - started >= STABLE:
                delay = first
            await self._sleep(delay)
            delay = min(delay * 2, longest)

    async def _follow(self) -> AsyncIterator[HerdrEvent]:
        """Until the connection is lost, which is a HerdrError. States are only told for the panes named
        at the start of a connection, so there is a new one when agents come or go."""
        panes = await self._panes()
        connection = await self._subscribe(panes)
        try:
            while True:
                # Again, as one may have come before the subscription was there.
                now = await self._panes()
                if now != panes:
                    old, connection, panes = connection, await self._subscribe(now), now
                    for event in await _left_over(old):
                        yield event
                    continue
                yield AgentsChanged()
                while (event := _event(await connection.line())) != AgentsChanged():
                    if event is not None:
                        yield event
        finally:
            connection.close()

    async def _subscribe(self, panes: set[str]) -> _Connection:
        kinds = [{"type": kind.replace("_", ".", 1)} for kind in sorted(COME_AND_GO)]
        states = [{"type": "pane.agent_status_changed", "pane_id": pane} for pane in sorted(panes)]
        connection, result = await self._ask("events.subscribe", {"subscriptions": kinds + states})
        if result.get("type") != "subscription_started":
            connection.close()
            raise HerdrError("events.subscribe: not the answer that was expected")
        return connection

    async def _panes(self) -> set[str]:
        return {agent["pane_id"] for agent in await self._listed()}

    async def _listed(self) -> list[dict]:
        agents = (await self._call("agent.list")).get("agents")
        if not isinstance(agents, list) or not all(
                isinstance(agent, dict) and all(isinstance(agent.get(key), str) and agent[key]
                                                for key in ("terminal_id", "pane_id")) for agent in agents):
            raise HerdrError("agent.list: not the answer that was expected")
        return agents

    async def _labels(self, method: str, what: str, key: str) -> dict[str, str]:
        listed = (await self._call(method)).get(what)
        if not isinstance(listed, list):
            raise HerdrError(f"{method}: not the answer that was expected")
        return {one[key]: _plain(one.get("label")) for one in listed
                if isinstance(one, dict) and isinstance(one.get(key), str)}

    async def _call(self, method: str, **params) -> dict:
        connection, result = await self._ask(method, params)
        connection.close()
        return result

    async def _ask(self, method: str, params: dict) -> tuple[_Connection, dict]:
        """The answer, and the connection it came on, still open. Closed when this fails."""
        connection = None
        try:
            async with asyncio.timeout(self._seconds):
                connection = await _Connection.open(self._path)
                connection.send({"id": "1", "method": method, "params": params})
                while not isinstance(answer := _json(await connection.line()), dict) or answer.get("id") != "1":
                    pass
            if answer.get("error") is not None:
                raise _refused(method, answer["error"])
            if not isinstance(answer.get("result"), dict):
                raise HerdrError(f"{method}: not the answer that was expected")
        except BaseException as error:
            if connection is not None:
                connection.close()
            if isinstance(error, TimeoutError):
                raise HerdrError(f"{method}: no answer in time") from None
            if isinstance(error, OSError):
                raise HerdrError(f"{method}: Herdr can't be reached ({type(error).__name__})") from None
            raise
        return connection, answer["result"]


class _Connection:
    def __init__(self, reader: asyncio.StreamReader, transport: asyncio.Transport) -> None:
        self._reader, self._transport = reader, transport

    @classmethod
    async def open(cls, path: str) -> _Connection:
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader(limit=LONGEST_LINE)
        transport, _ = await loop.create_pipe_connection(lambda: asyncio.StreamReaderProtocol(reader), path)
        return cls(reader, transport)

    def send(self, message: dict) -> None:
        self._transport.write(json.dumps(message).encode() + b"\n")

    async def line(self) -> bytes:
        try:
            line = await self._reader.readline()
        except TimeoutError:
            raise
        except (OSError, ValueError) as error:          # ValueError: the line is too long
            raise HerdrError(f"the connection failed ({type(error).__name__})") from None
        if not line.endswith(b"\n"):
            raise HerdrError("Herdr closed the connection")
        return line

    def close(self) -> None:
        self._transport.close()


async def _left_over(connection: _Connection) -> list[HerdrEvent]:
    """The states that an old connection still has to tell. It is closed after that."""
    events = []
    try:
        async with asyncio.timeout(LEFT_OVER):
            while True:
                events.append(_event(await connection.line()))
    except (TimeoutError, HerdrError):
        return [event for event in events if isinstance(event, StateChanged)]
    finally:
        connection.close()


def _refused(method: str, error: object) -> HerdrError:
    code = error.get("code") if isinstance(error, dict) else None
    if not isinstance(code, str) or not re.fullmatch("[a-z_]{1,40}", code):
        code = "an unknown error"
    kind = AgentBlocked if code == "agent_blocked" else AgentGone if code.endswith("not_found") else HerdrError
    return kind(f"{method}: {code}")


def _agent(agent: dict, workspaces: dict[str, str], tabs: dict[str, str]) -> Agent:
    kind, session = _plain(agent.get("agent")), agent.get("agent_session")
    # As in Herdr's own list. Not the terminal's title, which changes with each task.
    who = _plain(agent.get("name")) or tabs.get(agent.get("tab_id")) or kind
    name = " · ".join(part for part in (workspaces.get(agent.get("workspace_id")), who) if part)
    is_claudes = isinstance(session, dict) and (session.get("agent"), session.get("kind")) == ("claude", "id")
    state, change = agent.get("agent_status"), agent.get("state_change_seq")
    return Agent(agent["terminal_id"], agent["pane_id"], name, kind, state if state in STATES else "unknown",
                 change if type(change) is int else 0, agent.get("cwd") or "",
                 session.get("value") if is_claudes else None, agent.get("foreground_cwd") or "")


def _event(line: bytes) -> HerdrEvent | None:
    """None for what the bridge doesn't need, or can't understand."""
    message = _json(line)
    if not isinstance(message, dict) or not isinstance(message.get("event"), str):
        return None
    kind, data = message["event"].replace(".", "_"), message.get("data")
    if kind in COME_AND_GO:
        return AgentsChanged()
    if kind != "pane_agent_status_changed" or not isinstance(data, dict) or not isinstance(data.get("pane_id"), str):
        return None
    state = data.get("agent_status")
    return StateChanged(data["pane_id"], state if state in STATES else "unknown")


def _json(line: bytes) -> object:
    try:
        return json.loads(line)
    except (ValueError, RecursionError):
        return None


def _plain(text: object) -> str:
    """On one line, and without characters that a terminal would obey."""
    text = text if isinstance(text, str) else ""
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())
