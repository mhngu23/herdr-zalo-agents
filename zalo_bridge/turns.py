"""When an agent has finished."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from zalo_bridge.ports import Agent, HerdrEvent, StateChanged

# How long an agent has to stay in a state. Herdr sees a working agent as idle for a second or two
# now and then, and a reply has to be on the disk before it is read.
SETTLE = {"done": timedelta(seconds=1.5), "idle": timedelta(seconds=5)}
QUICK = timedelta(seconds=5)
RETRY_AFTER = [timedelta(minutes=minutes) for minutes in (1, 5, 15, 60)]


@dataclass
class Turn:
    state: str
    state_change: int
    open: bool                      # worked since the last finish
    since: datetime                 # when that work was first seen, and when it stopped
    ended: datetime | None = None
    due: datetime | None = None     # when to tell the owner
    tries: int = 0
    told: str | None = None         # the reply of the last finish


class Turns:
    """The turns by agent number. Agents that had finished when first seen are left alone."""

    def __init__(self) -> None:
        self._turns: dict[int, Turn] = {}

    def look(self, agents: Mapping[int, Agent], event: HerdrEvent | None, now: datetime) -> None:
        """`agents` is what Herdr says now. The event is only a reason to look: it may be old."""
        self._turns = {number: turn for number, turn in self._turns.items() if number in agents}
        for number, agent in agents.items():
            working = agent.state == "working"
            turn = self._turns.get(number)
            if turn is None:
                turn = self._turns[number] = Turn(agent.state, agent.state_change,
                                                  working or agent.state == "blocked", now)
            elif working or _missed_work(turn, agent, event):
                if not turn.open:
                    turn.open, turn.since = True, now
                turn.tries = 0
            turn.state, turn.state_change = agent.state, agent.state_change
            if agent.state not in SETTLE:
                turn.due = None
                turn.ended = None if working else turn.ended
            elif turn.open and turn.tries == 0:
                turn.ended = turn.ended or now
                due = now + SETTLE[agent.state]
                turn.due = min(turn.due or due, due)

    def due(self, now: datetime) -> list[int]:
        return sorted(number for number, turn in self._turns.items() if turn.due and turn.due <= now)

    def is_repeat(self, number: int, reply: str) -> bool:
        """The same reply after hardly any work: the state only flickered."""
        turn = self._turns[number]
        return reply == turn.told and turn.ended is not None and turn.ended - turn.since < QUICK

    def close(self, number: int, reply: str | None = None) -> None:
        """The owner was told, or needn't be."""
        turn = self._turns[number]
        turn.open, turn.due, turn.ended, turn.tries, turn.told = False, None, None, 0, reply

    def try_later(self, number: int, now: datetime) -> bool:
        """False when it was tried often enough."""
        turn = self._turns[number]
        if turn.tries == len(RETRY_AFTER):
            return False
        turn.due = now + RETRY_AFTER[turn.tries]
        turn.tries += 1
        return True

    def prompted(self, number: int) -> None:
        """The owner sent a prompt, so that even the same reply is a new one."""
        if number in self._turns:
            self._turns[number].told = None


def _missed_work(turn: Turn, agent: Agent, event: HerdrEvent | None) -> bool:
    """It worked and stopped again since the last look."""
    if agent.state_change == turn.state_change:
        return False
    if agent.state == "done" and turn.state in ("done", "idle"):
        return True
    return isinstance(event, StateChanged) and event.pane_id == agent.pane_id and event.state == "working"
