"""Choosing an agent, sending it prompts, and interrupting it."""

import pytest

from fakes import RULE, recorded
from zalo_bridge.ports import AgentBlocked, AgentGone, HerdrError, ZaloError


async def test_a_number_chooses_the_agent_for_plain_text(two):
    [answer] = await two.says(" 2 ")
    assert answer == "Now on 2, Team (working)."
    assert two.herdr.prompts == two.herdr.keys == []

    [answer] = await two.says("also check the README links\nand Tiếng Việt: được không?")
    assert answer == "Sent to 2, Team."
    assert two.herdr.prompts == [("pane-of-t2", "also check the README links\nand Tiếng Việt: được không?")]


@pytest.mark.parametrize("message, sent", [
    ("1: run the tests", "run the tests"), ("1:run the tests", "run the tests"), (" 1 :  a\nb ", "a\nb"),
    ("1: list", "list"), ("1: 2", "2"), ("1: yes", "yes"), ("1: shutdown", "shutdown"), ("1: /compact", "/compact"),
])
async def test_a_prompt_with_a_number_leaves_the_current_agent(two, message, sent):
    await two.says("2")

    [answer] = await two.says(message)
    assert answer == "Sent to 1, Paper."
    await two.says("go on")

    assert two.herdr.prompts == [("pane-of-t1", sent), ("pane-of-t2", "go on")]
    assert two.bridge.running


async def test_plain_text_without_a_current_agent_goes_nowhere(two):
    await two.says("1: hi")
    two.herdr.prompts.clear()

    [answer] = await two.says("do it")

    assert "Not sent" in answer and '"list"' in answer
    assert two.herdr.prompts == two.herdr.keys == []


async def test_after_a_restart_no_agent_is_current(two):
    await two.says("2")
    two.restart()

    [answer] = await two.says("do it")

    assert "Not sent" in answer
    assert two.herdr.prompts == two.herdr.keys == []


async def test_a_new_pairing_starts_without_a_current_agent(two):
    await two.says("2")
    two.bridge.pairing.reset()
    await two.pair("new-phone")

    [answer] = await two.says("do it", user="new-phone")

    assert "Not sent" in answer
    assert two.herdr.prompts == two.herdr.keys == []


@pytest.mark.parametrize("text", ["9", "9: hi", "0: hi", "esc 9"])
async def test_an_unknown_number(two, text):
    [answer] = await two.says(text)

    assert "no agent" in answer
    assert two.herdr.prompts == two.herdr.keys == []


async def test_after_a_choice_that_failed_text_does_not_reach_the_agent_before(two):
    await two.says("1")
    [answer] = await two.says("9")
    assert "no agent 9" in answer and "No agent is chosen" in answer

    await two.says("push it")

    assert two.herdr.prompts == two.herdr.keys == []


async def test_after_a_choice_that_came_too_late_text_does_not_reach_the_agent_before(two):
    await two.says("1")
    await two.says("2", age=130)

    await two.says("push it", age=100)

    assert two.herdr.prompts == two.herdr.keys == []


async def test_the_current_agent_is_gone(two):
    await two.says("2")
    two.close("t2")
    two.agent("t3", "Other", pane="pane-of-t2")

    [answer] = await two.says("do it")
    assert "Not sent" in answer and "2" in answer
    [answer] = await two.says("list")
    assert answer.endswith("Current: none")

    assert two.herdr.prompts == two.herdr.keys == []


async def test_a_waiting_agent_gets_no_prompt(two):
    two.agent("t2", "Team", "blocked")
    [answer] = await two.says("2")
    assert answer == "Now on 2, Team (WAITING FOR YOU)."

    for text in ("2: hi", "hi"):
        [answer] = await two.says(text)
        assert "Not sent" in answer and "2, Team" in answer and '"show 2"' in answer

    assert "prompt" not in two.herdr.calls
    assert two.herdr.keys == []


