"""What an agent's screen asks the owner.

Built from recorded dialogs of Claude Code 2.1.358 (tests/dialogs). A dialog there starts with a
solid rule and ends at the bottom of the screen. What it asks about stands between two dashed rules.
Those rules start in the first column, and a command's own text never does. So text that imitates a
dialog can be told from the real one, as long as everything else is where it was in the recordings.
Whatever differs gets no "yes" and no "pick"."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field

SOLID, DASHED = re.compile("─{20,}"), re.compile("╌{20,}")
INPUT_TOP = re.compile("─{2,}(?:.*─)?")         # it can hold a name
CURSOR = "❯"

FROM_AN_AGENT = r"(?: · from the [\w-]{1,60} agent)?"
REPORT = "ctrl+x r to report unwanted prompt"
# The first line of a permission request, and the question that belongs to it.
PERMISSIONS = [(re.compile(rf" {title}{FROM_AN_AGENT}(?: {{2,}}{re.escape(REPORT)})?"), re.compile(question))
               for title, question in [("(?:Bash|PowerShell) command", r" Do you want to proceed\?"),
                                       ("Edit file", r" Do you want to make this edit to \S.*\?"),
                                       ("Create file", r" Do you want to create \S.*\?"),
                                       ("Fetch", r" Do you want to allow Claude to fetch this content\?")]]
PERMISSION_KEYS = {"tab to amend", "enter to confirm", REPORT}
CANCEL = "esc to cancel"
QUESTION_KEYS = f"  ↑/↓ to navigate · enter to select · {CANCEL}"
OWN_WORDS = "Type something else"

LIKE_AN_OPTION = re.compile(r"\s*(?:[❯›>]\s*)?[0-9]+[.)](?:\s|$)")
CHOSEN_OPTION = re.compile(r"\s*[❯›]\s*[0-9]+[.)]\s")
TICK_BOX = re.compile(r"\[.{0,2}\]|[☐☑☒]")
TICK = re.compile(rf"^\s*[❯›>]|{TICK_BOX.pattern}|[✓✔]")
MORE_IS_HIDDEN = re.compile(r"[↑↓]\s*[0-9]|[0-9]\s+(?:more|hidden|other|omitted|collapsed)\s+(?:line|row|char)"
                            r"|[0-9]\s+(?:lines?|rows?|char\w*)\s+(?:more|hidden|omitted|truncated|not shown)"
                            r"|\+\s*[0-9]+\s+lines?\b|ctrl\+\w to (?:expand|show|see|view)", re.IGNORECASE)

# Characters that show nothing, or only an empty place: those that Unicode lets a program ignore, and
# letters and signs without ink. Unusual spaces are not among them.
UNSEEN = ("\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u2800\u3164"
          "\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffc\U00016fe4\U0001bca0-\U0001bca3\U0001d159\U0001d173-\U0001d17a"
          "\U000e0000-\U000e0fff")
UNSEEN_CHAR = re.compile(f"[{UNSEEN}]")
COLOUR = re.compile(r"\x1b\[([0-9;:]*)m")
TERMINAL_CODE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")

UNKNOWN = "I don't fully recognise it"


@dataclass(frozen=True)
class Dialog:
    text: str                       # exactly as on the screen: the same text means the same dialog
    shown: str                      # the same for the owner, line by line, with short rules
    width: int                      # of the screen's part that it is drawn on
    kind: str = ""                  # "permission", "question", or "" when it may be anything
    subject: str = ""               # the part that differs when it asks something else
    yes: int | None = None          # the digit of the option that is exactly "Yes"
    options: dict[int, str] = field(default_factory=dict)       # what can be picked
    doubt: str = ""                 # why there is neither "yes" nor something to pick


class _Doubt(Exception):
    pass


def input_line(screen: str) -> int | None:
    """The row where Claude Code's input box starts, or None when there is none that takes a prompt.
    A dialog stands in its place. In shell mode the box starts with "!" and isn't found here."""
    lines = _lines(screen)
    bottom = max((row for row, line in enumerate(lines) if SOLID.fullmatch(line)), default=0)
    top = max((row for row, line in enumerate(lines[:bottom]) if INPUT_TOP.fullmatch(line)), default=None)
    if top is None:
        return None
    inside, below = lines[top + 1:bottom], lines[bottom + 1:]
    if not inside or not inside[0].startswith(CURSOR) or any(line and line[0] != " " for line in inside[1:]):
        return None
    return None if _looks_like_a_dialog(below) else top


def without_colours(screen: str) -> str:
    return TERMINAL_CODE.sub("", screen)


