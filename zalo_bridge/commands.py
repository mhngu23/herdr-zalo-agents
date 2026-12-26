"""What a message from the owner asks for."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from zalo_bridge.dialogs import is_blank

HELP = """\
list - the agents and their numbers
2 - choose agent 2; what you write next goes to it
2: text - send a text to agent 2 only
last, last 2 - the last reply again
show, show 2 - what the agent asks, with a new code
yes CODE - allow it this once
no CODE - refuse it
pick CODE 2 - choose option 2 of a question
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
# Only these are taken as an answer. Everything else that looks like one gets a hint.
ALLOW_OR_REFUSE = re.compile(r"(yes|no)\s+([a-z0-9]{4})", re.IGNORECASE)
PICK = re.compile(r"pick\s+([a-z0-9]{4})\s+([0-9]{1,2})", re.IGNORECASE)
# The word alone, or with one short token that may be a code, also a mistyped one or stuck to the word.
# Also with quotes around it. Longer texts are ordinary ones: "no, use the other file".
CODE = r"[^\W_](?:\S{0,4}[^\W_])?"
ANSWER = re.compile(rf"\W*(?:(?:yes|no|pick)(?:[\W_]+{CODE})?|(?:yes|no|pick)[a-z0-9]{{4}}"
                    rf"|pick[\W_]*{CODE}[\W_]+[0-9]+)\W*", re.IGNORECASE)

# Claude Code's own commands that change permissions, settings, tools, accounts or folders, open the
# session to other devices, send the conversation away, or end, rewind or leave it. "approvals" is Codex's.
FOR_THE_PC = """
    add-dir advisor agents allowed-tools app approvals auto-mode-setup background bg branch bug cd checkpoint chrome
    config continue desktop effort exit extra-usage fast feedback fewer-permission-prompts heapdump hooks ide import
    install-github-app install-slack-app keybindings keybindings-help login logout marketplace mcp memory model
    output-style permissions plugins privacy-settings project quit rate-limit-options rc reload-plugins reload-skills
    remote-control remote-env restart resume rewind sandbox settings setup-bedrock setup-vertex share skills statusline
    stop teleport terminal-setup theme tp trust tui undo update update-config upgrade usage-credits vim voice web-setup
""".split()
# Without a slash, and only as the whole text: Claude Code may take these for "/exit".
LEAVE = {"exit", "quit", ":q", ":q!", ":wq", ":wq!"}


@dataclass(frozen=True)
class Command:
    """`kind` is one of the command words, or:

    - "choose": make agent `number` the current one
    - "prompt": send `text` to agent `number`, or to the current one when that is None
    - "yes", "no", "pick": the answer to the request with this `code`; "pick" has the option in `number`
    - "answer": looks like an answer to a request, but isn't written as one
    - "shell": a prompt that Claude Code would run as a shell command
    - "for the pc": a command that changes Claude Code itself or leaves it
    - "unclear": may or may not name an agent, such as "10:30 is fine"
    - "empty": no text"""

    kind: str
    number: int | None = None
    text: str = ""
    code: str = ""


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
        rest = _trimmed(addressed[2])
        if re.match(r"\d", addressed[2]) or not rest:
            return Command("unclear")
        return _prompt(int(addressed[1]), rest)
    answer = ALLOW_OR_REFUSE.fullmatch(text)
    if answer:
        return Command(answer[1].lower(), code=answer[2].upper())
    pick = PICK.fullmatch(text)
    if pick:
        return Command("pick", int(pick[2]), code=pick[1].upper())
    if ANSWER.fullmatch(text):
        return Command("answer")
    return _prompt(None, text)


def _prompt(number: int | None, text: str) -> Command:
    if not text:
        return Command("empty")
    if unicodedata.normalize("NFKC", text[0]) == "!":       # also a wide or a small one
        return Command("shell", number, text)
    return Command("for the pc" if _is_for_the_pc(text) else "prompt", number, text)


def _is_for_the_pc(text: str) -> bool:
    """Also for the start of such a name, as Claude Code may complete it when enter is pressed."""
    text = "".join(char for char in text if char.isspace() or not is_blank(char)).strip().lower()
    if not text.startswith("/"):
        return text in LEAVE
    return any(command.startswith(text.split()[0][1:]) for command in FOR_THE_PC)


def _clean(text: str) -> str:
    """Without control characters, which a terminal could take for keys, and without invisible
    characters at the ends, which could hide a command."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = "".join(char for char in text if char == "\n" or unicodedata.category(char) != "Cc")
    return _trimmed(text)


def _trimmed(text: str) -> str:
    seen = [index for index, char in enumerate(text) if not is_blank(char)]
    return text[seen[0]:seen[-1] + 1] if seen else ""
