"""Every decision of the bridge. It makes no network call itself, only through its ports."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path

from zalo_bridge import commands
from zalo_bridge.commands import Command
from zalo_bridge.numbers import Numbers
from zalo_bridge.pairing import Pairing
from zalo_bridge.ports import (Agent, AgentBlocked, AgentGone, Clock, HerdrError, HerdrPort, ReplyReader, ZaloError,
                               ZaloMessage, ZaloPort)
from zalo_bridge.settings import Settings

log = logging.getLogger(__name__)

OLDEST = timedelta(minutes=2)
LONGEST_TEXT = 2000
LONGEST_NAME = 40


class CannotDo(Exception):
    """A command stops here. The message is for the owner."""


class Bridge:
    """Call `on_message` for one message at a time, and stop when `running` is False.

    `pairing` is for the PC side: it makes the code to show, and resets the pairing."""

    def __init__(self, zalo: ZaloPort, herdr: HerdrPort, replies: ReplyReader, clock: Clock,
                 state_folder: Path, settings: Settings) -> None:
        self._zalo, self._herdr, self._replies, self._clock = zalo, herdr, replies, clock
        self.pairing = Pairing(state_folder, clock)
        self.running = True
        self._settings = settings
        self._numbers = Numbers(state_folder)
        self._current: int | None = None            # not saved: after a restart the owner chooses again
        self._told_old: datetime | None = None      # when the owner last heard that a message was too old

    async def on_message(self, message: ZaloMessage) -> None:
        if not self.running or not message.private:
            return
        owner = self.pairing.owner()
        if owner is None:
            if self._is_recent(message) and self.pairing.try_code(message):
                self._current = None
                await self._say('Paired. Only this chat can use the bridge. Write "help" for the commands.')
            return
        if (message.user_id, message.chat_id) != (owner.user_id, owner.chat_id):
            return

        command = commands.parse(message.text)
        recent = self._is_recent(message)
        log.info("%s from %s, sent %s%s", command.kind, message.user_id, message.sent_at,
                 "" if recent else ": too old")
        if command.kind == "choose":
            # First of all: when the choice fails, the next text must not reach the agent before.
            self._current = None
        if not recent:
            await self._refuse_old()
            return
        self._told_old = None
        try:
            await self._do(command)
        except CannotDo as reason:
            await self._say(str(reason))

    async def _refuse_old(self) -> None:
        """After the bridge or the network was down, many can arrive in a row: one answer will do."""
        now = self._clock.now()
        if self._told_old is not None and abs(now - self._told_old) <= OLDEST:
            return
        if await self._say("Not done: that message was not from the last 2 minutes, and neither are any others that "
                           "arrive with it. Send again what you still want."):
            self._told_old = now

    async def _do(self, command: Command) -> None:
        match command.kind:
            case "help":
                await self._say(commands.HELP)
            case "shutdown":
                self.running = False        # first, so that it holds even when the answer can't be sent
                await self._say("The bridge has stopped. Start it again on the PC.")
            case "list":
                await self._list()
            case "choose":
                agent = await self._agent(command.number)
                self._current = command.number
                await self._say(f"Now on {_label(command.number, agent)} ({_state(agent)}).")
            case "prompt":
                await self._prompt(command)
            case "esc":
                await self._esc(command)
            case "answer":
                raise CannotDo("Not sent: that looks like an answer to a request, and needs that request's code. "
                               'To say it to agent 2, write "2: yes".')
            case "for the pc":
                raise CannotDo("Not sent: that command changes Claude Code itself or leaves the session. Use it on the "
                               "PC.")
            case "shell":
                raise CannotDo('Not sent: a text that starts with "!" would run as a shell command on the PC.')
            case "unclear":
                raise CannotDo('Not sent: it is not clear if that is for an agent. For agent 2, write "2: " and then '
                               "your text. For the current one, start with a word.")
            case "empty":
                raise CannotDo("Not sent: there was no text in that message.")
            case _:
                raise CannotDo(f'Not sent: "{command.kind}" is a command this version does not have yet.')

    async def _list(self) -> None:
        agents = await self._agents()
        if not agents:
            await self._say("No agents to show.")
            return
        lines = [f"{number}  {_name(agent)} - {_state(agent)}" for number, agent in agents.items()]
        lines.append(f"Current: {self._current if self._current in agents else 'none'}")
        for text in _join(lines):
            await self._say(text)

    async def _prompt(self, command: Command) -> None:
        number = self._number_for(command)
        agent = await self._agent(number)
        label = _label(number, agent)
        waiting = f'Not sent: {label}, is waiting for you. Write "show {number}" to see what it asks.'
        if agent.state == "blocked":
            raise CannotDo(waiting)
        try:
            await self._herdr.prompt(agent.pane_id, command.text)
        except AgentBlocked:
            raise CannotDo(waiting) from None
        except HerdrError as error:
            raise _failed(label, error) from None
        await self._say(f"Sent to {label}.")

    async def _esc(self, command: Command) -> None:
        """In a dialog `esc` is an answer, and an idle agent can open a menu on it. So it is only
        pressed while a turn runs."""
        number = self._number_for(command)
        agent = await self._agent(number)
        label = _label(number, agent)
        if agent.state == "blocked":
            raise CannotDo(f'Not interrupted: {label}, is waiting for you, and esc would answer it. Write '
                           f'"show {number}" to see what it asks.')
        if agent.state != "working":
            raise CannotDo(f"Not interrupted: {label}, is not working ({_state(agent)}).")
        try:
            await self._herdr.press_esc(agent.pane_id)
        except HerdrError as error:
            raise _failed(label, error) from None
        await self._say(f"Interrupted {label}.")

    def _number_for(self, command: Command) -> int:
        number = self._current if command.number is None else command.number
        if number is None:
            raise CannotDo('Not sent: no agent is chosen. Write "list", then the number of one.')
        return number

    async def _agent(self, number: int) -> Agent:
        """Also for an agent that is gone or hidden: its number is known, but it isn't among them."""
        agent = (await self._agents()).get(number)
        if agent is None:
            chosen = " No agent is chosen now." if self._current is None else ""
            raise CannotDo(f'Not sent: there is no agent {number} now.{chosen} Write "list" to see them.')
        return agent

    async def _agents(self) -> dict[int, Agent]:
        """The agents by number, in order, as Herdr has them now. The only way to get at an agent:
        hidden ones are left out here."""
        try:
            listed = await self._herdr.list_agents()
        except HerdrError as error:
            log.error("Herdr did not list the agents: %s", error)
            raise CannotDo("Herdr can't be reached on the PC. Nothing was done. Your agents may still be "
                           "running.") from None
        agents = {agent.terminal_id: agent for agent in listed if not self._settings.hides(agent.folder)}
        try:
            numbers = self._numbers.of(agents)
        except (OSError, ValueError) as error:
            log.error("The numbers of the agents can't be read or saved: %s", error)
            raise CannotDo("The numbers of the agents can't be read or saved on the PC. Nothing was done. "
                           "Look at the bridge there.") from None
        return dict(sorted((numbers[terminal_id], agent) for terminal_id, agent in agents.items()))

    def _is_recent(self, message: ZaloMessage) -> bool:
        """A time in the future means that one of the clocks is wrong, so the real age is unknown."""
        return message.sent_at is not None and abs(self._clock.now() - message.sent_at) <= OLDEST

    async def _say(self, text: str) -> bool:
        """Send a text to the owner, and to nobody else. True when Zalo accepted it."""
        owner = self.pairing.owner()
        if owner is None:
            return False
        try:
            await self._zalo.send_text(owner.chat_id, text)
        except ZaloError as error:
            log.error("Zalo did not take a message: %s", error)
            return False
        return True


def _failed(label: str, error: HerdrError) -> CannotDo:
    if isinstance(error, AgentGone):
        return CannotDo(f"Not sent: {label}, is gone.")
    log.error("Herdr did not take a prompt or a key: %s", error)
    return CannotDo(f"Herdr reported a problem with {label}. It may not have arrived. Check before you send it again.")


def _label(number: int, agent: Agent) -> str:
    return f"{number}, {_name(agent)}"


def _name(agent: Agent) -> str:
    """On one line and not too long, as names can come from the title of a terminal."""
    name = " ".join(agent.name.split()) or "(no name)"
    return name if len(name) <= LONGEST_NAME else name[:LONGEST_NAME - 3] + "..."


def _state(agent: Agent) -> str:
    return "WAITING FOR YOU" if agent.state == "blocked" else agent.state


def _join(lines: list[str]) -> list[str]:
    """The lines in as few texts as Zalo's limit allows."""
    texts = [lines[0]]
    for line in lines[1:]:
        if len(texts[-1]) + 1 + len(line) <= LONGEST_TEXT:
            texts[-1] += "\n" + line
        else:
            texts.append(line)
    return texts
