"""Hides keys, tokens and passwords in what is sent.

The patterns are adapted from herdr-telegram-agents (https://github.com/permgps/herdr-telegram-agents,
internal/domain/redact.go), Copyright (c) 2026 Alexander (permgps), under the MIT licence in
licenses/herdr-telegram-agents.txt. This is pattern matching, and can miss a secret.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from zalo_bridge.dialogs import UNSEEN, cells

MARK = "[redacted]"
SHORTEST_EXACT = 8      # a shorter one would hide ordinary text

# What a terminal puts inside a token when it wraps a long line.
WRAP = r"(?:[ \t]*\r?\n[ \t]*)?"
# Markdown around a key or value: bold, italics or a code span.
DECOR = "[*_`]{0,2}"
# The whole of a name such as DB_PASSWORD or access_token. Written so that a long text without such a
# name takes no longer than any other: the first word found decides, and nothing is tried twice.
KEY = (r"(?<![A-Za-z0-9_.-])(?=(?>[A-Za-z0-9_.-]*?(?:password|passwd|passphrase|pwd|[_-]pass(?![A-Za-z])|secret|token|"
       r"(?:api|access|private|encryption)[_-]?key|credentials?)))[A-Za-z0-9_.-]++")
# It does not start with "[", as a mark does.
VALUE = r"""[^\s'"\[&`][^\s'"&`]{7,}"""

# After the start of a private key whose end isn't there: only what looks like the key, as other text
# that follows, such as a command, must stay in sight. Also in one line with "\n" in it, and with the
# line numbers of an edit.
KEY_DATA = "[A-Za-z0-9+/=]"
KEY_LINE = (rf"(?:[0-9]+[ \t]+)?[-+>]?[ \t]*(?:(?:(?=[a-z]*[A-Z0-9+/=]){KEY_DATA}++[\"'`,;\\]{{0,3}}"
            rf"|(?:Proc-Type|DEK-Info): [\w,-]+)[ \t]*(?=\n|\Z)|{KEY_DATA}{{40,}}+)")
REST_OF_KEY = rf"(?:\\[rn]{KEY_DATA}*+|[ \t]*{KEY_DATA}{{16,}}+)*+(?:(?:\n[ \t]*){{1,3}}{KEY_LINE})*"

# The value of a flag or a header, of any length and also in quotes. A variable or a command in its place
# is no secret, and a mask would only take the "yes" away.
MARKED = r"\[redacted\]|…"
NAMED = r"(?:\$(?:env:)?\{?|\{)[A-Za-z_]\w*\}?|%\w+%"
BARE = (rf"""(?!{MARKED}|\$\(|(?:{NAMED})(?:[\s"'`;|&),]|\Z)|[<(-]|\\["'\s])"""
        # A shell also joins it with a part in quotes, and with a space after a backslash.
        r"""[^\s'"`;|&<>](?:\\[ ]|[^\s'"`;|&<>]|"\w[^"\n]*"|'\w[^'\n]*')*+""")
GAP = r"(?:[ \t]|[\\`]\n)++"        # a command can go on in the next line
SECRET_FLAG = (r"(?<![\w.-])--?(?!-?(?:no|with|show|print|use)-)(?:[\w.-]{0,60}?(?:password|passwd|passphrase|pwd"
               r"|secret|token|(?:api|access|private|encryption|secret|account|master)[_-]?key)"
               r"|(?:[\w.-]{0,60}[_.-])?pass(?:in|out)?)(?![\w.-])")
USER = r"""[^\s:'"]*+:"""
ONE_COMMAND = r"(?:[^\n|;&]|(?<=[\\`])\n)"

# What Claude Code draws before each line of a command that takes more than one.
GUTTER = re.compile(" {0,4}[│┃](?: |$)")
RULE = re.compile("[-─╌ ]*")
NEARLY = 4      # so many cells before the edge a full line may end


def _run(letters: str, times: str) -> str:
    return f"(?:{WRAP}{letters}){times}"


@dataclass(frozen=True)
class Rule:
    """Hides the last group, or with `ends` all but the first group and the last four characters."""

    pattern: re.Pattern[str]
    ends: bool = False
    accepts: Callable[[str], bool] = lambda value: True


def _hide(pattern: str, flags: int = 0, **options) -> Rule:
    return Rule(re.compile(pattern, re.ASCII | flags), **options)


def _token(start: str, letters: str, times: str, after: str = "", flags: int = 0) -> Rule:
    return _hide(rf"\b({start}){_run(letters, times)}{after}", flags, ends=True)


def _given(before: str = "") -> str:
    """A value, in quotes or not, with what stands before it inside the quotes."""
    return ("(?:" + rf'''\\"{before}((?!{MARKED}|\$)[^"\\\n]+)\\"'''          # inside other quotes
            + rf'''|"{before}((?!{MARKED}|\$\(|(?:{NAMED})")(?:\\.|[^"\\\n])++)"'''
            + rf"""|'{before}((?!{MARKED})[^'\n]+)'"""
            + rf"""|["']?{before}({BARE}))""")


JWT_PART = _run("[A-Za-z0-9_-]", "{10,}+")

# In this order, each on the result of the one before.
RULES = [
    _hide(rf"(-----BEGIN [A-Z ]{{0,40}}PRIVATE KEY-----"
          rf"(?:(?:(?!-----BEGIN )[\s\S])*?-----END [A-Z ]{{0,40}}PRIVATE KEY-----|{REST_OF_KEY}))"),
    # Bot tokens, also in an address, where "bot" stands right before them: Telegram's, and longer
    # ones such as Zalo's.
    _hide(rf"(?:\bbot|\b)(\d(?:{WRAP}\d){{7,9}}{WRAP}:{_run('[A-Za-z0-9_-]', '{35}')})\b"),
    _hide(r"(?:\bbot|\b)(\d{8,20}:[A-Za-z0-9_-]{30,})"),
    # Before the names, so that a user name like one does not hide the host as well.
    _hide(r"(?<![a-z0-9+.-])([a-z0-9+.-]++://[^\s:/@]*+:)([^\s@/\[][^\s/]*)@", re.IGNORECASE),
    _hide(r"\b((?:mysql|mysqldump|mysqladmin|mariadb)\b[^\n|;&]{0,500}?\s-p)([^\s'\"\[][^\s'\"]*)"),
    _hide(r"\b(sshpass\s+(?:-[^p\s]\S*\s+)*-p\s*['\"]?)([^\s'\"\[][^\s'\"]*)"),
    _hide(rf"({KEY}[\"']?{DECOR}\s*[=:]\s*)(?:\"([^\"\n\[][^\"\n]{{7,}})\"|'([^'\n\[][^'\n]{{7,}})')", re.IGNORECASE),
    _hide(rf"({KEY}[\"']?{DECOR}\s*[=:]\s*['\"]?{DECOR})({VALUE})", re.IGNORECASE),
    # A row of a table. A heading can look the same, so letters alone are left.
    _hide(rf"(\|[ \t]*{DECOR}{KEY}{DECOR}[ \t]*\|[ \t]*{DECOR})({VALUE}){DECOR}[ \t]*\|", re.IGNORECASE,
          accepts=lambda value: not value.isalpha()),
    _hide(rf"({SECRET_FLAG}(?:[=:]|{GAP})){_given()}", re.IGNORECASE),
    _hide(rf"\b(?:docker|podman|nerdctl|buildah|skopeo|helm|az|oc|crane|oras)\b(?>{ONE_COMMAND}{{0,200}}?\slogin\b)"
          rf"{ONE_COMMAND}{{0,500}}?\s-p(?:=|{GAP})?{_given()}"),
    _hide(rf"\bredis-cli\b{ONE_COMMAND}{{0,500}}?\s-a{GAP}{_given()}"),
    # An address or a header before it can hold "&" and ";".
    _hide(rf"\bcurl\b(?:[^\n|&]|&(?!&)|(?<=[\\`])\n){{0,500}}?\s(?:-[0-46aBfgGiIjJkLlMnNOpqRsSvZ#]*[uU](?:{GAP})?"
          rf"|--(?:proxy-)?user(?:=|{GAP}))(?:{_given(USER)}|[\"']?{USER[:-1]}[\"']?:{_given()})"),
    _hide(rf"\b(?:setx|config(?:ure)?[ \t]+set)[ \t]+(?:\S*[/:])?{KEY}{GAP}{_given()}", re.IGNORECASE),
    _hide(rf"\bConvertTo-SecureString(?:{GAP}-(?:AsPlainText|Force|String))*{GAP}{_given()}", re.IGNORECASE),
    _token("sk-", "[A-Za-z0-9_-]", "{20,}"),
    _token("gh[poushr]_", "[A-Za-z0-9]", "{36,}"),
    _token("github_pat_", "[A-Za-z0-9_]", "{22,}"),
    _token("AKIA|ASIA", "[A-Z0-9]", "{16}", r"\b"),
    _token("xox[abeprs]-|xapp-", "[A-Za-z0-9-]", "{10,}"),
    _token(r"https://hooks\.slack\.com/(?:services|workflows|triggers)/", "[A-Za-z0-9/_-]", "{20,}"),
    _token("glpat-", "[A-Za-z0-9_-]", "{20,}"),
    _token("AIza", "[0-9A-Za-z_-]", "{35}", r"\b"),
    _token("hf_", "[A-Za-z0-9]", "{30,}"),
    _token("npm_", "[A-Za-z0-9]", "{36}", r"\b"),
    _token("pypi-", "[A-Za-z0-9_-]", "{50,}"),
    _hide(rf"(?<![A-Za-z0-9_-])(eyJ){JWT_PART}{WRAP}\.{JWT_PART}{WRAP}\.{JWT_PART}", ends=True),
    _token(r"Bearer\s+", "[A-Za-z0-9._~+/=-]", "{16,}", flags=re.IGNORECASE),
    _token(r"Basic\s+", "[A-Za-z0-9+/=]", "{12,}", flags=re.IGNORECASE),
    _token("[sr]k_(?:live|test)_", "[A-Za-z0-9]", "{16,}"),
    # What the two above leave, and other kinds. A short word in small letters is ordinary text.
    _hide(rf"Authorization[\"']?\s*[=:]\s*[\"']?(?:[A-Za-z-]++[ \t]++)?+({BARE})", re.IGNORECASE,
          accepts=lambda value: len(value) >= 16 or not (value.isalpha() and value.islower())),
]


class Mask:
    """`secrets` are hidden wherever they stand, whatever they look like: the bot token."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self._exact = [re.compile(WRAP.join(re.escape(char) for char in secret))
                       for secret in secrets if len(secret) >= SHORTEST_EXACT]

    def __call__(self, text: str) -> str:
        """`text` without its secrets. Give it the whole text: half a token is not recognised."""
        return self._masked(text)[0]

    def on_screen(self, text: str, width: int = 0) -> str:
        """The same for lines of a screen, which stay as they are. A secret is also found when it goes on
        in the next line: it is looked for in copies with the lines joined, and each part of it is
        hidden where it stands. `width` is that of the screen, else that of the longest line."""
        lines = text.split("\n")
        hidden: set[int] = set()
        for copy, places in _copies(lines, width or max(map(cells, lines))):
            hidden |= set(places).difference(places[at] for at in self._masked(copy)[1] if at >= 0)
        shown, start = [], 0
        for line in lines:
            marks = "".join("x" if start + at in hidden else " " for at in range(len(line)))
            for run in reversed(list(re.finditer("x+", marks))):
                part = line[run.start():run.end()]
                if part.strip():
                    line = line[:run.end() - len(part.lstrip())] + MARK + line[run.end():]
            shown.append(line)
            start += len(marks) + 1
        return "\n".join(shown)

    def _masked(self, text: str) -> tuple[str, list[int]]:
        """Also where each character of the result stood in `text`, or -1 for a mark."""
        places = list(range(len(text)))
        for find in [*(_exactly(exact) for exact in self._exact), *(_by_rule(rule) for rule in RULES)]:
            parts, kept, done = [], [], 0
            for start, end, new in find(text):
                parts += [text[done:start], new]
                kept += [*places[done:start], *[-1] * len(new)]
                done = end
            if done:
                text, places = "".join(parts) + text[done:], kept + places[done:]
        return text, places


def tidy(text: str) -> str:
    """Without what can't be shown or sent, and what could split a secret so that it isn't seen."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(char for char in text if char in "\n\t" or unicodedata.category(char) not in ("Cc", "Cf", "Cs"))
    return re.sub(rf"(?<=[!-~])[{UNSEEN}]+(?=[!-~])", "", text)         # elsewhere it can belong to an emoji


Finder = Callable[[str], Iterator[tuple[int, int, str]]]        # from, to, what comes in its place


def _exactly(secret: re.Pattern[str]) -> Finder:
    return lambda text: ((match.start(), match.end(), MARK) for match in secret.finditer(text))


def _by_rule(rule: Rule) -> Finder:
    def find(text: str) -> Iterator[tuple[int, int, str]]:
        for match in rule.pattern.finditer(text):
            if rule.ends:
                match = _without_next_line(rule, match)
                if match is None:
                    continue
                body = "".join(match[0][len(match[1]):].split())
                yield match.end(1), match.end(), f"…{body[-4:]}" if len(body) >= 8 else MARK
            elif rule.accepts(match[match.lastindex]):
                yield *match.span(match.lastindex), MARK
    return find


def _copies(lines: list[str], width: int) -> Iterator[tuple[str, list[int]]]:
    """The lines without their gutter, and where each character stands in the lines, or -1. First with
    all line breaks. Then with the lines joined that a terminal or Claude Code may have wrapped, at a
    space or inside a word: which one it was isn't always clear, so there is a copy for each."""
    for joined, inside_words in ((False, False), (True, True), (True, False)):
        copy, places = [], []
        start = 0
        for row, line in enumerate(lines):
            gutter = GUTTER.match(line)
            skip = gutter.end() if gutter else 0
            between = "\n" if row else ""
            if joined and row and _may_go_on(lines[row - 1], line[skip:], width):
                between = " "
                full = cells(lines[row - 1]) >= width - NEARLY
                if gutter is None:
                    # An edit can have its sign on each line.
                    skip = re.match(" *(?:(?<=  )[-+])?" if inside_words and full else " *", line).end()
                if line[skip:skip + 1] == " " or (inside_words and full):
                    between = ""
            copy += [between, line[skip:]]
            places += [*[-1] * len(between), *range(start + skip, start + len(line))]
            start += len(line) + 1
        yield "".join(copy), places


def _may_go_on(line: str, following: str, width: int) -> bool:
    """Whether the first word of the next line had no room in this one."""
    if RULE.fullmatch(line) or RULE.fullmatch(following) or not following.strip():
        return False
    return cells(line) + 1 + cells(following.split()[0]) >= width - NEARLY


def _without_next_line(rule: Rule, match: re.Match[str]) -> re.Match[str] | None:
    """The match up to the first line break that is not inside the token, or None when no token is left.

    A break counts as inside it when the line before is full and the text after it mixes digits with
    other characters. That is nearly always so for the rest of a token, and seldom for the next line."""
    lines = match[0][len(match[1]):].split("\n")
    end = match.end(1) + len(lines[0])
    for before, line in zip(lines, lines[1:]):
        rest = line.strip()
        full = before.strip() and before.removesuffix("\r")[-1] not in " \t"
        if not full or not re.search("[0-9]", rest) or not re.search("[^0-9]", rest):
            return rule.pattern.match(match.string, match.start(), end)
        end += 1 + len(line)
    return match
