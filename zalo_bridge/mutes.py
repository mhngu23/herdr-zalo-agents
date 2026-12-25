"""What the owner silenced."""

from __future__ import annotations

import logging
from pathlib import Path

from zalo_bridge.state import read_json, write_json

log = logging.getLogger(__name__)


class Mutes:
    """`all` silences everything the owner didn't ask for; `agents` only the finish messages of those."""

    def __init__(self, state_folder: Path) -> None:
        self._file = state_folder / "mutes.json"
        self.all = False
        self.agents: frozenset[int] = frozenset()
        try:
            data = read_json(self._file)
            if data is not None:
                self._take(data)
        except (OSError, ValueError, KeyError, TypeError) as error:
            # Not the other way round: a request that nobody hears of would wait for hours.
            log.error("%s can't be read (%s), so nothing is muted.", self._file, type(error).__name__)

    def silences_finish_of(self, number: int) -> bool:
        return self.all or number in self.agents

    def set(self, number: int | None, muted: bool) -> None:
        """For agent `number`, or for everything when that is None. Raises OSError when it can't be
        saved, and then nothing has changed."""
        everything, agents = self.all, self.agents
        if number is None:
            everything = muted
        else:
            agents = agents | {number} if muted else agents - {number}
        write_json(self._file, {"all": everything, "agents": sorted(agents)})
        self.all, self.agents = everything, agents

    def _take(self, data: dict) -> None:
        everything, agents = data["all"], data["agents"]
        if not (type(everything) is bool and isinstance(agents, list)
                and all(type(number) is int for number in agents)):
            raise ValueError("damaged")
        self.all, self.agents = everything, frozenset(agents)
