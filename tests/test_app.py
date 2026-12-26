"""The program itself, between a web server and a pipe on this PC."""

import asyncio
import logging
import os
import re
import sys
import tempfile
from contextlib import asynccontextmanager

import pytest
from aiohttp import web

from conftest import TOKEN
from pipe import agent
from zalo_bridge import app
from zalo_bridge.app import CannotStart
from zaloweb import ok, refused

READ_ONLY = {"ping", "agent.list", "tab.list", "events.subscribe"}


@pytest.fixture
def folder(tmp_path):
    (tmp_path / ".env").write_text(f"ZALO_BOT_TOKEN={TOKEN}\n", encoding="utf-8")
    return tmp_path


@pytest.fixture(autouse=True)
def shared(tmp_path_factory, monkeypatch):
    """In place of the user's own temp folder."""
    folder = tmp_path_factory.mktemp("shared")
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


class Pane:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, line: str) -> None:
        self.lines.append(line)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    async def shows(self, pattern: str) -> re.Match:
        async with asyncio.timeout(10):
            while not (found := re.search(pattern, self.text)):
                await asyncio.sleep(0.02)
        return found


@pytest.fixture
def pane():
    return Pane()


@asynccontextmanager
async def running(folder, server, pipe, pane):
    task = asyncio.create_task(app.run(folder, pipe.name, pane, api=server.address, delays=(0.05, 0.2),
                                       projects=folder / "projects"))
    try:
        yield task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def first_look(pipe) -> None:
    """Until the bridge has asked Herdr for its agents. One that is done before that is left alone."""
    async with asyncio.timeout(10):
        while not any(method == "tab.list" for method, _ in pipe.calls):
            await asyncio.sleep(0.02)


async def pair(server, pane) -> None:
    server.writes((await pane.shows(r"\b[A-HJKMNP-Z2-9]{8}\b"))[0])
    await server.sent("Paired")


# --- Running ---

async def test_from_pairing_to_shutdown(folder, server, pipe, pane):
    server.works()
    async with running(folder, server, pipe, pane) as program:
        await first_look(pipe)
        await pair(server, pane)
        server.writes("list")
        assert await server.sent("Current: none") == "1  review · work - idle\nCurrent: none"
        pipe.agents = [agent(agent_status="done", state_change_seq=11)]
        await pipe.says("pane_agent_status_changed", pane_id="w3:p2", agent_status="done")
        await server.sent("1, review · work, finished")
        server.writes("shutdown")
        await server.sent("The bridge has stopped")
        await asyncio.wait_for(program, 5)

    assert "bot.Agents" in pane.text and TOKEN not in pane.text
    assert server.tokens == {TOKEN}


async def test_a_slow_goodbye_is_not_cut_off(folder, server, pipe, pane):
    server.works()
    arrived = asyncio.Event()

    async def slow(request):
        await asyncio.sleep(1.5)
        arrived.set()
        return web.json_response(ok({"message_id": "x"}))

    async with running(folder, server, pipe, pane) as program:
        await pair(server, pane)
        server.gives("sendMessage", slow)
        server.writes("shutdown")
        await asyncio.wait_for(program, 5)

    assert arrived.is_set()


async def test_a_paired_bridge_shows_no_code(folder, server, pipe, pane):
    server.works()
    async with running(folder, server, pipe, pane):
        await pair(server, pane)
    pane.lines.clear()
    async with running(folder, server, pipe, pane):
        await pane.shows("Paired")

        assert not re.search(r"\b[A-HJKMNP-Z2-9]{8}\b", pane.text)


async def test_it_survives_zalo_and_herdr_being_away(folder, server, pipe, pane, caplog):
    caplog.set_level(logging.INFO)
    server.works()
    down = web.HTTPServiceUnavailable
    server.gives("getMe", refused(503, "maintenance"), refused(503, "maintenance"), server.answers["getMe"][0])
    await pipe.stop()
    async with running(folder, server, pipe, pane):
        await pair(server, pane)

        async def away(request):
            raise down()

        poll = server.answers["getUpdates"]
        server.gives("getUpdates", away)
        server.writes("help")
        await asyncio.sleep(0.5)
        server.answers["getUpdates"] = poll
        await server.sent("list - the agents")
        server.writes("list")
        await server.sent("Herdr can't be reached")
        await pipe.start()
        server.writes("list")
        await server.sent("1  review")

    text = "\n".join(record.getMessage() for record in caplog.records)
    assert text.count("Zalo can't be reached") == 2 and text.count("Zalo is back") == 1
    assert TOKEN not in text


