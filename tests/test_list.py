"""`list`, the numbers of agents, and hidden folders."""

import logging
import os
from dataclasses import replace

import pytest

from zalo_bridge.ports import HerdrError
from zalo_bridge.settings import read_settings


async def test_list_shows_number_name_and_state(paired):
    paired.agent("t1", "Paper", "idle")
    paired.agent("t2", "Team", "working")
    paired.agent("t3", "Edu", "blocked")

    [answer] = await paired.says("List")

    assert answer.splitlines() == ["1  Paper - idle", "2  Team - working", "3  Edu - WAITING FOR YOU", "Current: none"]


async def test_list_shows_the_current_agent(two):
    await two.says("2")

    [answer] = await two.says("list")

    assert answer.endswith("\nCurrent: 2")


async def test_list_without_agents(paired):
    [answer] = await paired.says("list")

    assert "No agents" in answer


async def test_a_number_stays_with_its_terminal(two):
    two.herdr.agents.reverse()
    two.agent("t2", "Renamed", pane="another-pane")

    [answer] = await two.says("list")

    assert answer.startswith("1  Paper - idle\n2  Renamed - idle")


async def test_a_new_agent_in_the_same_pane_gets_a_new_number(two):
    two.close("t2")
    two.agent("t3", "Other", pane="pane-of-t2")

    [answer] = await two.says("list")
    assert "3  Other" in answer and "2  " not in answer

    [answer] = await two.says("2: go on")
    assert "Not sent" in answer
    assert two.herdr.prompts == []


async def test_numbers_survive_a_restart_and_are_never_reused(two):
    two.close("t1")
    two.close("t2")
    await two.says("list")
    two.restart()
    two.agent("t3", "Other")
    two.agent("t2", "Team")

    [answer] = await two.says("list")

    assert answer.startswith("2  Team - idle\n3  Other - idle")


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b'{"t1": "1"}', b'{"t1": 0}', b'{"t1": true}',
                                     b'{"t1": 1, "t2": 1}'])
async def test_a_damaged_numbers_file_stops_everything_that_needs_a_number(two, caplog, content):
    (two.state_folder / "numbers.json").write_bytes(content)
    two.restart()

    for text in ("list", "1", "1: go on", "esc 1"):
        [answer] = await two.says(text)
        assert "Nothing was done" in answer and "PC" in answer

    assert two.herdr.prompts == two.herdr.keys == []
    assert (two.state_folder / "numbers.json").read_bytes() == content
    assert any(record.levelno == logging.ERROR for record in caplog.records)


async def test_a_number_that_cannot_be_saved_is_not_given_out(two, monkeypatch):
    two.agent("t3", "Other")

    def disk_full(*_):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", disk_full)
        for _ in range(2):
            [answer] = await two.says("3: go on")
            assert "Nothing was done" in answer

    assert two.herdr.prompts == []
    [answer] = await two.says("list")
    assert "3  Other" in answer


async def test_a_long_list_comes_in_several_messages(paired):
    for number in range(1, 101):
        paired.agent(f"t{number}", "x" * 300)

    answers = await paired.says("list")

    assert len(answers) > 1
    lines = "\n".join(answers).splitlines()
    assert [line.split()[0] for line in lines] == [str(number) for number in range(1, 101)] + ["Current:"]


async def test_a_name_stays_on_its_line(paired):
    paired.agent("t1", "Paper\n2  Fake - idle")
    paired.agent("t2", " \n")

    [answer] = await paired.says("list")

    assert answer.splitlines()[:2] == ["1  Paper 2 Fake - idle - idle", "2  (no name) - idle"]


LONG = "OPERA__Robust_Representation_Learning_for_Papers"


async def names(world, *agents):
    """What `list` calls agents with these names and projects."""
    for number, (name, project) in enumerate(agents):
        world.agent(f"t{number}", name, project=project)
    lines = "\n".join(await world.says("list")).splitlines()[:-1]
    return [line.split("  ", 1)[1].removesuffix(" - idle") for line in lines]


async def test_the_project_follows_the_name_where_it_fits(paired):
    assert await names(paired, ("review", "opera"), ("figures", LONG), ("opera", "opera"), ("tests", "")) == [
        "review · opera", "figures", "opera", "tests"]


async def test_agents_with_the_same_name_are_told_apart_by_their_projects(paired):
    shown = await names(paired, ("review", LONG + "_v1"), ("review", LONG + "_v2"), ("Review", "opera"))

    assert shown[0].startswith("review · OPERA") and shown[0].endswith("_v1") and shown[1].endswith("_v2")
    assert shown[2] == "Review · opera" and max(map(len, shown)) <= 40


