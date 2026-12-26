"""The Herdr client against a pipe on this PC."""

import asyncio
from contextlib import aclosing

import pytest

from pipe import agent
from zalo_bridge.herdr import Herdr, pipe_path
from zalo_bridge.ports import Agent, AgentBlocked, AgentGone, AgentsChanged, HerdrError, StateChanged


@pytest.fixture
def herdr(pipe):
    return Herdr(pipe.name, seconds=1, delays=(0.05, 0.4))


@pytest.mark.parametrize("path", [r"C:\Users\me\herdr.sock", "C:/Users/me/herdr.sock",
                                  r"\\.\pipe\C:\Users\me\herdr.sock"])
def test_the_pipe_of_a_socket_path(path):
    assert pipe_path(path) == r"\\.\pipe\C:\Users\me\herdr.sock"


def test_never_a_pipe_of_another_pc():
    assert pipe_path(r"\\server\pipe\herdr") == r"\\.\pipe\server\pipe\herdr"


# --- Calls ---

async def test_an_agent(pipe, herdr):
    assert await herdr.list_agents() == [Agent(
        "term_65a77760e3b0a1", "w3:p2", "review", "claude", "idle", 9, "D:\\work",
        "0b0f8c1e-1111-4222-8333-444455556666", "D:\\work\\sub", "work")]


@pytest.mark.parametrize("changes, name", [
    ({"name": "Paper"}, "Paper"),
    ({"name": "7"}, "7"),
    ({"name": "a\x1b[2J\nb"}, "a [2J b"),
    ({"tab_id": "w3:t7", "cwd": "D:\\work\\Paper review\\"}, "Paper review"),      # a tab that is only a number
    ({"tab_id": "w9:t9"}, "work"),
    ({"tab_id": "w9:t9", "cwd": "D:\\"}, "claude"),
    ({"tab_id": "w9:t9", "cwd": None}, "claude")])
async def test_the_name_of_an_agent(pipe, herdr, changes, name):
    pipe.agents = [agent(**changes)]

    assert (await herdr.list_agents())[0].name == name


async def test_an_agent_of_which_little_is_known(pipe, herdr):
    pipe.agents = [{key: agent()[key] for key in ("terminal_id", "pane_id", "workspace_id", "tab_id", "focused",
                                                  "revision")} | {"agent_status": "new state", "cwd": None}]

    assert await herdr.list_agents() == [Agent("term_65a77760e3b0a1", "w3:p2", "review", "", "unknown")]


@pytest.mark.parametrize("session", [None, {"source": "x", "agent": "claude", "kind": "path", "value": "D:\\x"},
                                     {"source": "x", "agent": "codex", "kind": "id", "value": "abc"}])
async def test_only_the_id_of_a_claude_session_counts(pipe, herdr, session):
    pipe.agents = [agent(agent_session=session)]

    assert (await herdr.list_agents())[0].session_id is None


async def test_the_screen(pipe, herdr):
    pipe.screen = "one   \n  two — ─\n\n"

    assert await herdr.read_screen("w3:p2") == "one   \n  two — ─\n\n"

    assert pipe.calls[0] == ("agent.read", {"target": "w3:p2", "source": "visible", "format": "text",
                                            "strip_ansi": True})


async def test_the_screen_with_its_colours(pipe, herdr):
    pipe.screen = "\x1b[2mone\x1b[0m"

    assert await herdr.read_screen("w3:p2", colours=True) == "\x1b[2mone\x1b[0m"

    assert pipe.calls[0] == ("agent.read", {"target": "w3:p2", "source": "visible", "format": "ansi",
                                            "strip_ansi": False})


async def test_a_screen_scrolled_up_on_the_pc_is_not_taken_for_the_live_one(pipe, herdr):
    pipe.scrolled = 3

    with pytest.raises(HerdrError, match="scrolled"):
        await herdr.read_screen("w3:p2")


async def test_a_prompt_and_the_keys(pipe, herdr):
    await herdr.prompt("w3:p2", "xin chào\nbạn")
    await herdr.press_esc("w3:p2")
    await herdr.press_digit("w3:p2", 2)

    assert pipe.calls == [("agent.prompt", {"target": "w3:p2", "text": "xin chào\nbạn"}),
                          ("agent.send_keys", {"target": "w3:p2", "keys": ["esc"]}),
                          ("agent.send_keys", {"target": "w3:p2", "keys": ["2"]})]


@pytest.mark.parametrize("digit", [0, 10, "1", True, None])
async def test_no_other_key_can_be_pressed(pipe, herdr, digit):
    with pytest.raises(ValueError):
        await herdr.press_digit("w3:p2", digit)

    assert pipe.calls == []


# --- Errors ---

@pytest.mark.parametrize("code, kind", [("not_found", AgentGone), ("agent_not_found", AgentGone),
                                        ("agent_blocked", AgentBlocked), ("agent_not_ready", HerdrError),
                                        ("odd: my secret text", HerdrError)])
async def test_a_refused_prompt_is_not_typed_another_way_and_not_in_the_error(pipe, herdr, code, kind):
    pipe.replies["agent.prompt"] = {"code": code, "message": "can't send: my secret text"}

    with pytest.raises(HerdrError) as error:
        await herdr.prompt("w3:p2", "my secret text")

    assert type(error.value) is kind and "secret" not in str(error.value)
    assert [method for method, _ in pipe.calls] == ["agent.prompt"]


