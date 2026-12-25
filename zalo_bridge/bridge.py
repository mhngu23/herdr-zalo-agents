"""Every decision of the bridge. It makes no network call itself, only through its ports."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path

from zalo_bridge import commands
from zalo_bridge.commands import Command
from zalo_bridge.mutes import Mutes
from zalo_bridge.numbers import Numbers
from zalo_bridge.outbox import LONGEST, Outbox, Sent, ending
from zalo_bridge.pairing import Pairing
from zalo_bridge.ports import (Agent, AgentBlocked, AgentGone, Clock, HerdrError, HerdrEvent, HerdrPort, ReplyReader,
                               ZaloMessage, ZaloPort)
from zalo_bridge.quota import TIGHT, Quota
from zalo_bridge.settings import Settings
from zalo_bridge.turns import Turns

log = logging.getLogger(__name__)

OLDEST = timedelta(minutes=2)
LONGEST_REPLY = 2 * LONGEST         # with the line above it: two messages
LONGEST_NAME = 40
SCREEN_LINES = 30
LOOK_AGAIN = timedelta(seconds=15)  # after Herdr could not be reached
REFUSED = "Zalo refused the text because of a word in it. Read it on the PC."


class CannotDo(Exception):
    """A command stops here. The message is for the owner."""


class Bridge:
    """Call `on_message` for each Zalo message, `on_event` for each Herdr event and `on_time` about
    once a second. They may overlap: they wait for each other. Stop when `running` is False.

    `secrets` are never sent, whatever they look like: give the bot token. `pairing` is for the PC
    side: it makes the code to show, and resets the pairing."""

    def __init__(self, zalo: ZaloPort, herdr: HerdrPort, replies: ReplyReader, clock: Clock,
                 state_folder: Path, settings: Settings, secrets: Iterable[str] = ()) -> None:
        self._herdr, self._replies, self._clock = herdr, replies, clock
        self.pairing = Pairing(state_folder, clock)
        self.running = True
        self._settings = settings
        self._numbers = Numbers(state_folder)
        self._mutes = Mutes(state_folder)
        self._quota = Quota(state_folder, clock)
        self._outbox = Outbox(zalo, self.pairing, self._quota, clock, secrets)
        self._turns = Turns()
        self._look_again: datetime | None = None    # set when Herdr could not be asked
        self._one_at_a_time = asyncio.Lock()
        self._current: int | None = None            # not saved: after a restart the owner chooses again
        self._told_old: datetime | None = None      # when the owner last heard that a message was too old

    async def on_message(self, message: ZaloMessage) -> None:
        async with self._one_at_a_time:
            sent = self._quota.sent
            await self._message(message)
            await self._warn_when_tight(sent)

    async def on_event(self, event: HerdrEvent) -> None:
        async with self._one_at_a_time:
            if self.running:
                await self._look(event)

    async def on_time(self) -> None:
        """What has to happen because time has passed."""
        async with self._one_at_a_time:
            if not self.running:
                return
            now = self._clock.now()
            if self._look_again is not None:
                if now < self._look_again:
                    return
                await self._look()
            if self._turns.due(now) and not self._outbox.paused:
                sent = self._quota.sent
                await self._tell_finished()
                await self._warn_when_tight(sent)

    async def _message(self, message: ZaloMessage) -> None:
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
        self._outbox.resume()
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
                           "arrive with it. Send again what you still want.") is not Sent.NOTHING:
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
                await self._choose(command.number)
            case "last":
                await self._last(command)
            case "mute" | "unmute":
                await self._mute(command)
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
        lines = [f"{number}  {self._name(agent)} - {_state(agent)}"
                 + (" (muted)" if number in self._mutes.agents else "") for number, agent in agents.items()]
        lines.append(f"Current: {self._current if self._current in agents else 'none'}")
        if self._mutes.all:
            lines.append('Muted: you only get answers. Write "unmute" to change that.')
        await self._say("\n".join(lines))

    async def _choose(self, number: int) -> None:
        agent = await self._agent(number)
        self._current = number
        start = f"Now on {self._label(number, agent)} ({_state(agent)})."
        what, text = await self._reply_of(agent)
        if not text:
            await self._say(start)
            return
        await self._say(self._with_reply(f"{start} {what}", text, number), notice=f"{start} {REFUSED}")

    async def _last(self, command: Command) -> None:
        number = self._number_for(command)
        agent = await self._agent(number)
        label = self._label(number, agent)
        what, text = await self._reply_of(agent)
        if not text:
            waiting = f', is waiting for you. Write "show {number}" to see what it asks.'
            raise CannotDo(f"There is no reply to show. {label}{waiting}" if agent.state == "blocked" else
                           f"There is no reply to show from {label}.")
        start = f"{what} of {label}:"
        notice = f"{what} of {label}: {REFUSED}"
        if _fits(start, text):
            await self._say(f"{start}\n{text}", notice)
        elif await self._outbox.send_file(f"reply-{number}.txt", text, f"{what} of {label}", notice) is Sent.NOTHING:
            raise CannotDo(f"The reply of {label}, is too long for a message, and Zalo did not take the file.")

    async def _mute(self, command: Command) -> None:
        number, muted = command.number, command.kind == "mute"
        label = "" if number is None else self._label(number, await self._agent(number))
        try:
            self._mutes.set(number, muted)
        except OSError as error:
            log.error("What is muted can't be saved: %s", type(error).__name__)
            raise CannotDo("That can't be saved on the PC. Nothing was changed.") from None
        if muted:
            await self._say(f'Muted: no "finished" messages of {label}.' if label else
                            'Muted: you only get answers. No agent can tell you that it waits. Write "unmute" to '
                            "change that.")
            return
        still = "" if not self._mutes.all else ' Everything is still muted: write "unmute".'
        if number is None and self._mutes.agents:
            still = f" Still muted: {', '.join(map(str, sorted(self._mutes.agents)))}."
        await self._say((f"Unmuted {label}." if label else "Unmuted.") + still)

    async def _look(self, event: HerdrEvent | None = None) -> None:
        """Take note of what the agents do now."""
        now = self._clock.now()
        try:
            agents = await self._agents()
        except CannotDo:                            # already logged; nobody asked, so nobody is told
            self._look_again = now + LOOK_AGAIN
            return
        self._look_again = None
        self._turns.look(agents, event, now)

    async def _tell_finished(self) -> None:
        await self._look()
        if self._look_again is not None:
            return
        agents = await self._agents()
        for number in self._turns.due(self._clock.now()):
            if number in agents:
                await self._tell_finish_of(number, agents[number])

    async def _tell_finish_of(self, number: int, agent: Agent) -> None:
        if self.pairing.owner() is None or self._mutes.silences_finish_of(number) \
                or not self._quota.allows_finish_of(number):
            self._turns.close(number)
            return
        what, text = await self._reply_of(agent)
        if text and self._turns.is_repeat(number, text):
            self._turns.close(number, text)
            return
        start = f"{self._label(number, agent)}, finished."
        message = self._with_reply(f"{start} {what}", text, number) if text else f"{start} Its reply can't be read."
        if await self._say(message, notice=f"{start} {REFUSED}") is Sent.NOTHING \
                and self._turns.try_later(number, self._clock.now()):
            return
        self._turns.close(number, text)

    async def _warn_when_tight(self, sent_before: int) -> None:
        """Once a month, right after a message that Zalo accepted."""
        if self.running and self._quota.sent != sent_before and self._quota.warning_is_due and not self._mutes.all:
            if await self._say(f"{TIGHT} of about 3000 messages are used this month. From now on you only hear that "
                               "an agent has finished when you sent it something from here. Requests still "
                               "come.") is not Sent.NOTHING:
                self._quota.warned()

    async def _reply_of(self, agent: Agent) -> tuple[str, str]:
        """What it is, and the text, masked; "" when there is nothing to show. A dialog on the screen
        is not shown here: its text belongs to a request."""
        text = self._outbox.clean(self._replies.last_reply(agent) or "").strip()
        if text:
            return "Last reply", text
        if agent.state == "blocked":
            return "", ""
        try:
            screen = self._outbox.clean(await self._herdr.read_screen(agent.pane_id))
        except HerdrError as error:
            log.error("Herdr did not read a screen: %s", error)
            return "", ""
        lines = [line.rstrip() for line in screen.strip().split("\n")]
        return "The end of the screen", ending("\n".join(lines[-SCREEN_LINES:]), LONGEST - 200)

    def _with_reply(self, start: str, text: str, number: int) -> str:
        """In at most two messages; of a longer reply the ending, in one."""
        if _fits(start, text):
            return f"{start}:\n{text}"
        start += f' is long, this is how it ends. Write "last {number}" for all of it:\n'
        return start + ending(text, LONGEST - len(start))

    async def _prompt(self, command: Command) -> None:
        number = self._number_for(command)
        agent = await self._agent(number)
        label = self._label(number, agent)
        waiting = f'Not sent: {label}, is waiting for you. Write "show {number}" to see what it asks.'
        if agent.state == "blocked":
            raise CannotDo(waiting)
        try:
            await self._herdr.prompt(agent.pane_id, command.text)
        except AgentBlocked:
            raise CannotDo(waiting) from None
        except HerdrError as error:
            raise _failed(label, error) from None
        self._quota.prompted(number)
        self._turns.prompted(number)
        await self._say(f"Sent to {label}.")

    async def _esc(self, command: Command) -> None:
        """In a dialog `esc` is an answer, and an idle agent can open a menu on it. So it is only
        pressed while a turn runs."""
        number = self._number_for(command)
        agent = await self._agent(number)
        label = self._label(number, agent)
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

    async def _say(self, text: str, notice: str | None = None) -> Sent:
        """Send a text to the owner, and to nobody else. `notice` replaces it when Zalo refuses its words."""
        return await (self._outbox.send(text) if notice is None else self._outbox.send(text, notice))

    def _label(self, number: int, agent: Agent) -> str:
        return f"{number}, {self._name(agent)}"

    def _name(self, agent: Agent) -> str:
        """On one line and not too long, as names can come from the title of a terminal. Masked before
        it is cut."""
        name = " ".join(self._outbox.clean(agent.name).split()) or "(no name)"
        return name if len(name) <= LONGEST_NAME else name[:LONGEST_NAME - 3] + "..."


def _failed(label: str, error: HerdrError) -> CannotDo:
    if isinstance(error, AgentGone):
        return CannotDo(f"Not sent: {label}, is gone.")
    log.error("Herdr did not take a prompt or a key: %s", error)
    return CannotDo(f"Herdr reported a problem with {label}. It may not have arrived. Check before you send it again.")


def _state(agent: Agent) -> str:
    return "WAITING FOR YOU" if agent.state == "blocked" else agent.state


def _fits(start: str, text: str) -> bool:
    return len(start) + 2 + len(text) <= LONGEST_REPLY
