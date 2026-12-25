"""What a message from the owner asks for."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

HELP = """\
list - the agents and their numbers
2 - choose agent 2; what you write next goes to it
2: text - send a text to agent 2 only
esc, esc 2 - interrupt the agent
shutdown - stop the bridge; it can only be started again on the PC
help - this list"""

ALONE = {"help", "shutdown", "list"}
WITH_NUMBER = {"esc", "last", "show", "mute", "unmute"}         # the number may be left out

# A longer number is not an agent's, but text.
NUMBER = "([0-9]{1,6})"
CHOICE = re.compile(NUMBER)
WORD = re.compile(rf"([a-z]+)(?:\s+{NUMBER})?", re.IGNORECASE)
ADDRESSED = re.compile(rf"{NUMBER}\s*:(.*)", re.DOTALL)
# Also with quotes around it, or with the code stuck to the word.
ANSWER = re.compile(r"\W*(yes|no|pick)([^\w-].*|[\W_]*[a-z0-9]{4}(\s+[0-9]+)?\W*|\W*)", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class Command:
    """`kind` is one of the command words, or:

    - "choose": make agent `number` the current one
    - "prompt": send `text` to agent `number`, or to the current one when that is None
    - "answer": starts with yes, no or pick, so it may be meant for a request
    - "shell": a prompt that Claude Code would run as a shell command
    - "unclear": may or may not name an agent, such as "10:30 is fine"
    - "empty": no text"""

    kind: str
    number: int | None = None
    text: str = ""


def parse(message: str) -> Command:
    """A command counts only as the whole message."""
    text = _clean(message)
    word = WORD.fullmatch(text)
    if word:
        name, number = word[1].lower(), word[2]
        if name in WITH_NUMBER or (name in ALONE and number is None):
            return Command(name, int(number) if number else None)
    if CHOICE.fullmatch(text):
        return Command("choose", int(text))
    addressed = ADDRESSED.fullmatch(text)
    if addressed:
        if re.match(r"\d", addressed[2]) or not addressed[2].strip():
            return Command("unclear")
        return _prompt(int(addressed[1]), addressed[2].strip())
    if ANSWER.fullmatch(text):
        return Command("answer")
    return _prompt(None, text)


def _prompt(number: int | None, text: str) -> Command:
    if not text:
        return Command("empty")
    return Command("shell" if text[0] in "!\uff01" else "prompt", number, text)


def _clean(text: str) -> str:
    """Without control characters, which a terminal could take for keys, and without invisible
    characters at the ends, which could hide what the text starts with."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = "".join(char for char in text if char == "\n" or unicodedata.category(char) != "Cc")
    start = next((index for index, char in enumerate(text) if not _is_blank(char)), len(text))
    return text[start:].rstrip()


def _is_blank(char: str) -> bool:
    return char.isspace() or unicodedata.category(char) == "Cf"