@pytest.mark.parametrize("error, expected", [
    (AgentBlocked("agent_blocked"), '"show 2"'),
    (AgentGone("no pane"), "gone"),
    (HerdrError("pipe D:\\broken"), "may not have arrived"),
])
async def test_herdr_refuses_the_prompt(two, error, expected):
    two.herdr.refuse_in["prompt"] = error

    [answer] = await two.says("2: hi")

    assert "2, Team" in answer and expected in answer and "Sent to" not in answer
    assert "broken" not in answer
    assert two.herdr.prompts == two.herdr.keys == []


@pytest.mark.parametrize("text", [
    "yes", "no", "pick", "Yes", "yes K7QF", "YES k7qf", "no K7QF", "pick K7QF 2", "pick 2", "yes.", '"yes K7QF"',
    "yes: K7QF", "yes-K7QF", "yesK7QF", "pickK7QF 2", "yes\nK7QF", "yes K7Q", "yes K7-QF", "no K7QFF.", "pick K7QF",
    "pick: K7Q, 2",
])
async def test_what_looks_like_an_answer_is_never_forwarded(two, text):
    await two.says("1")

    [answer] = await two.says(text)

    assert "Not sent" in answer and "code" in answer and '"2: yes"' in answer
    assert two.herdr.prompts == two.herdr.keys == []


@pytest.mark.parametrize("text", ["nobody uses this function", "nothing", "yesterday's bug is back", "no-op it",
                                  "Picking a name is next", "list the open bugs", "esc 2 is broken", "20261226",
                                  "help me", "http://example.org: look", "no, use the other file",
                                  "yes please go on", "yes, do it", "no\nuse the other file", "pick the second one",
                                  "yes absolutely"])
async def test_ordinary_text_is_a_prompt(two, text):
    await two.says("1")

    assert await two.says(text) == ["Sent to 1, Paper."]
    assert two.herdr.prompts == [("pane-of-t1", text)]


@pytest.mark.parametrize("text", ["/clear", "/compact keep the API notes", "/code-review high", "/my-plugin:skill x",
                                  "/mcp__github__review 12", "/etc/hosts is wrong", "what does /permissions do?",
                                  "/run", "/ship", "/design", "/review", "/init", "/plan it", "/security-review",
                                  "exit code 1 again", "quit the loop early", ":q is vim"])
async def test_skills_and_harmless_slash_commands_pass(two, text):
    await two.says("1")

    assert await two.says(text) == ["Sent to 1, Paper."]
    assert two.herdr.prompts == [("pane-of-t1", text)]


@pytest.mark.parametrize("command", [
    "/permissions", "/allowed-tools", "/config", "/settings", "/hooks", "/mcp", "/plugin", "/add-dir D:\\", "/sandbox",
    "/login", "/logout", "/exit", "/quit", "/Permissions", "/MCP disable all", "/model opus", "/config\nx",
    "/perm", "/",       # Claude Code may complete the start of a name when enter is pressed
    "/per\u200bmissions",
    "/auto-mode-setup", "/background", "/bg", "/stop", "/restart", "/update", "/project", "/skills", "/reload-skills",
    "/import", "/rewind", "/checkpoint", "/undo", "/branch", "/bug", "/feedback", "/share", "/heapdump",
    "/rate-limit-options",
    "exit", "quit", ":q", ":q!", ":wq", ":wq!", "Exit", "QUIT", ":Q", "e\u200bxit",
])
async def test_commands_that_change_claude_code_itself_are_not_sent(two, command):
    await two.says("1")

    for text in (command, f"2: {command}", f"\u200b {command}"):
        [answer] = await two.says(text)
        assert "Not sent" in answer and "PC" in answer

    assert two.herdr.prompts == two.herdr.keys == []


@pytest.mark.parametrize("text", ["10:30 is the meeting", "1:1 mapping", "2:", "2:  \n"])
async def test_what_may_or_may_not_name_an_agent_goes_nowhere(two, text):
    await two.says("1")

    [answer] = await two.says(text)

    assert "Not sent" in answer
    assert two.herdr.prompts == two.herdr.keys == []


@pytest.mark.parametrize("text", ["!del file", "1: !del file", "1:  ! del file", "\x1b!del", "\u200b!del",
                                  "\uff01del file"])
async def test_a_shell_command_is_not_sent(two, text):
    await two.says("1")

    [answer] = await two.says(text)

    assert "Not sent" in answer and '"!"' in answer
    assert two.herdr.prompts == two.herdr.keys == []


