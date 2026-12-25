"""The Zalo client against a web server on this PC that answers as Zalo's documentation says."""

import asyncio
import json
import logging
import traceback
from datetime import UTC, datetime

import aiohttp
import pytest
from aiohttp import web

from conftest import TOKEN
from zalo_bridge.ports import ZaloError, ZaloMessage
from zalo_bridge.seen import Seen
from zalo_bridge.zalo import Webhook, Zalo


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

    async def answer(self, request: web.Request) -> web.StreamResponse:
        assert request.match_info["token"] == TOKEN
        method = request.match_info["method"]
        if request.content_type == "multipart/form-data":
            form = await request.post()
            body = {name: (field.filename, field.file.read()) if isinstance(field, web.FileField) else field
                    for name, field in form.items()}
        else:
            body = json.loads(await request.text() or "{}")
        self.calls.append((method, body))
        answers = self.answers[method]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if callable(answer):
            return await answer(request)
        return answer if isinstance(answer, web.StreamResponse) else web.json_response(answer)

    def gives(self, method: str, *answers) -> None:
        self.answers[method] = list(answers)


@pytest.fixture
async def server():
    server = Server()
    app = web.Application()
    app.router.add_post("/bot{token}/{method}", server.answer)
    runner = web.AppRunner(app, shutdown_timeout=0.1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    server.address = "http://127.0.0.1:%d" % runner.addresses[0][1]
    yield server
    await runner.cleanup()


@pytest.fixture
async def zalo(server, tmp_path):
    async with aiohttp.ClientSession() as session:
        yield Zalo(session, TOKEN, Seen(tmp_path), api=server.address, poll_seconds=1, call_seconds=1)


def ok(result) -> dict:
    return {"ok": True, "result": result}


def refused(code: int, description: str) -> dict:
    return {"ok": False, "error_code": code, "description": description}


# --- Messages coming in ---

async def test_a_text_message(server, zalo):
    server.gives("getUpdates", ok(update()))

    assert await zalo.next_message() == ZaloMessage("u1", "c1", True, "Xin chào",
                                                    datetime(2025, 6, 19, 6, 55, 31, 602000, UTC))


@pytest.mark.parametrize("chat_type", ["GROUP", "private", "", None, 1])
async def test_only_a_private_chat_is_private(server, zalo, chat_type):
    server.gives("getUpdates", ok(update(chat_type=chat_type)))

    assert (await zalo.next_message()).private is False


@pytest.mark.parametrize("date", [None, "1750316131602", 10**30, -10**30, True, 1.5])
async def test_a_message_without_a_usable_time(server, zalo, date):
    server.gives("getUpdates", ok(update(date=date)))

    assert (await zalo.next_message()).sent_at is None


async def test_a_link_comes_after_the_words_written_with_it(server, zalo):
    link = update(event="message.link.received", text=None, caption="2: read this", link_url="https://example.org/a")
    server.gives("getUpdates", ok(link))

    assert (await zalo.next_message()).text == "2: read this https://example.org/a"


async def test_a_link_that_is_in_the_words_is_not_repeated(server, zalo):
    link = update(event="message.link.received", text=None, caption="see https://example.org/a now",
                  link_url="https://example.org/a")
    server.gives("getUpdates", ok(link))

    assert (await zalo.next_message()).text == "see https://example.org/a now"


async def test_a_photo_has_no_text_even_with_a_caption(server, zalo):
    server.gives("getUpdates", ok(update(event="message.image.received", text=None, caption="fix this")))

    assert (await zalo.next_message()).text == ""


@pytest.mark.parametrize("answer", [
    refused(408, "Request timeout"), ok(None), ok({}), ok([]), ok(update(is_bot=True)), ok({"message": "?"}),
    ok({"event_name": "message.text.received", "message": {"message_id": "m1"}}), ok(update(message_id=None))])
async def test_nothing_usable_came(server, zalo, answer):
    server.gives("getUpdates", answer)

    assert await zalo.next_message() is None


async def test_no_answer_in_time_is_no_message(server, zalo):
    async def never(request):
        await asyncio.sleep(30)


    server.gives("getUpdates", never)
    zalo = Zalo(zalo._session, TOKEN, zalo._seen, api=server.address, poll_seconds=0, call_seconds=1, grace=0.3)

    assert await zalo.next_message() is None


async def test_a_message_delivered_twice_comes_once(server, zalo):
    server.gives("getUpdates", ok(update("m1")), ok(update("m1")), ok(update("m2")))

    assert [bool(await zalo.next_message()) for _ in range(4)] == [True, False, True, False]


async def test_also_after_a_restart(server, zalo, tmp_path):
    server.gives("getUpdates", ok(update("m1")))
    assert await zalo.next_message()

    restarted = Zalo(zalo._session, TOKEN, Seen(tmp_path), api=server.address)

    assert await restarted.next_message() is None


async def test_a_damaged_list_of_messages_does_not_stop_it(server, zalo, tmp_path):
    (tmp_path / "seen.json").write_text("{", encoding="utf-8")
    server.gives("getUpdates", ok(update("m1")))
    zalo = Zalo(zalo._session, TOKEN, Seen(tmp_path), api=server.address)

    assert await zalo.next_message()
    assert await zalo.next_message() is None


# --- Messages going out ---

async def test_a_text_goes_out_as_it_is(server, zalo):
    server.gives("sendMessage", ok({"message_id": "x"}))

    await zalo.send_text("c1", "rm **/*.py # `all`")

    assert server.calls == [("sendMessage", {"chat_id": "c1", "text": "rm **/*.py # `all`"})]


async def test_a_file(server, zalo):
    server.gives("sendFile", ok({"message_id": "x"}))

    await zalo.send_file("c1", "reply-1.txt", "xin chào".encode(), "Last reply")

    [(_, form)] = server.calls
    assert form == {"chat_id": "c1", "file_name": "reply-1.txt", "caption": "Last reply",
                    "file": ("reply-1.txt", "xin chào".encode())}


# --- The start ---

async def test_the_bot_is_checked(server, zalo):
    server.gives("getMe", ok({"id": "1", "account_name": "bot.\x1bAgents"}))
    server.gives("getWebhookInfo", ok({"url": ""}))

    assert await zalo.check() == "bot. Agents"


async def test_a_webhook_is_in_the_way(server, zalo):
    server.gives("getMe", ok({"id": "1"}))
    server.gives("getWebhookInfo", ok({"url": f"https://example.org/{TOKEN}"}))

    with pytest.raises(Webhook) as error:
        await zalo.check()

    assert TOKEN not in str(error.value)
    assert [method for method, _ in server.calls] == ["getMe", "getWebhookInfo"]


async def test_a_bot_that_never_had_a_webhook(server, zalo):
    """What Zalo says then is not documented."""
    server.gives("getMe", ok({"id": "1"}))
    server.gives("getWebhookInfo", refused(404, "Not found"))

    assert await zalo.check() == "1"


# --- Errors ---

async def test_what_zalo_refuses_has_its_code(server, zalo):
    server.gives("sendMessage", refused(423, "banned words"))

    with pytest.raises(ZaloError) as error:
        await zalo.send_text("c1", "x")

    assert error.value.code == 423 and "banned words" in str(error.value)


async def closed(request):
    request.transport.close()
    return web.Response()


async def too_slow(request):

    await asyncio.sleep(30)


FAILURES = {
    "refused": refused(401, f"Unauthorized: /bot{TOKEN}/sendMessage\n\x1b[2J"),
    "half the token": refused(400, "no such bot: " + TOKEN.split(":")[1]),
    "html": web.Response(status=502, text=f"<html>/bot{TOKEN}/</html>", content_type="text/html"),
    "redirect": web.Response(status=307, headers={"Location": f"http://127.0.0.1:9/bot{TOKEN}/x"}),
    "not an object": [TOKEN],
    "closed": closed,
    "too slow": too_slow,
}


@pytest.mark.parametrize("failure", FAILURES)
async def test_no_failure_shows_the_token(server, zalo, caplog, failure):
    caplog.set_level(logging.DEBUG)
    answer = FAILURES[failure]
    if isinstance(answer, web.Response):
        answer = web.Response(status=answer.status, body=answer.body, headers=answer.headers)
    server.gives("sendMessage", answer)

    with pytest.raises(ZaloError) as error:
        await zalo.send_text("c1", "x")

    _has_no_token(error.value, caplog, zalo)
    assert "\x1b" not in str(error.value) and "\n" not in str(error.value)
    assert len(server.calls) == 1


async def test_nor_when_zalo_is_not_there(server, zalo, caplog):
    caplog.set_level(logging.DEBUG)
    zalo = Zalo(zalo._session, TOKEN, zalo._seen, api="http://127.0.0.1:9")

    for call in (zalo.next_message(), zalo.send_text("c1", "x"), zalo.send_file("c1", "a.txt", b"x", ""),
                 zalo.check()):
        with pytest.raises(ZaloError) as error:
            await call
        assert error.value.code is None
        _has_no_token(error.value, caplog, zalo)


def _has_no_token(error: BaseException, caplog, zalo) -> None:
    secret = TOKEN.split(":")[1]
    shown = [str(error), repr(error), repr(vars(error)), "".join(traceback.format_exception(error)), repr(zalo),
             "\n".join(record.getMessage() for record in caplog.records if not record.name.startswith("aiohttp.access"))]
    assert error.__context__ is None and error.__cause__ is None
    assert all(secret not in text for text in shown)