@pytest.mark.parametrize("reply", [
    None, b"", b"\n", b"no json\n", b"[]\n", b'{"id": "another", "result": {}}\n', b'{"id": "1"}\n',
    b'{"id": "1", "result": {"agents": {}}}\n', b'{"id": "1", "result": {"agents": [{}]}}\n', b"\xff\xfe\n"])
async def test_an_answer_that_makes_no_sense(pipe, herdr, reply):
    pipe.replies["agent.list"] = reply

    with pytest.raises(HerdrError):
        await herdr.list_agents()


async def test_herdr_not_running(herdr, pipe):
    await pipe.stop()

    with pytest.raises(HerdrError):
        await herdr.list_agents()


async def test_a_herdr_that_does_not_answer(pipe):
    async def hang(reader, writer):
        await asyncio.sleep(30)

    pipe._serve = hang
    with pytest.raises(HerdrError, match="in time"):
        await Herdr(pipe.name, seconds=0.2).list_agents()


async def test_the_version(herdr):
    assert await herdr.version() == ("0.9.5", 22)


# --- Events ---

class Events:
    """What the client gives, one at a time."""

    def __init__(self, stream) -> None:
        self._stream = stream

    async def next(self, seconds: float = 3):
        return await asyncio.wait_for(anext(self._stream), seconds)

    async def none(self, seconds: float = 0.3) -> bool:
        """Ends the stream."""
        try:
            await self.next(seconds)
        except TimeoutError:
            return True
        return False


@pytest.fixture
async def events(herdr):
    async with aclosing(herdr.events()) as stream:
        yield Events(stream)


def panes(subscriptions: list[dict]) -> set[str]:
    return {one["pane_id"] for one in subscriptions if one["type"] == "pane.agent_status_changed"}


async def test_the_first_event_says_to_list_the_agents(pipe, events):
    assert await events.next() == AgentsChanged()

    assert panes(pipe.subscribed[-1]) == {"w3:p2"}
    assert {"type": "pane.agent_detected"} in pipe.subscribed[-1]


@pytest.mark.parametrize("name", ["pane_agent_status_changed", "pane.agent_status_changed"])
async def test_a_state_changes(pipe, events, name):
    await events.next()
    await pipe.says(name, pane_id="w3:p2", workspace_id="w3", agent_status="blocked")

    assert await events.next() == StateChanged("w3:p2", "blocked")


async def test_a_new_agent_is_followed_too(pipe, events):
    await events.next()
    pipe.agents.append(agent(pane_id="w3:p3", terminal_id="t3"))
    await pipe.says("pane_agent_detected", pane_id="w3:p3", workspace_id="w3")

    assert await events.next() == AgentsChanged()
    assert panes(pipe.subscribed[-1]) == {"w3:p2", "w3:p3"}
    await pipe.says("pane_agent_status_changed", pane_id="w3:p3", agent_status="working")
    assert await events.next() == StateChanged("w3:p3", "working")


async def test_an_agent_that_came_while_subscribing(pipe, events):
    """It is in no event, as the subscription wasn't there yet."""
    was = pipe._result

    def result(method, params):
        answer = was(method, params)
        if method == "events.subscribe" and len(pipe.agents) == 1:
            pipe.agents = [*pipe.agents, agent(pane_id="w3:p3", terminal_id="t3")]
        return answer

    pipe._result = result
    while panes(pipe.subscribed[-1] if pipe.subscribed else []) != {"w3:p2", "w3:p3"}:
        await events.next()


async def test_a_closed_pane(pipe, events):
    await events.next()
    pipe.agents = []
    await pipe.says("pane_closed", pane_id="w3:p2", workspace_id="w3")

    assert await events.next() == AgentsChanged()
    assert panes(pipe.subscribed[-1]) == set()


async def test_lines_that_make_no_sense_are_left_out(pipe, events):
    await events.next()
    for line in (b"no json\n", b"[]\n", b"\n", b'{"event": 1}\n', b'{"event": "pane_agent_status_changed"}\n',
                 b'{"event": "tab_renamed", "data": {}}\n'):
        pipe.streams[-1].write(line)
    await pipe.says("pane_agent_status_changed", pane_id="w3:p2", agent_status="working")

    assert await events.next() == StateChanged("w3:p2", "working")


async def test_it_reconnects_after_herdr_was_away(pipe, events):
    await events.next()
    await pipe.stop()
    waiting = asyncio.create_task(events.next())
    await asyncio.sleep(0.5)
    assert not waiting.done()
    await pipe.start()

    assert await waiting == AgentsChanged()
    await pipe.says("pane_agent_status_changed", pane_id="w3:p2", agent_status="done")
    assert await events.next() == StateChanged("w3:p2", "done")


async def test_the_delays_grow(pipe, herdr):
    waited = []

    async def sleep(seconds, real=asyncio.sleep):
        waited.append(seconds)
        await real(0)

    pipe.replies["events.subscribe"] = {"code": "busy", "message": "x"}
    herdr._sleep = sleep
    async with aclosing(herdr.events()) as stream:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(anext(stream), 0.5)

    assert waited[:5] == [0.05, 0.1, 0.2, 0.4, 0.4]


async def test_a_connection_that_drops_at_once_is_not_tried_without_end(pipe, herdr):
    pipe.replies["events.subscribe"] = b'{"id": "1", "result": {"type": "subscription_started"}}\n'

    async def follow():
        async for _ in herdr.events():
            pass

    with pytest.raises(TimeoutError):
        await asyncio.wait_for(follow(), 1)

    assert 2 <= len(pipe.subscribed) <= 6
