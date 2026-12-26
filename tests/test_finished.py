"""Messages the owner did not ask for: an agent has finished."""

import pytest

from fakes import INPUT_BOX, recorded
from zalo_bridge.ports import AgentGone, HerdrError, StateChanged, ZaloError

DONE_2 = "2, Team, finished. Last reply:\nAll done."


@pytest.fixture
def busy(two):
    """Agent 2 works, and will have a reply."""
    two.reply("t2", "All done.")
    return two


async def test_a_finished_agent_is_told_with_its_reply(busy):
    assert await busy.finish("t2", "done") == [DONE_2]
    assert await busy.passes(20) == []


async def test_idle_counts_as_finished_after_5_seconds(busy):
    await busy.turns("t2", "idle")

    assert await busy.passes(4.5) == []
    assert await busy.passes(0.5) == [DONE_2]


async def test_an_agent_that_works_again_within_5_seconds_has_not_finished(busy):
    for state in ("idle", "working", "idle", "working"):
        await busy.turns("t2", state)
        assert await busy.passes(3) == []

    assert await busy.finish("t2", "idle") == [DONE_2]


async def test_one_message_a_turn_when_the_state_flickers(busy):
    assert await busy.finish("t2") == [DONE_2]

    for state in ("idle", "done", "working", "done", "working", "idle", "unknown", "done"):
        await busy.turns("t2", state)
        assert await busy.passes(2) == []
    assert await busy.passes(20) == []


async def test_looking_at_a_finished_agent_on_the_pc_does_not_tell_again(busy):
    await busy.turns("t2", "done")
    await busy.turns("t2", "idle")      # Herdr's word for a finished agent that was seen

    assert await busy.passes(20) == [DONE_2]


async def test_every_turn_is_told_also_with_the_same_reply(busy):
    assert await busy.finish("t2") == [DONE_2]
    assert await busy.finish("t2") == [DONE_2]


async def test_a_quick_turn_from_zalo_with_the_same_reply_is_told(busy):
    await busy.finish("t2")
    await busy.says("2: again")
    await busy.turns("t2", "working")
    await busy.turns("t2", "done")

    assert await busy.passes(5) == [DONE_2]


async def test_a_turn_too_quick_to_be_seen_working_is_told(busy):
    await busy.finish("t2")
    busy.reply("t2", "Second.")
    busy.agent("t2", "Team", "working")
    busy.agent("t2", "Team", "idle")
    await busy.bridge.on_event(StateChanged("pane-of-t2", "working"))
    await busy.bridge.on_event(StateChanged("pane-of-t2", "idle"))

    assert await busy.passes(6) == ["2, Team, finished. Last reply:\nSecond."]


async def test_agents_that_had_finished_before_the_start_are_not_told(busy):
    busy.agent("t1", "Paper", "done")
    busy.agent("t3", "Other", "idle")
    busy.restart()
    await busy.connects()
    await busy.connects()

    assert await busy.passes(20) == []


async def test_an_agent_working_at_the_start_is_told(busy):
    busy.restart()
    await busy.connects()

    assert await busy.finish("t2") == [DONE_2]


async def test_an_agent_that_waited_and_then_finished_is_told(busy):
    assert len(await busy.asks("t2", recorded("bash-short"))) == 1
    busy.shows("t2", INPUT_BOX)

    assert await busy.finish("t2", "idle") == [DONE_2]


async def test_a_closed_agent_is_not_told(busy):
    await busy.turns("t2", "done")
    busy.close("t2")

    assert await busy.passes(20) == []


async def test_an_agent_that_finished_while_herdr_was_away_is_told(busy):
    busy.herdr.refuse = HerdrError("no pipe")
    await busy.turns("t2", "done")
    assert await busy.passes(20) == []
    busy.herdr.refuse = None

    assert await busy.passes(20) == [DONE_2]


async def test_a_hidden_agent_is_never_told(busy):
    busy.settings_file.write_text("hidden_folders = ['D:\\work']", encoding="utf-8")
    busy.restart()
    await busy.connects()

    assert await busy.finish("t2") == []


