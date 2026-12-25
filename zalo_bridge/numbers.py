"""The number of each agent."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from zalo_bridge.state import read_json, write_json


class Numbers:
    """A number belongs to one of Herdr's terminals for good. Closed ones stay in the file, so that
    their numbers are never given to another agent."""

    def __init__(self, state_folder: Path) -> None:
        self._file = state_folder / "numbers.json"
        self._known: dict[str, int] | None = None

    def of(self, terminal_ids: Iterable[str]) -> dict[str, int]:
        """The number of each terminal; new ones get the next. Raises OSError when they can't be
        read or saved, and ValueError when the file is damaged."""
        if self._known is None:
            self._known = self._read()
        known = dict(self._known)
        for terminal_id in terminal_ids:
            if terminal_id not in known:
                known[terminal_id] = max(known.values(), default=0) + 1
        if known != self._known:
            write_json(self._file, known)
            self._known = known
        return known

    def _read(self) -> dict[str, int]:
        known = read_json(self._file) or {}
        numbers = list(known.values())
        if not all(type(number) is int and number > 0 for number in numbers) or len(set(numbers)) < len(numbers):
            raise ValueError(f"{self._file} is damaged")
        return known