async def test_polls_that_end_at_once_are_not_repeated_without_a_pause(folder, server, pipe, pane):
    server.works()
    server.gives("getUpdates", ok(None))
    async with running(folder, server, pipe, pane):
        await asyncio.sleep(1)

    assert 1 <= sum(method == "getUpdates" for method, _ in server.calls) < 30       # without one: hundreds


async def test_a_fault_does_not_end_it_and_its_text_is_not_logged(folder, server, pipe, pane, monkeypatch, caplog):
    server.works()
    real = app.Bridge.on_message

    async def on_message(self, message):
        if message.text == "break":
            raise RuntimeError("my secret text")
        await real(self, message)

    monkeypatch.setattr(app.Bridge, "on_message", on_message)
    async with running(folder, server, pipe, pane):
        await pair(server, pane)
        server.writes("break")
        server.writes("help")
        await server.sent("list - the agents")

    assert "RuntimeError" in caplog.text and "secret" not in caplog.text


# --- What stops the start ---

@pytest.mark.parametrize("content", [None, "", "ZALO_BOT_TOKEN=\n", "ZALO_BOT_TOKEN=has space\n",
                                     "ZALO_BOT_TOKEN=1:a/../x\n", b"\xff\xfeZ\x00A\x00"])
async def test_no_usable_token(tmp_path, server, pipe, pane, content, monkeypatch):
    monkeypatch.setenv("ZALO_BOT_TOKEN", TOKEN)        # may be that of another bot
    if content is not None:
        (tmp_path / ".env").write_bytes(content if isinstance(content, bytes) else content.encode())

    with pytest.raises(CannotStart, match=r"\.env") as error:
        await app.run(tmp_path, pipe.name, pane, api=server.address)

    assert "has space" not in str(error.value) and server.calls == []


async def test_a_byte_order_mark_before_the_token(folder, server, pipe, pane):
    (folder / ".env").write_text(f"ZALO_BOT_TOKEN='{TOKEN}'", encoding="utf-8-sig")
    server.works()
    async with running(folder, server, pipe, pane):
        await pane.shows("bot.Agents")


async def test_settings_that_are_not_understood(folder, server, pipe, pane):
    (folder / "settings.toml").write_text("hidden = 1", encoding="utf-8")

    with pytest.raises(CannotStart, match="hidden"):
        await app.run(folder, pipe.name, pane, api=server.address)

    assert server.calls == []


async def test_outside_of_herdr(folder, server, pane):
    with pytest.raises(CannotStart, match="Herdr pane"):
        await app.run(folder, "", pane, api=server.address)


@pytest.mark.parametrize("me, webhook, words", [
    (refused(401, "Unauthorized"), None, "token"), (ok({"id": "1"}), ok({"url": "https://example.org"}), "webhook")])
async def test_zalo_does_not_let_the_bot_poll(folder, server, pipe, pane, me, webhook, words):
    server.gives("getMe", me)
    server.gives("getWebhookInfo", webhook)

    with pytest.raises(CannotStart, match=words):
        await asyncio.wait_for(app.run(folder, pipe.name, pane, api=server.address), 5)

    assert "getUpdates" not in [method for method, _ in server.calls]


async def test_only_one_at_a_time(folder, server, pipe, pane):
    server.works()
    async with running(folder, server, pipe, pane):
        await pane.shows("bot.Agents")
        with pytest.raises(CannotStart, match="already"):
            await app.run(folder, pipe.name, pane, api=server.address)
    async with running(folder, server, pipe, Pane()) as again:
        await asyncio.sleep(0.3)
        assert not again.done()


