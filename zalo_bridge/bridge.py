"""Every decision of the bridge. It makes no network call itself, only through its ports."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from zalo_bridge import commands
from zalo_bridge.codes import BadCode, Codes, Request
from zalo_bridge.commands import Command
from zalo_bridge.dialogs import Dialog, cells, find_dialog, has_draft, input_line, without_colours
from zalo_bridge.mask import tidy
from zalo_bridge.mutes import Mutes
from zalo_bridge.numbers import Numbers
from zalo_bridge.outbox import LONGEST, Outbox, Sent, ending
from zalo_bridge.pairing import Pairing
from zalo_bridge.ports import (Agent, AgentBlocked, AgentGone, Clock, HerdrError, HerdrEvent, HerdrPort, ReplyReader,
                               ZaloMessage, ZaloPort)
from zalo_bridge.quota import TIGHT, Quota
from zalo_bridge.settings import Settings
from zalo_bridge.turns import RETRY_AFTER, Turns
from zalo_bridge.waits import AGAIN, Waits

log = logging.getLogger(__name__)

OLDEST = timedelta(minutes=2)
LONGEST_REPLY = 2 * LONGEST         # with the line above it: two messages
LONGEST_NAME = 40
LONGEST_FULL_NAME = 200            # when a shorter one could be another agent's
SCREEN_LINES = 30
LOOK_AGAIN = timedelta(seconds=15)  # after Herdr could not be reached
CLAUDE = "claude"
UNSEEN = "?"                        # told that it waits, but not for what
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
        self._waits = Waits()
        self._codes = Codes(clock)
        # Replies of which the end did not arrive, by agent number: the agent's label, when to say so, and how
        # often that was tried.
        self._cut: dict[int, tuple[str, datetime, int]] = {}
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
            if self._outbox.paused:
                return
            sent = self._quota.sent
            if self._waits.due(now):
                await self._tell_requests()
            if self._turns.due(now):
                await self._tell_finished()
            await self._tell_cut(now)
            await self._warn_when_tight(sent)

    async def _message(self, message: ZaloMessage) -> None:
        if not self.running or not message.private:
            return
        owner = self.pairing.owner()
        if owner is None:
            if self._is_recent(message) and self.pairing.try_code(message):
                self._current = None
                self._cut.clear()
                self._codes.cancel_all("belongs to an earlier pairing")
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
            case "show":
                await self._show(command)
            case "yes" | "no" | "pick":
                await self._answer(command)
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
        lines = [f"{number}  {agent.name} - {_state(agent)}"
                 + (" (muted)" if number in self._mutes.agents else "") for number, agent in agents.items()]
        lines.append(f"Current: {self._current if self._current in agents else 'none'}")
        if self._mutes.all:
            lines.append('Muted: you only get answers. Write "unmute" to change that.')
        await self._say("\n".join(lines))

    async def _choose(self, number: int) -> None:
        agent = await self._agent(number)
        self._current = number
        state = "WAITING FOR YOU" if await self._is_waiting(agent) else agent.state
        start = f"Now on {_label(number, agent)} ({state})."
        what, text = await self._reply_of(agent)
        if not text:
            await self._say(start)
            return
        await self._say_reply(number, agent, self._with_reply(f"{start} {what}", text, number), f"{start} {REFUSED}")

    async def _last(self, command: Command) -> None:
        number = self._number_for(command)
        agent = await self._agent(number)
        label = _label(number, agent)
        what, text = await self._reply_of(agent)
        if not text:
            waiting = f', is waiting for you. Write "show {number}" to see what it asks.'
            raise CannotDo(f"There is no reply to show. {label}{waiting}" if await self._is_waiting(agent) else
                           f"There is no reply to show from {label}.")
        start = f"{what} of {label}:"
        notice = f"{what} of {label}: {REFUSED}"
        if _fits(start, text):
            await self._say_reply(number, agent, f"{start}\n{text}", notice)
        elif await self._outbox.send_file(f"reply-{number}.txt", text, f"{what} of {label}", notice) is Sent.NOTHING:
            raise CannotDo(f"The reply of {label}, is too long for a message, and Zalo did not take the file.")

    async def _mute(self, command: Command) -> None:
        number, muted = command.number, command.kind == "mute"
        label = "" if number is None else _label(number, await self._agent(number))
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
        self._waits.look(agents, now)

    async def _tell_finished(self) -> None:
        await self._look()
        if self._look_again is not None:
            return
        agents = await self._agents()
        for number in self._turns.due(self._clock.now()):
            if number in agents:
                await self._tell_finish_of(number, agents[number])

    async def _tell_finish_of(self, number: int, agent: Agent) -> None:
        dialog, unreadable = None, False
        try:
            dialog = await self._dialog_of(agent)
        except AgentGone:
            self._turns.close(number)
            return
        except HerdrError as error:
            # Such as while the pane is scrolled up on the PC. A dialog there is told once it can be read.
            log.error("Herdr did not read a screen: %s", error)
            unreadable = True
        if dialog is not None:
            self._turns.close(number)
            await self._tell_request_of(number, agent, dialog)
            return
        if self.pairing.owner() is None or self._mutes.silences_finish_of(number) \
                or not self._quota.allows_finish_of(number):
            self._turns.close(number)
            return
        no_reply = self._replies.last_reply(agent) == ""        # such as after "no" or `esc`
        what, text = ("", "") if no_reply else await self._reply_of(agent)
        if (text or no_reply) and self._turns.is_repeat(number, text):
            self._turns.close(number, text)
            return
        start = f"{_label(number, agent)}, finished."
        if no_reply:
            message = f"{_label(number, agent)}, stopped without a reply."
        else:
            message = self._with_reply(f"{start} {what}", text, number) if text else \
                f"{start} Its {'screen' if unreadable else 'reply'} can't be read."
        if await self._say_reply(number, agent, message, f"{start} {REFUSED}") is Sent.NOTHING \
                and self._turns.try_later(number, self._clock.now()):
            return
        self._turns.close(number, text)

    async def _tell_cut(self, now: datetime) -> None:
        for number, (label, due, tries) in list(self._cut.items()):
            if due > now:
                continue
            if await self._say(f'The end of the last reply of {label}, did not arrive. Write "last {number}" to get it '
                               "again.") is Sent.NOTHING and tries < len(RETRY_AFTER):
                self._cut[number] = label, now + RETRY_AFTER[tries], tries + 1
            else:
                del self._cut[number]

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
        try:
            screen = await self._herdr.read_screen(agent.pane_id)
        except HerdrError as error:
            log.error("Herdr did not read a screen: %s", error)
            return "", ""
        if agent.state == "blocked" or _dialog_in(screen, agent) is not None:
            return "", ""
        width = max(map(cells, screen.split("\n")))
        box = input_line(screen)
        if box is not None:
            screen = "\n".join(screen.split("\n")[:box])
        lines = [line.rstrip() for line in self._outbox.clean_screen(screen, width).strip().split("\n")]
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
        label = _label(number, agent)
        waiting = f'Not sent: {label}, is waiting for you. Write "show {number}" to see what it asks.'
        screen = await self._check_that_it_takes_input(agent, label, waiting, "Not sent")
        if agent.kind == CLAUDE and has_draft(screen):
            raise CannotDo(f"Not sent: there is already a text in the input line of {label}, and yours would be "
                           "joined to it. Send or delete it on the PC.")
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
        label = _label(number, agent)
        if agent.state not in ("working", "blocked"):
            raise CannotDo(f"Not interrupted: {label}, is not working ({agent.state}).")
        await self._check_that_it_takes_input(
            agent, label, f'Not interrupted: {label}, is waiting for you, and esc would answer it. Write '
                          f'"show {number}" to see what it asks.', "Not interrupted")
        try:
            await self._herdr.press_esc(agent.pane_id)
        except AgentGone as error:
            raise _failed(label, error, "Not interrupted") from None
        except HerdrError as error:
            log.error("Herdr did not take a key: %s", error)
            raise CannotDo(f"Herdr reported a problem with {label}. It may not have been interrupted. Write "
                           f'"last {number}" to see what it does.') from None
        await self._say(f"Interrupted {label}.")

    async def _check_that_it_takes_input(self, agent: Agent, label: str, waiting: str, refused: str) -> str:
        """With a dialog on the screen, a text and the enter after it would answer that. `refused` starts
        the other reasons. Returns the screen, with its colours."""
        if agent.state == "blocked":
            raise CannotDo(waiting)
        try:
            coloured = await self._herdr.read_screen(agent.pane_id, colours=True)
        except AgentGone as error:
            raise _failed(label, error, refused) from None
        except HerdrError as error:
            log.error("Herdr did not read a screen: %s", error)
            raise CannotDo(f"{refused}: the screen of {label}, can't be read, so it may be waiting for "
                           "you.") from None
        screen = without_colours(coloured)
        if _dialog_in(screen, agent) is not None:
            raise CannotDo(waiting)
        if agent.kind == CLAUDE and input_line(screen) is None:
            raise CannotDo(f"{refused}: I don't see the input line on the screen of {label}. Look at it on the PC.")
        return coloured

    async def _dialog_of(self, agent: Agent) -> Dialog | None:
        return _dialog_in(await self._herdr.read_screen(agent.pane_id), agent)

    async def _is_waiting(self, agent: Agent) -> bool:
        try:
            return agent.state == "blocked" or await self._dialog_of(agent) is not None
        except HerdrError as error:
            log.error("Herdr did not read a screen: %s", error)
            return False

    async def _tell_requests(self) -> None:
        await self._look()
        if self._look_again is not None:
            return
        agents = await self._agents()
        for number in self._waits.due(self._clock.now()):
            if number in agents:
                await self._look_for_a_request(number, agents[number])

    async def _look_for_a_request(self, number: int, agent: Agent) -> None:
        now = self._clock.now()
        try:
            dialog = await self._dialog_of(agent)
        except HerdrError as error:
            log.error("Herdr did not read a screen: %s", error)
            self._waits.look_again(number, now + LOOK_AGAIN)
            if agent.state == "blocked" and not self._waits.knows_something(number):
                await self._tell_that_it_waits(number, agent, "its screen can't be read")
            return
        if dialog is not None:
            await self._tell_request_of(number, agent, dialog)
        elif agent.state == "blocked":
            self._waits.look_again(number, now + AGAIN)
            if self._waits.nothing_there(number):
                await self._tell_that_it_waits(number, agent, "I don't see on its screen what for")
        else:
            self._waits.look_again(number, None)

    async def _tell_that_it_waits(self, number: int, agent: Agent, why: str) -> None:
        if not self._may_tell_requests():
            return
        if await self._say(f"{_label(number, agent)}, is waiting for you, but {why}. Look at it on the "
                           "PC.") is Sent.NOTHING:
            self._waits.not_sent(number, self._clock.now())
        else:
            self._waits.told(number, UNSEEN)

    async def _tell_request_of(self, number: int, agent: Agent, dialog: Dialog) -> None:
        self._waits.look_again(number, self._clock.now() + AGAIN)
        if self._may_tell_requests() and not self._waits.knows(number, dialog.subject) \
                and not await self._send_request(number, agent, dialog):
            self._waits.not_sent(number, self._clock.now())

    def _may_tell_requests(self) -> bool:
        """Muting one agent is only for its finish messages."""
        return self.pairing.owner() is not None and not self._mutes.all

    async def _show(self, command: Command) -> None:
        number = self._number_for(command)
        agent = await self._agent(number)
        label = _label(number, agent)
        try:
            dialog = await self._dialog_of(agent)
        except AgentGone as error:
            raise _failed(label, error) from None
        except HerdrError as error:
            log.error("Herdr did not read a screen: %s", error)
            raise CannotDo(f"The screen of {label}, can't be read now.") from None
        if dialog is not None:
            await self._send_request(number, agent, dialog)
        elif agent.state == "blocked":
            raise CannotDo(f"{label}, is waiting for you, but I don't see on its screen what for. Look at it on "
                           "the PC.")
        else:
            raise CannotDo(f"{label}, asks nothing now ({agent.state}).")

    async def _send_request(self, number: int, agent: Agent, dialog: Dialog) -> bool:
        """With a new code. The code works only after Zalo took all of the request."""
        code = self._codes.new(number)
        yes, options, doubt = dialog.yes, tuple(dialog.options), dialog.doubt
        if agent.state != "blocked" and not doubt:
            yes, options, doubt = None, (), "Herdr doesn't say that it waits"
        asks = {"permission": "asks for permission", "question": "has a question"}
        start = f"{_label(number, agent)}, {asks.get(dialog.kind, 'is waiting for you')}"
        shown = self._outbox.clean_screen(dialog.shown, dialog.width)
        request = Request(number, agent.terminal_id, agent.state, agent.state_change, dialog, yes, options, doubt)
        message = f"{start}:\n{shown}\n\n{_answers(request, code)}"
        # What looks like a secret can be a part of the command. Some are only seen with the words around them.
        if shown != tidy(dialog.shown) or self._outbox.clean(message) != message:
            doubt = "something in it was masked, so you don't see all of it" + (f"; also, {doubt}" if doubt else "")
            request = replace(request, yes=None, options=(), doubt=doubt)
            message = f"{start}:\n{shown}\n\n{_answers(request, code)}"
        notice = f"{start}. {REFUSED}\n\n{_refusal(code, dialog)}"
        sent = Sent.ALL
        if len(message) > LONGEST_REPLY:
            sent = await self._outbox.send_file(f"request-{number}.txt", shown, start, notice)
            message = f"{start}. All that its screen shows is in the file.\n\n{_answers(request, code)}"
        if sent is Sent.ALL:
            sent = await self._say(message, notice)
        if sent is Sent.NOTICE:
            request = replace(request, yes=None, options=(), doubt="Zalo refused its text, so you have not seen it")
        elif sent is not Sent.ALL:
            return False
        self._codes.open(code, request)
        self._waits.told(number, dialog.subject)
        return True

    async def _answer(self, command: Command) -> None:
        """The only place where a dialog gets a key."""
        code = command.code
        try:
            request = self._codes.find(code)
        except BadCode as reason:
            raise CannotDo(f'Not sent, no key was pressed: {reason} "show 2" gives the request of agent 2 with a new '
                           'code; "2: yes" sends it a text.') from None
        number = request.number
        digit = self._digit_for(command, request)
        agent = await self._agent(number)
        label = _label(number, agent)
        try:
            dialog = await self._dialog_of(agent)
        except HerdrError as error:
            log.error("Herdr did not read a screen: %s", error)
            raise CannotDo(f"No key was pressed: the screen of {label}, can't be read now. The code still "
                           "works.") from None
        if (agent.terminal_id, agent.state, agent.state_change) != (
                request.terminal_id, request.state, request.state_change) or dialog != request.dialog:
            self._codes.close(code, "was for a request that is no longer there")
            raise CannotDo(f"No key was pressed: the request of {label}, has changed or was answered on the PC. Write "
                           f'"show {number}" to see what it asks now.')
        self._codes.close(code, "was used already")     # first, so that it can't be used twice
        try:
            if digit is None:
                await self._herdr.press_esc(agent.pane_id)
            else:
                await self._herdr.press_digit(agent.pane_id, digit)
        except AgentGone:
            raise CannotDo(f"No key was pressed: {label}, is gone.") from None
        except HerdrError as error:
            log.error("Herdr did not take a key: %s", error)
            raise CannotDo(f"Herdr reported a problem with {label}. Your answer may or may not have arrived. Write "
                           f'"show {number}" to see.') from None
        finally:
            self._waits.answered(number, self._clock.now())
        done = {"yes": "Allowed this once", "no": "Refused", "pick": f"Picked option {digit}"}[command.kind]
        await self._say(f"{done}: {label}.")

    def _digit_for(self, command: Command, request: Request) -> int | None:
        """The key for this answer; None stands for esc. Raises CannotDo when it wasn't offered."""
        if command.kind == "no":
            return None
        if command.kind == "yes" and request.yes is not None:
            return request.yes
        if command.kind == "pick" and command.number in request.options:
            return command.number
        if request.doubt:
            why = f"{request.doubt}. Answer on the PC, or refuse it"
        elif request.options:
            why = f'choose an option with "pick {command.code} N", N from 1 to {len(request.options)}, or refuse it'
        else:
            why = f'this one is answered with "yes {command.code}", or refuse it'
        raise CannotDo(f'No key was pressed: {why} with "no {command.code}".')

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
        hidden ones are left out here, and the names are made ready for the owner."""
        try:
            listed = await self._herdr.list_agents()
        except HerdrError as error:
            log.error("Herdr did not list the agents: %s", error)
            raise CannotDo("Herdr can't be reached on the PC. Nothing was done. Your agents may still be "
                           "running.") from None
        agents = {agent.terminal_id: agent for agent in listed if not self._settings.hides_agent(agent)}
        try:
            numbers = self._numbers.of(agents)
        except (OSError, ValueError) as error:
            log.error("The numbers of the agents can't be read or saved: %s", error)
            raise CannotDo("The numbers of the agents can't be read or saved on the PC. Nothing was done. "
                           "Look at the bridge there.") from None
        names = self._names(agents)
        return dict(sorted((numbers[terminal_id], replace(agent, name=names[terminal_id]))
                           for terminal_id, agent in agents.items()))

    def _names(self, agents: dict[str, Agent]) -> dict[str, str]:
        """Each agent's own name, with its project where that fits or another agent has the same name.
        Masked before it is cut."""
        own = {key: self._on_one_line(agent.name) or "(no name)" for key, agent in agents.items()}
        full = {key: own[key] if agent.project in ("", agent.name) else
                self._on_one_line(f"{agent.name} · {agent.project}") for key, agent in agents.items()}
        same_own = _alike(own, full)
        names = {key: full[key] if len(full[key]) <= LONGEST_NAME else
                 _shortened(full[key] if key in same_own else own[key]) for key in agents}
        still_alike = _alike(names, full)
        return {key: full[key][:LONGEST_FULL_NAME] if key in still_alike else names[key] for key in agents}

    def _on_one_line(self, name: str) -> str:
        return " ".join(self._outbox.clean(name).split())

    def _is_recent(self, message: ZaloMessage) -> bool:
        """A time in the future means that one of the clocks is wrong, so the real age is unknown."""
        return message.sent_at is not None and abs(self._clock.now() - message.sent_at) <= OLDEST

    async def _say_reply(self, number: int, agent: Agent, text: str, notice: str) -> Sent:
        """When only a part of it arrives, the owner hears of that as soon as Zalo takes it."""
        sent = await self._say(text, notice)
        if sent is Sent.PART:
            self._cut[number] = _label(number, agent), self._clock.now(), 0
        elif sent is not Sent.NOTHING:
            self._cut.pop(number, None)
        return sent

    async def _say(self, text: str, notice: str | None = None) -> Sent:
        """Send a text to the owner, and to nobody else. `notice` replaces it when Zalo refuses its words."""
        return await (self._outbox.send(text) if notice is None else self._outbox.send(text, notice))


def _label(number: int, agent: Agent) -> str:
    return f"{number}, {agent.name}"


def _alike(names: dict[str, str], full: dict[str, str]) -> set[str]:
    """The agents whose name another one has too, although their full names differ."""
    different = {(names[key].casefold(), full[key].casefold()) for key in names}
    count = Counter(name for name, _ in different)
    return {key for key, name in names.items() if count[name.casefold()] > 1}


def _shortened(name: str) -> str:
    """Without its middle: names often start or end alike."""
    if len(name) <= LONGEST_NAME:
        return name
    return f"{name[:20].rstrip()}...{name[23 - LONGEST_NAME:].lstrip()}"


def _failed(label: str, error: HerdrError, refused: str = "Not sent") -> CannotDo:
    if isinstance(error, AgentGone):
        return CannotDo(f"{refused}: {label}, is gone.")
    log.error("Herdr did not take a prompt: %s", error)
    return CannotDo(f"Herdr reported a problem with {label}. It may not have arrived. Check before you send it again.")


def _dialog_in(screen: str, agent: Agent) -> Dialog | None:
    return find_dialog(screen, claude=agent.kind == CLAUDE, blocked=agent.state == "blocked")


def _answers(request: Request, code: str) -> str:
    """What the owner can do. Only what is offered here is accepted."""
    if request.yes is not None:
        answer = f"yes {code} - allow it this once"
    elif request.options:
        answer = f"pick {code} 1 - choose option 1; you can pick 1 to {len(request.options)}"
    else:
        answer = f"You can only refuse it here: {request.doubt}. Anything else on the PC."
    return f"{answer}\n{_refusal(code, request.dialog)}"


def _refusal(code: str, dialog: Dialog) -> str:
    what = "cancel the question" if dialog.kind == "question" else "refuse it"
    return f"no {code} - {what}\nThe code works once, for 15 minutes."


def _state(agent: Agent) -> str:
    return "WAITING FOR YOU" if agent.state == "blocked" else agent.state


def _fits(start: str, text: str) -> bool:
    return len(start) + 2 + len(text) <= LONGEST_REPLY
