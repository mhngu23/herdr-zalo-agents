"""`last`, choosing an agent, and where a reply comes from."""

from dataclasses import replace

import pytest

from fakes import INPUT_BOX, WIDTH
from zalo_bridge.ports import HerdrError, ZaloError

BANNED = ZaloError(423, "banned words")


def tool_use(name="Bash"):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": name, "input": {}}]}}


def tool_result(content="out"):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": content}]}}


async def test_last_gives_the_reply_of_the_current_or_a_given_agent(two):
    two.reply("t1", "All **good**.\n")
    two.reply("t2", "Tiếng Việt 🎉")

    assert await two.says("last 2") == ["Last reply of 2, Team:\nTiếng Việt 🎉"]
    await two.says("1")
    assert await two.says("LAST") == ["Last reply of 1, Paper:\nAll **good**."]
    assert two.herdr.prompts == two.herdr.keys == []


async def test_last_without_a_current_agent_or_for_an_unknown_one(two):
    [answer] = await two.says("last")
    assert '"list"' in answer
    [answer] = await two.says("last 9")
    assert "no agent 9" in answer


async def test_choosing_an_agent_shows_its_last_reply(two):
    two.reply("t2", "Halfway there.")

    assert await two.says("2") == ["Now on 2, Team (working). Last reply:\nHalfway there."]


@pytest.mark.parametrize("records, expected", [
    (["Working on it.", tool_use(), tool_result(), "Done."], "Done."),
    (["Working on it.", tool_use(), tool_result()], "Working on it."),
    (["Final.", {"type": "user", "isSidechain": True, "message": {"content": "subagent prompt"}},
      {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "Subagent"}]}}],
     "Final."),
    (["Final.", {"type": "user", "isMeta": True, "message": {"content": "<local-command-stdout>"}},
      {"type": "system", "content": "x"}, {"type": "mode"}, {"message": None}, {"type": "assistant", "message": []}],
     "Final."),
    ([{"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "hmm"},
                                                    {"type": "text", "text": "A"},
                                                    {"type": "text", "text": "  "}]}}], "A"),
])
async def test_the_last_text_the_agent_wrote_since_the_last_prompt(two, records, expected):
    two.reply("t1", *records)

    assert await two.says("last 1") == [f"Last reply of 1, Paper:\n{expected}"]


async def test_a_reply_before_the_last_prompt_is_not_shown_as_the_last(two):
    two.reply("t1", "Old answer", {"type": "user", "message": {"content": [{"type": "text", "text": "next"}]}},
              tool_use())
    two.herdr.screens["pane-of-t1"] = "Running tests"

    assert await two.says("last 1") == ["The end of the screen of 1, Paper:\nRunning tests"]


async def test_the_session_counts_and_not_the_newest_transcript_in_the_folder(two):
    two.reply("t1", "From 1")
    two.reply("t2", "From 2")
    two.sessions.pop("t1")
    two.agent("t1", "Paper")

    [answer] = await two.says("last 1")

    assert "no reply" in answer and "From" not in answer


@pytest.mark.parametrize("session", ["", "../secret", "..\\D--work\\x", "*", "A" * 36,
                                     "00000000-0000-0000-0000-000000000000\n"])
async def test_a_session_id_that_is_not_one_is_not_looked_up(two, session):
    two.reply("t1", "x")
    [good] = two.projects.glob("*/*.jsonl")
    good.rename(two.projects / "secret.jsonl")
    two.herdr.agents[0] = replace(two.herdr.agents[0], session_id=session)
    two.herdr.screens["pane-of-t1"] = "screen"

    assert await two.says("last 1") == ["The end of the screen of 1, Paper:\nscreen"]


async def test_another_kind_of_agent_shows_the_end_of_its_screen(two):
    two.reply("t1", "x")
    two.agent("t1", "Paper", kind="codex")
    two.herdr.screens["pane-of-t1"] = "\n".join(f"line {n}   " for n in range(200)) + "\n\n  \n"

    [answer] = await two.says("last 1")

    assert answer.startswith("The end of the screen of 1, Paper:\n") and answer.endswith("line 198\nline 199")
    assert "line 100\n" not in answer


async def test_the_input_box_is_not_part_of_the_screen_that_is_shown(two):
    two.herdr.screens["pane-of-t1"] = "Running tests\n" + INPUT_BOX

    assert await two.says("last 1") == ["The end of the screen of 1, Paper:\nRunning tests"]


SECRET = "abcdefghijklmnopqrstuvwxyz"