async def test_control_characters_do_not_reach_the_terminal(two):
    await two.says("1: a\x1b[201~\x03b\r\nc\td")

    assert two.herdr.prompts == [("pane-of-t1", "a[201~b\nc d")]


@pytest.mark.parametrize("text", ["", "  \n", "\x1b"])
async def test_a_message_without_text(two, text):
    await two.says("1")

    [answer] = await two.says(text)

    assert "no text" in answer
    assert two.herdr.prompts == two.herdr.keys == []


async def test_esc_interrupts_the_current_or_a_given_agent(two):
    [answer] = await two.says("esc 2")
    assert answer == "Interrupted 2, Team."
    await two.says("2")
    [answer] = await two.says("ESC")
    assert answer == "Interrupted 2, Team."

    assert two.herdr.keys == [("pane-of-t2", "esc")] * 2
    assert two.herdr.prompts == []


@pytest.mark.parametrize("method, error, expected", [
    ("read_screen", AgentGone("no pane"), "Not interrupted: 2, Team, is gone."),
    ("read_screen", HerdrError("pipe"), "Not interrupted: the screen of 2, Team, can't be read, so it may be waiting "
                                        "for you."),
    ("press_esc", AgentGone("no pane"), "Not interrupted: 2, Team, is gone."),
    ("press_esc", HerdrError("pipe"), "Herdr reported a problem with 2, Team. It may not have been interrupted. Write "
                                      '"last 2" to see what it does.'),
])
async def test_esc_that_fails_has_its_own_words(two, method, error, expected):
    two.herdr.refuse_in[method] = error

    assert await two.says("esc 2") == [expected]

    assert two.herdr.prompts == two.herdr.keys == []


async def test_esc_without_the_input_line_has_its_own_words(two):
    two.shows("t2", "Something else")

    [answer] = await two.says("esc 2")

    assert answer.startswith("Not interrupted: I don't see the input line") and "Not sent" not in answer
    assert two.herdr.prompts == two.herdr.keys == []


async def test_esc_without_a_current_agent(two):
    [answer] = await two.says("esc")

    assert '"list"' in answer
    assert two.herdr.keys == []


async def test_esc_does_not_answer_a_dialog(two):
    two.agent("t2", "Team", "blocked")

    [answer] = await two.says("esc 2")

    assert "2, Team" in answer and '"show 2"' in answer
    assert two.herdr.keys == []


@pytest.mark.parametrize("state", ["idle", "done", "unknown"])
async def test_esc_is_only_for_a_working_agent(two, state):
    two.agent("t2", "Team", state)

    [answer] = await two.says("esc 2")

    assert "2, Team" in answer and state in answer
    assert two.herdr.keys == []


@pytest.mark.parametrize("error, expected", [(AgentGone("no pane"), "gone"), (HerdrError("pipe"), "may not have")])
async def test_herdr_refuses_esc(two, error, expected):
    two.herdr.refuse_in["press_esc"] = error

    [answer] = await two.says("esc 2")

    assert "2, Team" in answer and expected in answer
    assert two.herdr.keys == []


async def test_a_long_name_fits_in_a_confirmation(two):
    two.agent("t2", "x" * 5000)

    [answer] = await two.says("2: hi")

    assert answer.startswith("Sent to 2, xxx")


async def test_old_messages_in_a_row_get_one_answer(two):
    answers = [answer for text in ("2", "2: hi", "yes K7QF", "esc 2") for answer in await two.says(text, age=500)]

    assert len(answers) == 1 and "2 minutes" in answers[0]
    assert two.herdr.calls == []


async def test_a_later_old_message_is_answered_again(two):
    assert await two.says("2: hi", age=500)
    assert await two.says("help")
    assert await two.says("2: hi", age=500)
    assert await two.says("2: hi", age=500) == []
    two.clock.advance(121)
    assert await two.says("2: hi", age=500)


async def test_an_old_message_is_told_again_when_zalo_refused_the_answer(two):
    two.zalo.refuse.append(ZaloError(500, "try later"))

    assert await two.says("2: hi", age=500) == []
    assert await two.says("2: hi", age=500)


