"""Reads the last reply of a Claude Code session from its transcript, a file with one JSON object a
line. How to tell a prompt and a reply apart follows herdr-telegram-agents (see mask.py)."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from zalo_bridge.ports import Agent

log = logging.getLogger(__name__)

SESSION_ID = re.compile("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
MOST_BYTES = 4 * 1024 * 1024        # read from the end of a transcript


class ClaudeReplies:
    """`projects` is Claude Code's folder with one folder per project, and the transcripts in those."""

    def __init__(self, projects: Path, most_bytes: int = MOST_BYTES) -> None:
        self._projects, self._most_bytes = projects, most_bytes

    def last_reply(self, agent: Agent) -> str | None:
        """What the agent wrote last since the last prompt, "" for nothing, and None when that can't be
        told. Only from the transcript of the very session Herdr reports: the newest one in the folder
        can be another agent's."""
        if agent.kind != "claude" or not SESSION_ID.fullmatch(agent.session_id or ""):
            return None
        try:
            # Found by the session's id in any project, as a session can move to another folder.
            files = [file for file in self._projects.glob(f"*/{agent.session_id}.jsonl")
                     if file.is_file() and not file.is_symlink()]
            if len(files) != 1:
                return None
            return _last_reply(self._end_of(files[0]))
        except OSError as error:
            log.error("The transcript of a session can't be read (%s).", type(error).__name__)
            return None

    def _end_of(self, path: Path) -> list[bytes]:
        """The last lines of the file that fit within the limit."""
        with open(path, "rb") as file:
            start = max(0, os.fstat(file.fileno()).st_size - self._most_bytes)
            file.seek(start)
            lines = file.read(self._most_bytes).split(b"\n")
        return lines[1:] if start else lines        # the first one is cut


def _last_reply(lines: list[bytes]) -> str | None:
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            continue
        # A sidechain is a subagent's part.
        if not isinstance(record, dict) or record.get("isSidechain"):
            continue
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        parts = [{"type": "text", "text": content}] if isinstance(content, str) else content
        parts = [part for part in parts if isinstance(part, dict)] if isinstance(parts, list) else []
        if record.get("type") == "assistant":
            texts = [part["text"].strip() for part in parts
                     if part.get("type") == "text" and isinstance(part.get("text"), str)]
            if any(texts):
                return [text for text in texts if text][-1]
        elif record.get("type") == "user" and not record.get("isMeta"):
            # The result of a tool is a "user" record too.
            if any(part.get("type") != "text" or part.get("text") for part in parts) \
                    and all(part.get("type") != "tool_result" for part in parts):
                return ""
    return None
