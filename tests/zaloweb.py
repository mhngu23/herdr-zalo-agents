"""A web server on this PC that answers as Zalo's documentation says."""

from __future__ import annotations

import asyncio
import json
import time

from aiohttp import web


def update(message_id="m1", event="message.text.received", chat_type="PRIVATE", is_bot=False, **fields) -> dict:
    return {"event_name": event, "message": {
        "message_id": message_id, "date": 1750316131602, "from": {"id": "u1", "display_name": "Ted", "is_bot": is_bot},
        "chat": {"id": "c1", "chat_type": chat_type}, **({"text": "Xin chào"} | fields)}}


class Server:
    """Gives the prepared answers of each method in turn, the last one for ever."""

    def __init__(self) -> None:
        self.answers: dict[str, list] = {}
        self.calls: list[tuple[str, dict]] = []
        self.address = ""
        self.tokens: set[str] = set()
        self.updates: asyncio.Queue = asyncio.Queue()

    def works(self) -> None:
        """As a real one: a poll waits for what `writes` sends."""
        self.gives("getMe", ok({"id": "1", "account_name": "bot.Agents"}))
        self.gives("getWebhookInfo", ok({"url": ""}))
        self.gives("sendMessage", ok({"message_id": "x"}))
        self.gives("getUpdates", self._poll)

    async def _poll(self, request: web.Request) -> web.Response:
        return web.json_response(ok(await self.updates.get()))

    def writes(self, text: str, message_id: str | None = None, **fields) -> None:
        """The owner sends this."""
        self._count = getattr(self, "_count", 0) + 1
        self.updates.put_nowait(update(message_id or f"w{self._count}", text=text,
                                       date=int(time.time() * 1000), **fields))

    async def sent(self, words: str) -> str:
        """The first text sent by the bot that has these words, once it is there."""
        async with asyncio.timeout(10):
            while True:
                for method, body in self.calls:
                    if method == "sendMessage" and words in body["text"]:
                        return body["text"]
                await asyncio.sleep(0.02)

    async def answer(self, request: web.Request) -> web.StreamResponse:
        method = request.match_info["method"]
        if request.content_type == "multipart/form-data":
            form = await request.post()
            body = {name: (field.filename, field.file.read()) if isinstance(field, web.FileField) else field
                    for name, field in form.items()}
        else:
            body = json.loads(await request.text() or "{}")
        self.calls.append((method, body))
        self.tokens.add(request.match_info["token"])
        answers = self.answers[method]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if callable(answer):
            return await answer(request)
        return answer if isinstance(answer, web.StreamResponse) else web.json_response(answer)

    def gives(self, method: str, *answers) -> None:
        self.answers[method] = list(answers)


def ok(result) -> dict:
    return {"ok": True, "result": result}


def refused(code: int, description: str) -> dict:
    return {"ok": False, "error_code": code, "description": description}