# --- A text in the input line that was not sent ---

DIM, PLAIN = "\x1b[2m", "\x1b[0m"


def box(*lines: str) -> str:
    rule = f"\x1b[38;2;136;136;136m{RULE}{PLAIN}"
    return "\n".join([rule, *lines, rule, "  ⏸ manual mode on"])


@pytest.mark.parametrize("name", ["input-empty.ansi", "input-new-session.ansi", "input-after-reply.ansi"])
async def test_a_grey_hint_in_the_input_line_is_not_a_draft(two, name):
    two.shows("t2", recorded(name))

    assert await two.says("2: hi") == ["Sent to 2, Team."]


@pytest.mark.parametrize("screen", [
    recorded("input-draft.ansi"), recorded("input-draft-two-lines.ansi"),
    box("❯\u00a0draft"),
    box(f"❯\u00a0/com{DIM}pact{PLAIN}"),                   # the start is typed, the rest is a hint
    box(f"❯\u00a0{DIM}hint{PLAIN}", "  draft"),
    box("❯\u00a0", "  draft"),
    box("❯\u00a0", ""),                                      # line breaks only
    box("❯\u00a0\u200b"), box("❯\u00a0\u3000"),
    box("❯\u00a0\x1b[38;2;168;168;168mdraft\x1b[0m"),       # grey, and the 2 there doesn't mean dim
    box("❯\u00a0\x1b[48;5;2mdraft\x1b[0m"),
    box(f"❯\u00a0{DIM}\x1b[22mdraft"), box(f"❯\u00a0{DIM}\x1b[mdraft"), box(f"❯\u00a0{DIM}\x1b[0;1mdraft"),
    box(f"❯\u00a0{DIM}hint\x1b]8;;x\x07 more{PLAIN}"),       # a code that isn't known
])
async def test_a_prompt_is_not_joined_with_a_draft(two, screen):
    two.shows("t2", screen)

    [answer] = await two.says("2: hi")

    assert answer.startswith("Not sent: ") and "2, Team" in answer and "PC" in answer and "draft" not in answer
    assert two.herdr.prompts == two.herdr.keys == []


async def test_a_draft_does_not_keep_an_agent_from_being_interrupted(two):
    two.shows("t2", recorded("input-draft.ansi"))

    assert await two.says("esc 2") == ["Interrupted 2, Team."]


async def test_a_dialog_is_seen_through_its_colours(two):
    two.shows("t2", recorded("bash-short").replace("Do you want", "\x1b[1mDo you\x1b[0m want")
              .replace("─" * 20, "\x1b[2m" + "─" * 20))

    [answer] = await two.says("2: hi")

    assert "is waiting for you" in answer
    assert two.herdr.prompts == []


# --- Invisible characters ---

@pytest.mark.parametrize("char", ["\u200b", "\u2060", "\ufeff", "\u00a0", "\u3000", "\u3164", "\u115f", "\uffa0",
                                  "\u2800", "\u034f", "\ufe0f", "\U000e0100", "\u17b4"])
async def test_an_invisible_character_hides_no_command(two, char):
    await two.says("1")

    for text in (f"{char}!dir", f"1: {char}!dir", f"1:{char} {char}!dir"):
        [answer] = await two.says(text)
        assert "Not sent" in answer and '"!"' in answer
    for text in (f"1: {char}/permissions", f"/permissions{char}", f"exit{char}", f"1: exit{char}"):
        [answer] = await two.says(text)
        assert "Not sent" in answer and "PC" in answer
    [answer] = await two.says(f"1:{char}")
    assert "Not sent" in answer
    assert await two.says(f"2{char}") == ["Now on 2, Team (working)."]
    assert two.herdr.prompts == two.herdr.keys == []

    await two.says(f"{char}shutdown{char}")
    assert not two.bridge.running


@pytest.mark.parametrize("text", ["\ufe57dir", "1: \ufe15dir"])
async def test_other_exclamation_marks_are_not_sent_either(two, text):
    await two.says("1")

    [answer] = await two.says(text)

    assert '"!"' in answer and two.herdr.prompts == []