def has_draft(screen: str) -> bool:
    """Whether the input box holds a text that was not sent. Give it the screen with its colours: a hint
    of Claude Code there is dim, and a draft isn't. True as well when that isn't sure."""
    plain = without_colours(screen)
    top = input_line(plain)
    if top is None:
        return True
    lines = _lines(plain)
    bottom = next(row for row in range(top + 1, len(lines)) if SOLID.fullmatch(lines[row]))
    typed = _lines(_without_dim(screen))[top + 1:bottom]
    # An empty line after the first is a line break in a draft.
    return "".join(typed).removeprefix(CURSOR).strip(" \u00a0") != "" or not all(lines[top + 2:bottom])


def _without_dim(screen: str) -> str:
    """Spaces for what is dim. Of other codes than colours, at least the start stays."""
    text, dim = "", False
    for at, part in enumerate(COLOUR.split(screen)):
        if at % 2:
            dim = _is_dim_after(part, dim)
        else:
            text += re.sub(r"[^\r\n\x1b]", " ", part) if dim else part
    return text


def _is_dim_after(codes: str, dim: bool) -> bool:
    left = codes.split(";")
    while left:
        code = left.pop(0)
        if code in ("38", "48", "58"):          # a colour, whose own numbers follow
            del left[:{"2": 4, "5": 2}.get(left[0] if left else "", 0)]
        elif code in ("", "0", "22"):
            dim = False
        elif code == "2":
            dim = True
    return dim


def find_dialog(screen: str, *, claude: bool, blocked: bool) -> Dialog | None:
    """The dialog on the screen. When Herdr says that the agent waits, anything that isn't clearly
    something else counts as one."""
    lines = _lines(screen)
    if not any(lines) or (claude and input_line(screen) is not None):
        return None
    if not claude:
        if blocked or _looks_like_a_dialog([line for line in lines if line][-15:]):
            return Dialog("\n".join(lines), "\n".join(lines).strip("\n"), max(map(cells, lines)),
                          doubt="I only know the requests of Claude Code")
        return None
    if not blocked and not _looks_like_a_dialog(lines):
        return None
    return _read(lines)


def _read(lines: list[str]) -> Dialog:
    tops = [row for row, line in enumerate(lines) if SOLID.fullmatch(line)]
    # With several, the first: better too much than a request without its start.
    dialog = lines[tops[0]:] if tops else lines
    width = max(map(len, filter(_is_rule, dialog)), default=max(map(cells, dialog)))
    kind = _kind(dialog)
    yes, options, doubt = None, {}, ""
    try:
        if len(tops) != 1:
            raise _Doubt(UNKNOWN if tops else "its beginning is not on the screen")
        _check_that_all_is_shown(dialog, width)
        if kind == "question":
            options = _question(dialog)
        else:
            yes = _permission(dialog)
    except _Doubt as reason:
        doubt = str(reason)
    # Its lines are not joined: a comment and the command after it would look like one comment.
    shown = "\n".join("-----" if _is_rule(line) else line for line in dialog).strip("\n")
    return Dialog("\n".join(dialog), shown, width, kind, _subject(dialog, bool(tops)), yes, options, doubt)


def _permission(dialog: list[str]) -> int:
    """The digit of "Yes", when everything is where it should be."""
    rules = [row for row, line in enumerate(dialog) if DASHED.fullmatch(line)]
    if len(rules) != 2 or any(len(dialog[row]) != len(dialog[0]) for row in rules):
        raise _Doubt(UNKNOWN)
    if any(line and line[0] != " " for row, line in enumerate(dialog) if row not in (0, *rules)):
        raise _Doubt(UNKNOWN)
    head, body, tail = dialog[1:rules[0]], dialog[rules[0] + 1:rules[1]], dialog[rules[1] + 1:]
    question = next((question for title, question in PERMISSIONS if title.fullmatch(head[0])), None) if head else None
    if question is None or len(head) < 3 or head[-1] or not all(head[:-1]) or not any(body):
        raise _Doubt(UNKNOWN)
    if len(tail) < 5 or tail[0] or not question.fullmatch(tail[1]) or tail[-2]:
        raise _Doubt(UNKNOWN)
    *keys, last = tail[-1].strip().split(" · ")
    if last != CANCEL or not PERMISSION_KEYS.issuperset(keys):
        raise _Doubt(UNKNOWN)
    yes = [number for number, option in _options(tail[2:-2], indent=1).items() if option == ["Yes"]]
    if len(yes) != 1:
        raise _Doubt('it has no plain "Yes"')
    return yes[0]


