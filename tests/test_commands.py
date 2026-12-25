"""What the paired owner can write, how old it may be, and what is logged."""

import logging

import pytest

from conftest import OWNER
from zalo_bridge.ports import ZaloError


@pytest.mark.parametrize("text", ["help", "Help", "HELP", " help \n"])
async def test_help_lists_the_commands(paired, text):
    [answer] = await paired.says(text)

    for command in ("list", "2", "2: text", "esc", "shutdown", "help"):
        assert command in answer


async def test_answers_go_to_the_owners_chat(paired):
    await paired.says("help")

    assert [chat for chat, _ in paired.zalo.sent] == [f"chat-of-{OWNER}"]


@pytest.mark.parametrize("text", ["shutdown", "Shutdown", " SHUTDOWN "])
async def test_shutdown_stops_the_bridge_and_says_so(paired, text):
    [answer] = await paired.says(text)

    assert "PC" in answer
    assert not paired.bridge.running


async def test_after_shutdown_nothing_is_acted_on(paired):
    await paired.says("shutdown")

    assert await paired.says("help") == []


async def test_shutdown_works_when_zalo_refuses_the_answer(paired):
    paired.zalo.refuse.append(ZaloError(429, "too many messages"))

    assert await paired.says("shutdown") == []
    assert not paired.bridge.running


async def test_an_answer_zalo_refuses_does_not_stop_the_bridge(paired, caplog):
    paired.zalo.refuse.append(ZaloError(500, "try later"))

    assert await paired.says("help") == []
    assert any(record.levelno == logging.ERROR for record in caplog.records)
    assert await paired.says("help")


@pytest.mark.parametrize("text", ["help me with the README", "please shutdown", "shutdown now", "shut down",
                                  "help\nshutdown", "/help"])
async def test_a_command_counts_only_as_the_whole_message(paired, text):
    [help_text] = await paired.says("help")

    [answer] = await paired.says(text)

    assert answer != help_text and "Not sent" in answer
    assert paired.bridge.running
    assert paired.herdr.calls == []


async def test_a_message_of_2_minutes_is_still_acted_on(paired):
    await paired.says("shutdown", age=120)

    assert not paired.bridge.running


@pytest.mark.parametrize("age", [121, 3600, -121])      # below 0: one of the two clocks is wrong
async def test_an_older_message_is_not_acted_on_and_the_owner_is_told(paired, age):
    [answer] = await paired.says("shutdown", age=age)

    assert "2 minutes" in answer
    assert paired.bridge.running
    assert paired.herdr.calls == []


async def test_a_message_without_a_time_is_not_acted_on(paired):
    [answer] = await paired.receives("shutdown", sent_at=None)

    assert "2 minutes" in answer
    assert paired.bridge.running


async def test_a_command_is_logged_with_who_when_and_kind_but_not_its_text(paired, caplog):
    caplog.set_level(logging.DEBUG)

    await paired.says("help")
    await paired.says("my password is hunter2")
    await paired.says("another hunter2", age=500)

    [help_line, text_line, old_line] = [record.getMessage() for record in caplog.records]
    assert all(OWNER in line for line in (help_line, text_line, old_line))
    assert "help" in help_line and "2026-12-26 03:00:00" in help_line
    assert "prompt" in text_line
    assert "too old" in old_line and "2026-12-26 02:51:40" in old_line
    assert "hunter2" not in caplog.text and "password" not in caplog.text


async def test_a_pairing_code_is_never_logged(world, caplog):
    caplog.set_level(logging.DEBUG)
    code = world.bridge.pairing.new_code()

    await world.says("WRNGCDE2")
    await world.says(code)

    assert caplog.records
    assert code not in caplog.text and "WRNGCDE2" not in caplog.text
