"""What a message from the owner asks for."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

HELP = """\
list - the agents and their numbers
2 - choose agent 2; what you write next goes to it
2: text - send a text to agent 2 only
last, last 2 - the last reply again
esc, esc 2 - interrupt the agent
mute 2, unmute 2 - no "finished" messages for agent 2, or have them again
mute, unmute - the same for everything you did not ask for
shutdown - stop the bridge; it can only be started again on the PC
help - this list"""

ALONE = {"help", "shutdown", "list"}
WITH_NUMBER = {"esc", "last", "show", "mute", "unmute"}         # the number may be left out

# A longer number is not an agent's, but text.
NUMBER = "([0-9]{1,6})"
CHOICE = re.compile(NUMBER)
WORD = re.compile(rf"([a-z]+)(?:\s+{NUMBER})?", re.IGNORECASE)
ADDRESSED = re.compile(rf"{NUMBER}\s*:(.*)", re.DOTALL)
# The word alone, or with one short token that may be a code, also a mistyped one or stuck to the word.
# Also with quotes around it. Longer texts are ordinary ones: "no, use the other file".
CODE = r"[^\W_](?:\S{0,4}[^\W_])?"
ANSWER = re.compile(rf"\W*(?:(?:yes|no|pick)(?:[\W_]+{CODE})?|(?:yes|no|pick)[a-z0-9]{{4}}"
                    rf"|pick[\W_]*{CODE}[\W_]+[0-9]+)\W*", re.IGNORECASE)

# Claude Code's own commands that change permissions, settings, tools, accounts or folders, open the
# session to other devices, or end or leave it. "approvals" is Codex's.
FOR_THE_PC = """
    add-dir advisor agents allowed-tools app approvals cd chrome config continue desktop effort exit extra-usage fast
    fewer-permission-prompts hooks ide install-github-app install-slack-app keybindings keybindings-help login logout
    marketplace mcp memory model output-style permissions plugins privacy-settings quit rc reload-plugins
    remote-control remote-env resume sandbox settings setup-bedrock setup-vertex statusline teleport terminal-setup
    theme tp trust tui update-config upgrade usage-credits vim voice web-setup
""".split()


@dataclass(frozen=True)
class Command:
    """`kind` is one of the command words, or:

    - "choose": make agent `number` the current one
    - "prompt": send `text` to agent `number`, or to the current one when that is None
    - "answer": looks like an answer to a request
    - "shell": a prompt that Claude Code would run as a shell command
    - "for the pc": a slash command that changes Claude Code itself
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
    if text[0] in "!\uff01":
        return Command("shell", number, text)
    return Command("for the pc" if _is_for_the_pc(text) else "prompt", number, text)


def _is_for_the_pc(text: str) -> bool:
    """Also for the start of such a name, as Claude Code may complete it when enter is pressed."""
    if text[0] != "/":
        return False
    name = "".join(char for char in text.split()[0][1:] if unicodedata.category(char) != "Cf").lower()
    return any(command.startswith(name) for command in FOR_THE_PC)


def _clean(text: str) -> str:
    """Without control characters, which a terminal could take for keys, and without invisible
    characters at the ends, which could hide what the text starts with."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = "".join(char for char in text if char == "\n" or unicodedata.category(char) != "Cc")
    start = next((index for index, char in enumerate(text) if not _is_blank(char)), len(text))
    return text[start:].rstrip()


def _is_blank(char: str) -> bool:
    return char.isspace() or unicodedata.category(char) == "Cf"
