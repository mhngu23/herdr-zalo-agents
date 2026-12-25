"""What a message from the owner asks for."""

from __future__ import annotations

HELP = """\
help - this list
shutdown - stop the bridge; it can only be started again on the PC"""

WORDS = {"help", "shutdown"}


def kind_of(text: str) -> str:
    """The command a message is, or "text". A command counts only as the whole message."""
    word = text.strip().lower()
    return word if word in WORDS else "text"