def _question(dialog: list[str]) -> dict[int, str]:
    """The options to pick from, without the one for the owner's own words."""
    if any(line and not line.startswith("  ") for line in dialog[1:]):
        raise _Doubt(UNKNOWN)
    if not re.fullmatch(r"  Ask · \S.*", dialog[1]):
        raise _Doubt("it holds more than one question")
    first = next((row for row, line in enumerate(dialog) if LIKE_AN_OPTION.match(line)), 0)
    if first < 4 or dialog[2] or not all(dialog[3:first]):
        raise _Doubt(UNKNOWN)
    if any(LIKE_AN_OPTION.match(line) and TICK_BOX.search(line) for line in dialog):
        raise _Doubt("it can take more than one choice")
    if dialog[-1] != QUESTION_KEYS or dialog[-2]:
        raise _Doubt(UNKNOWN)
    options = _options(dialog[first:-2], indent=2)
    own_words = [number for number, option in options.items() if option[0] == OWN_WORDS]
    if own_words != [len(options)] or len(options) < 2:
        raise _Doubt(UNKNOWN)
    return {number: option[0] for number, option in options.items() if number not in own_words}


def _options(lines: Sequence[str], indent: int) -> dict[int, list[str]]:
    """Each option with the lines under it, which may belong to it."""
    options: dict[int, list[str]] = {}
    cursors = 0
    for line in lines:
        option = re.fullmatch(rf" {{{indent}}}([❯ ]) ([1-9])\. (\S.*)", line)
        if option:
            if int(option[2]) != len(options) + 1:
                raise _Doubt(UNKNOWN)
            cursors += option[1] == CURSOR
            options[int(option[2])] = [option[3]]
        elif options and line.startswith(" " * (indent + 5)) and not LIKE_AN_OPTION.match(line):
            options[len(options)].append(line.strip())
        else:
            raise _Doubt(UNKNOWN)
    if cursors != 1:
        raise _Doubt(UNKNOWN)
    return options


def _check_that_all_is_shown(dialog: list[str], width: int) -> None:
    if any(MORE_IS_HIDDEN.search(line) for line in dialog):
        raise _Doubt("part of it is hidden")
    if any(unicodedata.category(char) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") or (is_blank(char) and char != " ")
           for line in dialog for char in line):
        raise _Doubt("it holds characters that can't be shown")
    if any(unicodedata.bidirectional(char) in ("R", "AL", "AN") for line in dialog for char in line):
        raise _Doubt("it holds letters written from right to left, which can change the order of what you see")
    for row, line in enumerate(dialog):
        if _is_rule(line) or (row == 1 and line.endswith(f"  {REPORT}")):       # that one stands at the right
            continue
        following = dialog[row + 1] if row + 1 < len(dialog) else ""
        # A long line goes on in the next, after the space where it was broken.
        goes_on = cells(line) == width - 1 and line.startswith(" │ ") and re.match(r" │  \S", following)
        if "…" in line or (cells(line) >= width - 1 and not goes_on):
            raise _Doubt("a line may be cut off at the edge")


def _kind(dialog: list[str]) -> str:
    if len(dialog) > 1 and SOLID.fullmatch(dialog[0]) and dialog[1].startswith("  Ask "):
        return "question"
    return "permission" if any(line.startswith(" Do you want to ") for line in dialog) else ""


def _subject(dialog: list[str], has_top: bool) -> str:
    """Without the cursor and ticks, which move while the owner answers on the PC."""
    after = max((row for row, line in enumerate(dialog) if _is_rule(line)), default=None)
    if after is None:
        return ""           # other things on the screen may change all the time
    first = next((row for row in range(after, len(dialog)) if LIKE_AN_OPTION.match(dialog[row])), None)
    if first is None:
        return ""
    options: list[str] = []
    if _kind(dialog) == "question":
        # Not the last one, which changes while the owner types his own words.
        last = max(row for row in range(first, len(dialog)) if LIKE_AN_OPTION.match(dialog[row]))
        options = [" ".join(TICK.sub(" ", line).split()) for line in dialog[first:last]]
    return "\n".join(dialog[:first] + options)


def _looks_like_a_dialog(lines: list[str]) -> bool:
    return any(CHOSEN_OPTION.match(line) or CANCEL in line.lower() or DASHED.fullmatch(line) for line in lines)


def _is_rule(line: str) -> bool:
    return bool(SOLID.fullmatch(line) or DASHED.fullmatch(line))


def is_blank(char: str) -> bool:
    """Any space, and what can't be seen."""
    return char.isspace() or unicodedata.category(char) == "Cf" or UNSEEN_CHAR.match(char) is not None


def cells(line: str) -> int:
    """How wide the terminal draws it."""
    return sum(0 if unicodedata.combining(char) else 2 if unicodedata.east_asian_width(char) in "WF" else 1
               for char in line)


def _lines(screen: str) -> list[str]:
    lines = [line.rstrip(" ") for line in screen.replace("\r\n", "\n").split("\n")]
    while len(lines) > 1 and not lines[-1]:
        lines.pop()
    return lines
