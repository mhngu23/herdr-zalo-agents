"""How many messages went out this month, and for which agents once it gets tight."""

from __future__ import annotations

import logging
from datetime import timedelta, timezone
from pathlib import Path

from zalo_bridge.ports import Clock
from zalo_bridge.state import read_json, write_json

log = logging.getLogger(__name__)

VIETNAM = timezone(timedelta(hours=7))
TIGHT = 2400        # of the 3000 messages a month in Zalo's free plan


class Quota:
    """Zalo doesn't document when its month starts, so the calendar month in Vietnam is a guess."""

    def __init__(self, state_folder: Path, clock: Clock) -> None:
        self._file = state_folder / "quota.json"
        self._clock = clock
        self._month = self._this_month()
        self._sent = 0
        self._warned = False
        self._prompted: set[int] = set()
        try:
            data = read_json(self._file)
            if data is not None:
                self._take(data)
        except (OSError, ValueError, KeyError, TypeError) as error:
            log.error("%s can't be read (%s). The messages of this month are counted from %d.", self._file,
                      type(error).__name__, TIGHT)
            self._sent, self._warned, self._prompted = TIGHT, False, set()

    @property
    def sent(self) -> int:
        self._start_month()
        return self._sent

    def count(self) -> None:
        """One message was accepted by Zalo."""
        self._start_month()
        self._sent += 1
        self._save()

    def prompted(self, number: int) -> None:
        """The owner sent agent `number` a prompt from Zalo."""
        self._start_month()
        if number not in self._prompted:
            self._prompted.add(number)
            self._save()

    def allows_finish_of(self, number: int) -> bool:
        self._start_month()
        return self._sent < TIGHT or number in self._prompted

    @property
    def warning_is_due(self) -> bool:
        self._start_month()
        return self._sent >= TIGHT and not self._warned

    def warned(self) -> None:
        self._warned = True
        self._save()

    def _take(self, data: dict) -> None:
        month, sent, warned, prompted = data["month"], data["sent"], data["warned"], data["prompted"]
        if not (isinstance(month, str) and type(sent) is int and sent >= 0 and type(warned) is bool
                and isinstance(prompted, list) and all(type(number) is int for number in prompted)):
            raise ValueError("damaged")
        self._month, self._sent, self._warned, self._prompted = month, sent, warned, set(prompted)

    def _this_month(self) -> str:
        return self._clock.now().astimezone(VIETNAM).strftime("%Y-%m")

    def _start_month(self) -> None:
        month = self._this_month()
        if month != self._month:
            self._month, self._sent, self._warned, self._prompted = month, 0, False, set()

    def _save(self) -> None:
        try:
            write_json(self._file, {"month": self._month, "sent": self._sent, "warned": self._warned,
                                    "prompted": sorted(self._prompted)})
        except OSError as error:
            log.error("The message count can't be saved (%s). It goes on until the bridge stops.",
                      type(error).__name__)