@pytest.mark.parametrize("name", ["{}" + "x" * 60, "x" * 60 + "{}", "x" * 30 + "{}" + "x" * 30])
async def test_the_part_that_tells_long_names_apart_is_never_cut_off(paired, name):
    first, second = await names(paired, (name.format("A"), "work"), (name.format("B"), "work"))

    assert "A" in first and "B" in second


async def test_a_long_name_keeps_its_start_and_its_end(paired):
    [shown] = await names(paired, ("Start " + "x" * 60 + " end", "work"))

    assert shown.startswith("Start x") and shown.endswith("x end") and len(shown) <= 40


async def test_a_hidden_agent_does_not_change_the_name_of_another(paired):
    hide(paired, "hidden_folders = ['D:\\private']")
    paired.agent("t0", "review", folder="D:\\private", project="private")

    [answer] = await paired.says("list")
    assert answer.startswith("No agents")
    paired.agent("t1", "review", project=LONG)
    [answer] = await paired.says("list")
    assert answer.startswith("1  review - idle\n")


async def test_every_message_uses_the_name_that_tells_agents_apart(two):
    two.agent("t1", "review", project=LONG + "_v1")
    two.agent("t2", "review", project=LONG + "_v2")

    [answer] = await two.says("2: go on")

    assert answer.startswith("Sent to 2, review · OPERA") and answer.endswith("_v2.")


def hide(world, content):
    world.settings_file.write_text(content, encoding="utf-8")
    world.restart()


@pytest.mark.parametrize("folder", ["D:\\private", "d:\\Private\\", "D:/private/sub", "D:\\work\\..\\private\\x",
                                    "\\\\?\\D:\\private", ""])      # "": Herdr didn't say, so it may be hidden
async def test_an_agent_in_a_hidden_folder_appears_nowhere_and_cannot_be_reached(paired, folder):
    hide(paired, "hidden_folders = ['D:\\private']")
    paired.agent("t1", "Secret", "working", folder=folder)
    paired.agent("t2", "Paper")

    [answer] = await paired.says("list")
    assert answer == "1  Paper - idle\nCurrent: none"
    for text in ("2", "2: hi", "esc 2", "3", "3: hi", "esc 3"):
        [answer] = await paired.says(text)
        assert "Secret" not in answer and "no agent" in answer

    assert paired.herdr.prompts == paired.herdr.keys == []


async def test_an_agent_whose_program_runs_in_a_hidden_folder(paired):
    hide(paired, "hidden_folders = ['D:\\private']")
    paired.agent("t1", "Secret")
    paired.agent("t2", "Paper")
    paired.herdr.agents = [replace(agent, foreground_folder=folder) for agent, folder in
                           zip(paired.herdr.agents, ["D:\\private\\x", "D:\\work\\x"])]

    [answer] = await paired.says("list")

    assert answer == "1  Paper - idle\nCurrent: none"


async def test_a_folder_that_only_starts_alike_is_not_hidden(paired):
    hide(paired, "hidden_folders = ['D:\\private']")
    paired.agent("t1", "Paper", folder="D:\\private-not")

    [answer] = await paired.says("list")

    assert "Paper" in answer


async def test_an_agent_hidden_later_can_no_longer_be_reached(two):
    hide(two, "hidden_folders = ['D:\\work']")

    for text in ("list", "1", "1: hi", "esc 2"):
        [answer] = await two.says(text)
        assert "Paper" not in answer and "Team" not in answer

    assert two.herdr.prompts == two.herdr.keys == []


@pytest.mark.parametrize("content", ["hidden_folders = 'D:\\private'", "hidden_folders = [1]", "hidden_folders = ['']",
                                     "hidden_folders = ['private']", "hidden_folder = ['D:\\private']", "hidden",
                                     'hidden_folders = ["D:\\private"]'])
def test_settings_that_could_leave_a_folder_visible_are_refused(tmp_path, content):
    file = tmp_path / "settings.toml"
    file.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match="settings.toml"):
        read_settings(file)


async def test_herdr_not_reachable_is_said_and_not_taken_for_no_agents(two):
    two.herdr.refuse = HerdrError("no pipe")

    for text in ("list", "1", "1: hi", "esc 1"):
        [answer] = await two.says(text)
        assert "Herdr" in answer and "Nothing was done" in answer and "No agents" not in answer

    assert two.herdr.prompts == two.herdr.keys == []
