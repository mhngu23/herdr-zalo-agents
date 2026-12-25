"""Hides keys, tokens and passwords in what is sent.

The patterns are adapted from herdr-telegram-agents (https://github.com/permgps/herdr-telegram-agents,
internal/domain/redact.go), Copyright (c) 2026 Alexander (permgps), under the MIT licence in
licenses/herdr-telegram-agents.txt. This is pattern matching, and can miss a secret.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass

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


JWT_PART = _run("[A-Za-z0-9_-]", "{10,}+")

# In this order, each on the result of the one before.
RULES = [
    _hide(r"(-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]{0,40}PRIVATE KEY-----|\Z))"),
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
]


class Mask:
    """`secrets` are hidden wherever they stand, whatever they look like: the bot token."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self._exact = [re.compile(WRAP.join(re.escape(char) for char in secret))
                       for secret in secrets if len(secret) >= SHORTEST_EXACT]

    def __call__(self, text: str) -> str:
        """`text` without its secrets. Give it the whole text: half a token is not recognised."""
        for exact in self._exact:
            text = exact.sub(MARK, text)
        for rule in RULES:
            text = _apply(rule, text)
        return text


def tidy(text: str) -> str:
    """Without what can't be shown or sent, and what could split a secret so that it isn't seen."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(char for char in text if char in "\n\t" or unicodedata.category(char) not in ("Cc", "Cs")
                   and char not in "\u200b\u2060\ufeff\u00ad")
    return text


def _apply(rule: Rule, text: str) -> str:
    parts, done = [], 0
    for match in rule.pattern.finditer(text):
        if rule.ends:
            match = _without_next_line(rule, match)
            if match is None:
                continue
            body = "".join(match[0][len(match[1]):].split())
            new = f"{match[1]}…{body[-4:]}" if len(body) >= 8 else MARK
        else:
            group = match.lastindex
            if not rule.accepts(match[group]):
                continue
            new = text[match.start():match.start(group)] + MARK + text[match.end(group):match.end()]
        parts += [text[done:match.start()], new]
        done = match.end()
    return "".join(parts) + text[done:]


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
