"""Who may talk to the bridge."""

import logging
import os

import pytest

from conftest import OWNER

NOT_THE_CODE = "00000000"       # a code never holds a 0


async def test_the_code_shown_on_the_pc_pairs_the_account_that_sends_it(world):
    code = world.bridge.pairing.new_code()

    [answer] = await world.says(code)

    assert "Paired" in answer
    assert await world.is_paired()


async def test_the_code_may_be_typed_in_small_letters_and_with_spaces_around(world):
    code = world.bridge.pairing.new_code()

    assert await world.says(f" {code.lower()}\n")


async def test_the_pairing_is_kept_after_a_restart(paired):
    paired.restart()

    assert await paired.is_paired()


async def test_nobody_gets_an_answer_before_pairing(world):
    world.bridge.pairing.new_code()

    for text in ("help", "shutdown", "hello", "", NOT_THE_CODE):
        assert await world.says(text) == []
    assert world.bridge.running
    assert world.herdr.calls == []


async def test_nothing_pairs_when_the_pc_shows_no_code(world):
    for text in ("", "None", NOT_THE_CODE):
        assert await world.says(text) == []
    assert not await world.is_paired()


async def test_the_code_works_for_10_minutes(world):
    code = world.bridge.pairing.new_code()
    world.clock.advance(10 * 60 - 1)

    assert await world.says(code)


async def test_the_code_is_dead_after_10_minutes(world):
    code = world.bridge.pairing.new_code()
    world.clock.advance(10 * 60)

    assert await world.says(code) == []
    assert not await world.is_paired()


async def test_the_fifth_try_may_still_be_right(world):
    code = world.bridge.pairing.new_code()
    for _ in range(4):
        await world.says(NOT_THE_CODE)

    assert await world.says(code)


async def test_five_wrong_tries_by_anyone_end_the_code(world):
    code = world.bridge.pairing.new_code()
    for number in range(5):
        await world.says(NOT_THE_CODE, user=f"stranger-{number}")

    assert await world.says(code) == []
    assert not await world.is_paired()


async def test_ordinary_text_is_not_counted_as_a_try(world):
    code = world.bridge.pairing.new_code()
    for _ in range(10):
        await world.says("hello, is this the bot?")

    assert await world.says(code)


async def test_a_new_code_ends_the_old_one(world):
    old = world.bridge.pairing.new_code()
    new = world.bridge.pairing.new_code()

    assert await world.says(old) == []
    assert await world.says(new)


async def test_a_code_sent_more_than_2_minutes_ago_does_not_pair(world):
    code = world.bridge.pairing.new_code()

    assert await world.says(code, age=121) == []
    assert not await world.is_paired()


async def test_a_code_does_not_pair_a_group(world):
    code = world.bridge.pairing.new_code()

    assert await world.says(code, chat="group-1", private=False) == []
    assert not await world.is_paired()


async def test_a_second_account_cannot_pair(world):
    code = world.bridge.pairing.new_code()
    await world.says(code)

    assert await world.says(code, user="stranger") == []
    assert not await world.is_paired("stranger")
    assert await world.is_paired()


async def test_no_new_code_is_made_while_an_account_is_paired(paired):
    with pytest.raises(RuntimeError):
        paired.bridge.pairing.new_code()


async def test_a_reset_on_the_pc_makes_room_for_another_account(paired):
    paired.bridge.pairing.reset()

    assert not await paired.is_paired()
    await paired.pair("new-phone")
    assert await paired.is_paired("new-phone")
    assert not await paired.is_paired(OWNER)


async def test_a_reset_ends_an_open_code(world):
    code = world.bridge.pairing.new_code()
    world.bridge.pairing.reset()

    assert await world.says(code) == []


async def test_a_reset_reaches_a_bridge_that_is_already_running(paired):
    running = paired.bridge
    paired.restart()
    paired.bridge.pairing.reset()
    paired.bridge = running

    assert not await paired.is_paired()


@pytest.mark.parametrize("text", ["help", "shutdown", "list", "1: do it", "yes K7QF", "esc", NOT_THE_CODE])
async def test_a_stranger_gets_no_message_and_reaches_nothing(paired, text):
    assert await paired.says(text, user="stranger") == []
    assert await paired.says(text, user="stranger", age=500) == []

    assert paired.zalo.sent == paired.zalo.files == []
    assert paired.herdr.calls == []
    assert paired.bridge.running


@pytest.mark.parametrize("text", ["help", "shutdown", "hello"])
async def test_a_group_gets_no_message_even_when_the_owner_writes_there(paired, text):
    assert await paired.says(text, chat="group-1", private=False) == []
    assert await paired.says(text, private=False) == []
    assert await paired.says(text, private=False, age=500) == []

    assert paired.zalo.sent == paired.zalo.files == []
    assert paired.herdr.calls == []
    assert paired.bridge.running


@pytest.mark.parametrize("content", [
    b"", b"{", b"\xff\xfe\x00", b"null", b"[]", b"{}", b'"owner-1"', b"[" * 100_000,
    b'{"user_id": "owner-1"}', b'{"user_id": "", "chat_id": ""}', b'{"user_id": 1, "chat_id": 2}',
], ids=lambda content: repr(content[:24]))
async def test_a_damaged_pairing_file_means_nobody_is_paired(paired, caplog, content):
    file = paired.state_folder / "pairing.json"
    file.write_bytes(content)
    paired.restart()

    assert not await paired.is_paired()
    assert any(record.levelno == logging.ERROR for record in caplog.records)

    await paired.pair()
    assert await paired.is_paired()


async def test_a_pairing_that_cannot_be_saved_does_not_count(world, monkeypatch, caplog):
    code = world.bridge.pairing.new_code()

    def disk_full(*_):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", disk_full)
        assert await world.says(code) == []

    assert any(record.levelno == logging.ERROR for record in caplog.records)
    world.restart()
    assert not await world.is_paired()


async def test_a_failed_write_leaves_the_old_file_whole(paired, monkeypatch):
    from zalo_bridge.state import read_json, write_json
    file = paired.state_folder / "pairing.json"
    before = read_json(file)

    def power_cut(*_):
        raise OSError("power cut")

    monkeypatch.setattr(os, "fsync", power_cut)
    with pytest.raises(OSError):
        write_json(file, {"something": "else"})

    assert read_json(file) == before