async def test_nothing_goes_out_before_pairing_or_after_it_was_reset(busy):
    busy.bridge.pairing.reset()
    assert await busy.finish("t2") == []

    await busy.pair()
    assert await busy.passes(20) == []


async def test_nothing_goes_out_after_shutdown(busy):
    await busy.says("shutdown")

    assert await busy.finish("t2") == []


async def test_a_long_reply_is_told_by_its_ending(busy):
    busy.reply("t2", "a line\n" * 1000 + "the end")

    [answer] = await busy.finish("t2")

    assert answer.startswith("2, Team, finished.") and '"last 2"' in answer and answer.endswith("the end")


async def test_a_reply_of_two_messages_is_told_whole(busy):
    busy.reply("t2", "word " * 700)

    answers = await busy.finish("t2")

    assert len(answers) == 2 and " ".join(answers).count("word") == 700


async def test_an_agent_without_a_transcript_is_told_with_its_screen(two):
    two.herdr.screens["pane-of-t2"] = "the screen"

    assert await two.finish("t2") == ["2, Team, finished. The end of the screen:\nthe screen"]


async def test_a_turn_that_ends_without_a_reply_is_told_in_one_line_without_the_screen(two):
    interrupted = {"type": "user", "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]}}
    two.reply("t2", "I'll run the tests.", interrupted)
    two.shows("t2", "the screen\n" + INPUT_BOX)

    assert await two.finish("t2", "idle") == ["2, Team, stopped without a reply."]
    assert await two.passes(20) == []
    assert await two.says("last 2") == ["The end of the screen of 2, Team:\nthe screen"]


async def test_a_transcript_that_does_not_show_how_the_turn_ended_is_not_taken_for_one_without_a_reply(two):
    huge = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x" * 400_000}]}}
    two.reply("t2", "Before", huge)         # over the limit of the test bridge
    two.shows("t2", "the screen")

    assert await two.finish("t2") == ["2, Team, finished. The end of the screen:\nthe screen"]


async def test_a_finish_is_told_while_the_screen_cannot_be_read(busy):
    """Such as in a pane that stays scrolled up on the PC."""
    busy.herdr.refuse_in["read_screen"] = HerdrError("scrolled up")

    assert await busy.finish("t2") == [DONE_2]
    assert await busy.passes(600) == []


async def test_a_finish_without_a_transcript_or_a_screen_is_told_in_one_line(two):
    two.herdr.refuse_in["read_screen"] = HerdrError("scrolled up")

    [text] = await two.finish("t2")

    assert text.startswith("2, Team, finished") and "screen can't be read" in text and "\n" not in text
    assert await two.passes(600) == []


async def test_an_agent_that_goes_away_at_the_end_has_not_finished(busy):
    busy.herdr.refuse_in["read_screen"] = AgentGone("no pane")

    assert await busy.finish("t2") == []


LONG = "word " * 700


async def half_arrives(world, ask, more_errors=0):
    """Zalo takes the first of two messages."""
    send, count = world.zalo.send_text, 0

    async def fails(chat, text):
        nonlocal count
        count += 1
        if 2 <= count <= 2 + more_errors:
            raise ZaloError(None, "no network")
        await send(chat, text)

    world.zalo.send_text = fails
    return await ask()


@pytest.mark.parametrize("ask", [lambda two: two.finish("t2"), lambda two: two.says("2"),
                                 lambda two: two.says("last 2")])
async def test_the_owner_is_told_when_the_end_of_a_reply_did_not_arrive(two, ask):
    two.reply("t2", LONG)
    await half_arrives(two, lambda: ask(two), more_errors=2)
    texts = await two.passes(600)

    sent = [text for _, text in two.zalo.sent]
    assert len(sent) == 2 and "word" in sent[0]
    assert "did not arrive" in sent[1] and "2, Team" in sent[1] and '"last 2"' in sent[1] and "word" not in sent[1]
    assert texts[-1:] == sent[1:]

    answers = await two.says("last 2")
    assert len(answers) == 2 and " ".join(answers).count("word") == 700


async def test_a_missing_end_that_was_asked_for_is_not_told_any_more(two):
    two.reply("t2", LONG)
    await half_arrives(two, lambda: two.says("last 2"))
    await two.says("last 2")

    assert await two.passes(600) == []


async def test_a_missing_end_is_not_told_to_another_account(two):
    two.reply("t2", LONG)
    await half_arrives(two, lambda: two.says("last 2"))
    two.bridge.pairing.reset()
    await two.pair("new-phone")

    assert await two.passes(600) == []


async def test_banned_words_in_a_reply(busy):
    busy.zalo.refuse.append(ZaloError(423, "banned words"))

    [answer] = await busy.finish("t2")

    assert "2, Team, finished" in answer and "All done" not in answer
    assert await busy.passes(120) == []


async def test_a_message_that_zalo_did_not_take_is_sent_later(busy):
    busy.zalo.refuse.append(ZaloError(None, "no network"))
    assert await busy.finish("t2") == []

    assert await busy.passes(61) == [DONE_2]
    assert await busy.passes(600) == []


async def test_it_gives_up_in_the_end(busy):
    busy.zalo.refuse += [ZaloError(500, "no")] * 5
    await busy.finish("t2")
    await busy.passes(3 * 3600)

    assert busy.zalo.sent == [] and busy.zalo.refuse == []


# --- mute ---

async def test_mute_silences_one_agent(busy):
    assert await busy.says("mute 2") == ['Muted: no "finished" messages of 2, Team.']
    [answer] = await busy.says("list")
    assert answer.splitlines()[:2] == ["1  Paper - idle", "2  Team - working (muted)"]

    assert await busy.finish("t2") == []
    assert len(await busy.finish("t1")) == 1

    assert await busy.says("unmute 2") == ["Unmuted 2, Team."]
    assert await busy.passes(20) == []
    assert await busy.finish("t2") == [DONE_2]


async def test_mute_silences_everything_not_asked_for(busy):
    await busy.says("2")
    [answer] = await busy.says("Mute")
    assert "only get answers" in answer
    [answer] = await busy.says("list")
    assert "Muted" in answer and "(muted)" not in answer

    assert await busy.finish("t1") == await busy.finish("t2") == []
    assert await busy.says("last 2")

    assert await busy.says("unmute") == ["Unmuted."]
    assert await busy.finish("t2") == [DONE_2]


async def test_mutes_are_kept_across_a_restart(busy):
    await busy.says("mute 2")
    await busy.says("mute")
    busy.restart()
    await busy.connects()

    assert await busy.finish("t2") == []
    assert await busy.says("unmute") == ["Unmuted. Still muted: 2."]
    assert await busy.finish("t2") == []


async def test_unmuting_one_agent_while_everything_is_muted(busy):
    await busy.says("mute")

    [answer] = await busy.says("unmute 2")

    assert "still muted" in answer


async def test_mute_for_an_unknown_agent(busy):
    [answer] = await busy.says("mute 9")

    assert "no agent 9" in answer


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"all": 0, "agents": []}', '{"all": false, "agents": ["2"]}',
                                     '{"all": true, "agents'])
async def test_with_a_damaged_mutes_file_nothing_is_muted_and_that_is_logged(busy, caplog, content):
    (busy.state_folder / "mutes.json").write_text(content)
    busy.restart()
    await busy.connects()

    assert "mutes.json" in caplog.text and "nothing is muted" in caplog.text
    assert await busy.finish("t2") == [DONE_2]
    [answer] = await busy.says("list")
    assert "uted" not in answer
    await busy.says("mute 2")
    assert await busy.finish("t2") == []


async def test_a_mute_that_cannot_be_saved(busy, monkeypatch):
    def disk_full(*_):
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", disk_full)
    [answer] = await busy.says("mute 2")

    assert "Nothing was changed" in answer
    assert await busy.finish("t2") == [DONE_2]