async def test_only_one_with_the_same_token_also_from_another_folder(folder, server, pipe, pane, shared):
    server.works()
    other = folder / "second checkout"
    other.mkdir()
    (other / ".env").write_text(f"ZALO_BOT_TOKEN={TOKEN}\n", encoding="utf-8")
    async with running(folder, server, pipe, pane):
        await pane.shows("bot.Agents")
        with pytest.raises(CannotStart, match="already"):
            await asyncio.wait_for(app.run(other, pipe.name, Pane(), api=server.address), 5)
        names = [path.name for path in shared.iterdir()]
        assert names and not any(part in name for part in TOKEN.split(":") for name in names)

        (other / ".env").write_text(f"ZALO_BOT_TOKEN={TOKEN}x\n", encoding="utf-8")
        async with running(other, server, pipe, Pane()) as another_bot:
            await asyncio.sleep(0.3)
            assert not another_bot.done()
    (other / ".env").write_text(f"ZALO_BOT_TOKEN={TOKEN}\n", encoding="utf-8")
    async with running(other, server, pipe, Pane()) as again:
        await asyncio.sleep(0.3)
        assert not again.done()


# --- The commands for the PC ---

async def test_check_changes_nothing_and_takes_no_message(folder, server, pipe, pane):
    server.works()
    before = {path.name for path in folder.iterdir()}

    assert await app.check(folder, pipe.name, pane, api=server.address) is True

    assert "bot.Agents" in pane.text and "0.9.5" in pane.text and "review - claude" in pane.text
    assert TOKEN not in pane.text
    assert {method for method, _ in server.calls} == {"getMe", "getWebhookInfo"}
    assert {method for method, _ in pipe.calls} <= READ_ONLY and len(pipe.subscribed) == 1
    assert {path.name for path in folder.iterdir()} == before


async def test_check_names_each_problem(folder, server, pipe, pane):
    server.gives("getMe", refused(401, f"Unauthorized {TOKEN}"))
    await pipe.stop()

    assert await app.check(folder, pipe.name, pane, api=server.address) is False

    assert "Zalo: " in pane.text and "401" in pane.text and "Herdr: " in pane.text and TOKEN not in pane.text


async def test_check_says_what_is_hidden(folder, server, pipe, pane):
    server.works()
    (folder / "settings.toml").write_text("hidden_folders = ['D:\\work']", encoding="utf-8")

    await app.check(folder, pipe.name, pane, api=server.address)

    assert "hidden" in pane.text


async def test_reset_pairing(folder, server, pipe, pane):
    server.works()
    async with running(folder, server, pipe, pane):
        await pair(server, pane)
        assert app.main(["reset-pairing", "--folder", str(folder)]) == 0
        before = len(server.calls)
        server.writes("list")
        await asyncio.sleep(0.5)

    assert all(method == "getUpdates" for method, _ in server.calls[before:])
    assert not (folder / "state" / "pairing.json").exists()


async def test_ctrl_c_stops_it_cleanly(folder, server, pipe):
    server.works()
    code = ("import signal, sys, threading; from zalo_bridge import app; "
            "threading.Timer(3, signal.raise_signal, [signal.SIGINT]).start(); "
            "sys.exit(app.main(['--folder', sys.argv[1]], api=sys.argv[2]))")
    program = await asyncio.create_subprocess_exec(
        sys.executable, "-c", code, str(folder), server.address, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        cwd=os.path.dirname(os.path.dirname(__file__)),
        env=os.environ | {"HERDR_SOCKET_PATH": pipe.name, "USERPROFILE": str(folder)})
    try:
        output, _ = await asyncio.wait_for(program.communicate(), 20)
    finally:
        if program.returncode is None:
            program.kill()
            await program.wait()
    text = output.decode(errors="replace")

    assert program.returncode == 0, text
    assert "Pairing code" in text and "Stopped" in text and "Traceback" not in text and TOKEN not in text
    log = (folder / "state" / "bridge.log").read_text(encoding="utf-8")
    assert "Connected to Herdr" in log and "Pairing code" not in log


def test_the_token_is_taken_out_of_every_log_line():
    record = logging.LogRecord("x", logging.ERROR, "f", 1, "at /bot%s/getMe", (TOKEN,), None)

    assert TOKEN.split(":")[1] not in app.WithoutToken(TOKEN).format(record)


@pytest.mark.parametrize("arguments, words", [([], "Herdr pane"), (["check"], "Herdr")])
def test_a_problem_is_said_in_plain_words(folder, monkeypatch, capsys, arguments, words):
    monkeypatch.setenv("HERDR_SOCKET_PATH", "")

    assert app.main([*arguments, "--folder", str(folder)], api="http://127.0.0.1:9") == 1

    assert words in capsys.readouterr().out
