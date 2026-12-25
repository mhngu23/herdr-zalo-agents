"""The 3000 messages a month, and what Zalo says when there were too many."""

import json
import logging
from datetime import UTC, datetime

import pytest

from fakes import recorded
from zalo_bridge.ports import ZaloError

DONE_2 = "2, Team, finished. Last reply:\nAll done."


def used(world, sent, month="2026-12", **more):
    """So many messages were sent this month, as the state file says it."""
    data = {"month": month, "sent": sent, "warned": False, "prompted": []} | more
    (world.state_folder / "quota.json").write_text(json.dumps(data))
    world.reply("t1", "One.")
    world.reply("t2", "All done.")
    world.restart()


async def test_at_2400_there_is_one_warning_and_only_prompted_agents_are_told(two):
    used(two, 2397)
    await two.connects()
    assert await two.finish("t1") == ["1, Paper, finished. Last reply:\nOne."]
    assert await two.says("1: go on") == ["Sent to 1, Paper."]

    first, warning = await two.finish("t2")
    assert first == DONE_2 and "2400" in warning

    assert await two.finish("t2") == []
    assert await two.finish("t1") == ["1, Paper, finished. Last reply:\nOne."]
    assert await two.says("2: go on") == ["Sent to 2, Team."]
    assert await two.finish("t2") == [DONE_2]


async def test_requests_are_told_as_long_as_there_is_any_quota(two):
    used(two, 2900, warned=True)
    await two.connects()

    [text] = await two.asks("t2", recorded("bash-short"))

    assert "asks for permission" in text


async def test_the_count_the_warning_and_the_prompted_agents_survive_a_restart(two):
    used(two, 2398)
    await two.connects()
    assert len(await two.says("2: hi")) == 1
    assert len(await two.says("help")) == 2
    two.restart()
    await two.connects()

    assert len(await two.says("help")) == 1
    assert await two.finish("t1") == []
    assert await two.finish("t2") == [DONE_2]


async def test_files_and_each_part_count_but_refused_messages_do_not(two):
    used(two, 2396)
    two.reply("t2", "word " * 700)
    two.zalo.refuse.append(ZaloError(500, "try later"))
    assert await two.says("help") == []
    assert len(await two.says("last 2")) == 2       # 2398
    two.reply("t2", "x" * 9000)
    assert await two.says("last 2") == []           # 2399, a file

    assert len(await two.says("help")) == 2


async def test_a_new_month_in_vietnam_starts_from_zero(two):
    two.clock.time = datetime(2026, 12, 31, 16, 59, tzinfo=UTC)
    used(two, 2500, warned=True)
    await two.connects()
    assert await two.finish("t2") == []

    two.clock.time = datetime(2026, 12, 31, 17, 0, tzinfo=UTC)

    assert await two.finish("t2") == [DONE_2]


@pytest.mark.parametrize("content", ["", "[]", "{}",
                                     '{"month": "2026-12", "sent": -1, "warned": false, "prompted": []}'])
async def test_a_damaged_count_is_taken_for_a_tight_one(two, content, caplog):
    used(two, 0)
    (two.state_folder / "quota.json").write_text(content)
    two.restart()
    await two.connects()

    assert await two.finish("t2") == []
    _, warning = await two.says("help")
    assert "2400" in warning
    assert any(record.levelno == logging.ERROR for record in caplog.records)


async def test_no_warning_while_everything_is_muted(two):
    used(two, 2450)

    assert len(await two.says("mute")) == 1
    assert len(await two.says("unmute")) == 2


async def test_too_many_messages_stop_the_sending_for_an_hour(two, caplog):
    two.reply("t2", "All done.")
    two.zalo.refuse.append(ZaloError(429, "too many"))
    assert await two.finish("t2") == []
    assert "too many messages" in caplog.text
    two.zalo.refuse.append(ZaloError(500, "a second call"))

    assert await two.passes(3500) == []
    assert len(two.zalo.refuse) == 1        # nothing was even tried
    two.zalo.refuse.clear()
    assert await two.passes(200) == [DONE_2]


async def test_the_next_command_ends_the_stop(two):
    two.reply("t2", "All done.")
    two.zalo.refuse.append(ZaloError(429, "too many"))
    await two.finish("t2")
    await two.passes(60)

    assert await two.says("list")
    assert await two.passes(2) == [DONE_2]
