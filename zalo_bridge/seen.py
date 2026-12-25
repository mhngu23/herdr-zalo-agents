"""Which Zalo messages were handled already."""

from __future__ import annotations

import logging
from pathlib import Path

from zalo_bridge.state import read_json, write_json

log = logging.getLogger(__name__)

MOST = 500


class Seen:
    """Zalo has no way to say that a message was taken, so it may deliver one again. Kept on the disk,
    or a "shutdown" delivered again would also stop the next start."""

    def __init__(self, state_folder: Path) -> None:
        self._file = state_folder / "seen.json"
        try:
            ids = (read_json(self._file) or {}).get("ids", [])
        except (OSError, ValueError) as error:
            log.error("%s can't be read (%s). A message that Zalo delivers again may be done again.", self._file,
                      type(error).__name__)
            ids = []
        self._ids = [one for one in ids if isinstance(one, str)] if isinstance(ids, list) else []

    def is_new(self, message_id: str) -> bool:
        """True once for each message. It counts as handled from now on."""
        if message_id in self._ids:
            return False
        self._ids = [*self._ids, message_id][-MOST:]
        try:
            write_json(self._file, {"ids": self._ids})
        except OSError as error:
            log.error("%s can't be saved (%s).", self._file, type(error).__name__)
        return True
