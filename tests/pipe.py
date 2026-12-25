"""A pipe on this PC that answers as Herdr 0.9.5, protocol 22, does."""

from __future__ import annotations

import asyncio
import copy
import json
import uuid

AGENT = {
    "agent": "claude", "agent_status": "idle", "cwd": "D:\\work", "focused": False, "foreground_cwd": "D:\\work\\sub",
    "agent_session": {"source": "herdr:claude", "agent": "claude", "kind": "id",
                      "value": "0b0f8c1e-1111-4222-8333-444455556666"},
    "interactive_ready": True, "launch_pending": False, "screen_detection_skipped": False,
    "pane_id": "w3:p2", "revision": 172, "state_change_seq": 9, "tab_id": "w3:t2",
    "terminal_id": "term_65a77760e3b0a1", "terminal_title": "✳ Explaining", "terminal_title_stripped": "Explaining",
    "workspace_id": "w3"}


def agent(**changes) -> dict:
    return copy.deepcopy(AGENT) | changes


class HerdrPipe:
    """`replies` replaces the result of a method, or is an error as {"code": ...}, or raw bytes; None
    hangs up without a word. `calls` has every request but subscriptions, which are in `subscribed`."""

    def __init__(self) -> None:
        self.name = f"zalo-bridge-test-{uuid.uuid4()}"
        self.agents = [agent()]
        self.screen = "❯ hello\n\n"
        self.scrolled = 0
        self.replies: dict[str, object] = {}
        self.calls: list[tuple[str, dict]] = []
        self.subscribed: list[list[dict]] = []
        self.streams: list[asyncio.StreamWriter] = []
        self._open: set[asyncio.StreamWriter] = set()
        self._servers: list = []

    async def start(self) -> None:
        loop = asyncio.get_running_loop()

        def protocol():
            reader = asyncio.StreamReader()
            return asyncio.StreamReaderProtocol(reader, self._serve)

        self._servers = await loop.start_serving_pipe(protocol, rf"\\.\pipe\{self.name}")

    async def stop(self) -> None:
        for server in self._servers:
            server.close()
        self._servers = []
        for writer in list(self._open):
            writer.close()
        self.streams.clear()
        await asyncio.sleep(0.05)

    async def says(self, event: str, **data) -> None:
        for writer in self.streams:
            if not writer.is_closing():
                writer.write(json.dumps({"event": event, "data": {"type": event} | data}).encode() + b"\n")

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._open.add(writer)
        try:
            request = json.loads(await reader.readline())
            method, params = request["method"], request["params"]
            stream = method == "events.subscribe"
            if stream:
                self.subscribed.append(params["subscriptions"])
            else:
                self.calls.append((method, params))
            reply = self.replies.get(method, self._result(method, params))
            if isinstance(reply, bytes):
                writer.write(reply)
            elif reply is not None:
                kind = "error" if "code" in reply else "result"
                writer.write(json.dumps({"id": request["id"], kind: reply}).encode() + b"\n")
            if stream and isinstance(reply, dict) and "code" not in reply:
                self.streams.append(writer)
                await reader.read()
        except (OSError, ValueError):
            pass
        finally:
            writer.close()
            self._open.discard(writer)

    def _result(self, method: str, params: dict) -> dict:
        match method:
            case "ping":
                return {"type": "pong", "version": "0.9.5", "protocol": 22}
            case "agent.list":
                return {"type": "agent_list", "agents": self.agents}
            case "workspace.list":
                return {"type": "workspace_list", "workspaces": [{"workspace_id": "w3", "label": "Opera"}]}
            case "tab.list":
                return {"type": "tab_list", "tabs": [{"tab_id": "w3:t2", "workspace_id": "w3", "label": "review"}]}
            case "agent.read":
                return {"type": "pane_read", "read": {"pane_id": params["target"], "source": params["source"],
                                                      "format": "text", "text": self.screen, "truncated": False}}
            case "pane.get":
                return {"type": "pane_info", "pane": {"pane_id": params["pane_id"], "scroll": {
                    "offset_from_bottom": self.scrolled, "max_offset_from_bottom": 100, "viewport_rows": 56}}}
            case "events.subscribe":
                return {"type": "subscription_started"}
            case _:
                return {"type": "ok"}