@pytest.mark.parametrize("command, indent", [
    ("API_KEY={}", ""), ("API_KEY={}", "  "), ("DB_PASSWORD='{}'", "     "), ("sk-{}", "  "),
    ("Authorization: Bearer {}", "  "), ("mysql -u root -p{}", ""), ("API_KEY={}", " │ "), ("Bearer {}", " │ "),
])
async def test_a_secret_on_the_screen_is_masked_also_when_it_goes_on_in_the_next_line(two, command, indent):
    command = command.format(SECRET)
    for cut in range(command.index(SECRET), len(command)):
        for edge in (0, 2):         # some lines end a little before the edge
            first, rest = f"{indent}{'x' * (WIDTH - edge - len(indent) - cut - 1)} {command[:cut]}", command[cut:]
            two.herdr.screens["pane-of-t1"] = f"{first.rstrip()}\n{indent}{rest} yy\n  the next line\n{INPUT_BOX}"

            [answer] = await two.says("last 1")

            seen = answer.replace("\n", "").replace("│", "").replace(" ", "")
            assert not [at for at in range(20) if SECRET[at:at + 6] in seen], (cut, answer)
            assert "[redacted]" in answer and answer.endswith("yy\n  the next line")


async def test_a_reply_after_a_huge_tool_result_is_found_and_one_before_is_not(two):
    huge = tool_result("x" * 400_000)       # over the limit of the test bridge
    two.reply("t1", huge, "After")
    two.reply("t2", "Before", huge)

    assert await two.says("last 1") == ["Last reply of 1, Paper:\nAfter"]
    [answer] = await two.says("last 2")
    assert "no reply" in answer


async def test_a_waiting_agent_does_not_show_its_dialog_as_a_reply(two):
    two.agent("t2", "Team", "blocked")
    two.herdr.screens["pane-of-t2"] = "Do you want to proceed?"

    [answer] = await two.says("last 2")
    assert '"show 2"' in answer and "proceed" not in answer
    assert await two.says("2") == ["Now on 2, Team (WAITING FOR YOU)."]


async def test_no_reply_and_no_screen(two):
    two.herdr.refuse_in["read_screen"] = HerdrError("pipe D:\\x")

    assert await two.says("last 1") == ["There is no reply to show from 1, Paper."]
    assert await two.says("1") == ["Now on 1, Paper (idle)."]


@pytest.mark.parametrize("line", ["", "word ", "a line of forty characters, more or less\n"])
@pytest.mark.parametrize("length", [1800, 1950, 3000, 3770])
async def test_a_long_reply_comes_in_two_messages(two, length, line):
    text = ((line or "x") * length)[:length].strip()
    two.reply("t1", text)

    answers = await two.says("last 1")

    assert len(answers) == (1 if length == 1800 else 2)
    assert "".join("".join(answers).split()) == "Lastreplyof1,Paper:" + "".join(text.split())


async def test_a_longer_reply_comes_as_a_file(two):
    text = "Đoạn đầu\n" + "a line\n" * 1000 + "the end"
    two.reply("t2", text)

    assert await two.says("last 2") == []

    assert two.zalo.files == [("chat-of-owner-1", "reply-2.txt", text.encode(), "Last reply of 2, Team")]


async def test_choosing_an_agent_with_a_long_reply_shows_its_ending(two):
    two.reply("t1", "a line\n" * 1000 + "the end")

    [answer] = await two.says("1")

    assert answer.startswith("Now on 1, Paper (idle). Last reply is long") and '"last 1"' in answer
    assert answer.endswith("a line\nthe end")


async def test_a_file_that_zalo_does_not_take(two):
    two.reply("t2", "x" * 9000)
    two.zalo.refuse.append(ZaloError(500, "try later"))

    [answer] = await two.says("last 2")

    assert "2, Team" in answer and "file" in answer


@pytest.mark.parametrize("length", [10, 3000, 9000])
@pytest.mark.parametrize("command", ["last 2", "2"])
async def test_a_reply_with_banned_words_is_replaced_by_a_notice(two, length, command):
    two.reply("t2", "b" * length)
    two.zalo.refuse.append(BANNED)

    [answer] = await two.says(command)

    assert "2, Team" in answer and "refused" in answer and "PC" in answer and "bbb" not in answer


async def test_another_answer_with_banned_words_is_replaced_by_a_notice(two):
    two.zalo.refuse.append(BANNED)

    [answer] = await two.says("list")

    assert "refused" in answer and "Paper" not in answer
