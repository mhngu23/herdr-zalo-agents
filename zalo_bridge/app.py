"""The program that is started on the PC, in a Herdr pane:

    python -m zalo_bridge                   run the bridge until Ctrl+C or "shutdown"
    python -m zalo_bridge check             try the token and Herdr; sends, prompts and presses nothing
    python -m zalo_bridge reset-pairing     forget the paired Zalo account

It reads `.env` and `settings.toml` in the project's folder and keeps its own files in `state` there."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import msvcrt
import os
import re
import sys
import tempfile
import traceback
from collections.abc import Callable, Coroutine, Iterator
from contextlib import aclosing, contextmanager
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

import aiohttp
from dotenv import dotenv_values

from zalo_bridge.bridge import Bridge
from zalo_bridge.claude import ClaudeReplies
from zalo_bridge.herdr import PROTOCOL, Herdr
from zalo_bridge.pairing import Pairing
from zalo_bridge.ports import HerdrError, ZaloError
from zalo_bridge.seen import Seen
from zalo_bridge.settings import Settings, read_settings
from zalo_bridge.zalo import API, BAD_TOKEN, Webhook, Zalo

log = logging.getLogger(__name__)

FOLDER = Path(__file__).resolve().parent.parent
TOKEN_NAME = "ZALO_BOT_TOKEN"
DELAYS = (1.0, 60.0)            # before asking Zalo again: the first, and the longest
AFTER_A_FAULT = 30
LOG_BYTES = 1_000_000

Show = Callable[[str], None]


class CannotStart(Exception):
    """The message is for the owner, at the PC."""


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class WithoutToken(logging.Formatter):
    """The last net: no log line holds the token, whatever went wrong."""

    def __init__(self, token: str) -> None:
        super().__init__("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S")
        self._secrets = [secret for secret in (token, token.partition(":")[2]) if secret]

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, "[token]")
        return text


def main(arguments: list[str] | None = None, api: str = API) -> int:
    parser = argparse.ArgumentParser(prog="python -m zalo_bridge", description="Herdr agents in one private Zalo chat")
    parser.add_argument("command", nargs="?", choices=["run", "check", "reset-pairing"], default="run")
    parser.add_argument("--folder", type=Path, default=FOLDER, help="where .env, settings.toml and state are")
    options = parser.parse_args(arguments)
    folder, socket_path = options.folder.resolve(), os.environ.get("HERDR_SOCKET_PATH", "")
    if hasattr(sys.stdout, "reconfigure"):      # a name can hold letters that the console doesn't have
        sys.stdout.reconfigure(errors="backslashreplace", line_buffering=True)
    try:
        match options.command:
            case "check":
                return 0 if asyncio.run(check(folder, socket_path, print, api=api)) else 1
            case "reset-pairing":
                reset_pairing(folder, print)
            case _:
                asyncio.run(run(folder, socket_path, print, api=api, log_to_pane=True))
                print("Stopped.")
        return 0
    except CannotStart as reason:
        print(reason)
        return 1
    except KeyboardInterrupt:
        print("Stopped.")
        return 0


async def run(folder: Path, socket_path: str, show: Show, *, api: str = API, delays: tuple[float, float] = DELAYS,
              projects: Path | None = None, log_to_pane: bool = False) -> None:
    """Until the owner writes "shutdown", or the task is cancelled. Raises CannotStart."""
    token, settings = _token(folder), _settings(folder)
    if not socket_path.strip():
        raise CannotStart("Herdr is not here. Start this in a Herdr pane.")
    state = folder / "state"
    with _only_one(state, token), _logging(state, token, log_to_pane):
        async with aiohttp.ClientSession() as session:
            zalo, herdr = Zalo(session, token, Seen(state), api=api), Herdr(socket_path)
            replies = ClaudeReplies(projects or Path.home() / ".claude" / "projects")
            bridge = Bridge(zalo, herdr, replies, SystemClock(), state, settings, [token])
            show("The bridge runs. Stop it with Ctrl+C.")
            show(f"Zalo bot: {await _first_contact(zalo, delays)}")
            if bridge.pairing.owner():
                show("Paired. To pair another account: python -m zalo_bridge reset-pairing")
            else:
                show(f"Pairing code: {bridge.pairing.new_code()}\nSend it to the bot from your own Zalo account within "
                     "10 minutes. For a new code, stop and start the bridge.")
            await _until_the_first_ends(_messages(bridge, zalo, delays), _events(bridge, herdr), _time(bridge))


async def check(folder: Path, socket_path: str, show: Show, *, api: str = API) -> bool:
    """Tell what works. Only asks: it takes no message from Zalo and leaves no file."""
    good = True
    settings = None
    try:
        settings = _settings(folder)
    except CannotStart as reason:
        show(f"Settings: {reason}")
        good = False
    try:
        async with aiohttp.ClientSession() as session:
            show(f"Zalo: works, the bot is {await Zalo(session, _token(folder), None, api=api).check()}")
    except (CannotStart, ZaloError, Webhook) as reason:
        show(f"Zalo: {reason}")
        good = False
    if not socket_path.strip():
        show("Herdr: not here. Start this in a Herdr pane.")
        return False
    herdr = Herdr(socket_path)
    try:
        version, protocol = await herdr.version()
        agents = await herdr.list_agents()
        async with asyncio.timeout(20), aclosing(herdr.events()) as events:
            await anext(events)
    except (HerdrError, TimeoutError) as reason:
        show(f"Herdr: {reason or 'its events do not come'}")
        return False
    show(f"Herdr: works, version {version}, protocol {protocol}, {len(agents)} agents")
    if protocol != PROTOCOL:
        show(f"  The bridge was made for protocol {PROTOCOL}. Look closely at what it does.")
    for agent in agents:
        hidden = ", hidden" if settings is None or settings.hides_agent(agent) else ""
        session = ", session known" if agent.session_id else ""
        show(f"  {agent.name} - {agent.kind}, {agent.state}{session}{hidden} ({agent.terminal_id})")
    return good


def reset_pairing(folder: Path, show: Show) -> None:
    try:
        Pairing(folder / "state", SystemClock()).reset()
    except OSError as error:
        raise CannotStart(f"The pairing could not be deleted ({type(error).__name__}). Delete "
                          f"{folder / 'state' / 'pairing.json'} yourself.") from None
    show("No Zalo account is paired now. If the bridge runs, stop and start it to get a new code.")


async def _first_contact(zalo: Zalo, delays: tuple[float, float]) -> str:
    """The bot's name, once Zalo can be reached."""
    delay, longest = delays
    told = False
    while True:
        try:
            return await zalo.check()
        except Webhook as reason:
            raise CannotStart(str(reason)) from None
        except ZaloError as error:
            if error.code in BAD_TOKEN:
                raise CannotStart(f"Zalo doesn't accept the token: {error}. Put the current one in .env.") from None
            if not told:
                log.error("Zalo can't be reached: %s. Trying again until it is back.", error)
                told = True
        await asyncio.sleep(delay)
        delay = min(delay * 2, longest)


async def _messages(bridge: Bridge, zalo: Zalo, delays: tuple[float, float]) -> None:
    loop = asyncio.get_running_loop()
    first, longest = delays
    delay, away = first, False
    while bridge.running:
        started = loop.time()
        try:
            message = await zalo.next_message()
        except ZaloError as error:
            if not away:
                log.error("Zalo can't be reached: %s. Trying again until it is back.", error)
                away = True
            await asyncio.sleep(delay)
            delay = min(delay * 2, longest)
            continue
        if away:
            log.info("Zalo is back.")
        delay, away = first, False
        if message is not None:
            await _without_a_fault(bridge.on_message(message))
        elif loop.time() - started < 1:         # polls should last longer
            await asyncio.sleep(first)


async def _events(bridge: Bridge, herdr: Herdr) -> None:
    async with aclosing(herdr.events()) as events:
        async for event in events:
            await _without_a_fault(bridge.on_event(event))


async def _time(bridge: Bridge) -> None:
    """Goes on when the bridge has stopped, or it would cut off the goodbye."""
    while True:
        await asyncio.sleep(1 if await _without_a_fault(bridge.on_time()) else AFTER_A_FAULT)


async def _without_a_fault(work: Coroutine) -> bool:
    """A fault in one thing must not end the rest while the owner is away. Its text may hold what an
    agent or the owner wrote, so only its place is logged."""
    try:
        await work
        return True
    except Exception as error:
        place = traceback.extract_tb(error.__traceback__)[-1]
        log.error("A fault in the bridge: %s in %s, line %s.", type(error).__name__, Path(place.filename).name,
                  place.lineno)
        return False


async def _until_the_first_ends(*work: Coroutine) -> None:
    tasks = [asyncio.create_task(one) for one in work]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _token(folder: Path) -> str:
    """Only from the file: the environment may hold the token of another bot."""
    path = folder / ".env"
    try:
        token = (dotenv_values(path, interpolate=False, encoding="utf-8-sig").get(TOKEN_NAME) or "").strip()
    except (OSError, ValueError) as error:
        raise CannotStart(f"{path} can't be read ({type(error).__name__}). Save it as UTF-8 text.") from None
    if not token:
        raise CannotStart(f"There is no token. Put the line {TOKEN_NAME}=... in {path}")
    if not re.fullmatch(r"[A-Za-z0-9:._~=+-]+", token):
        raise CannotStart(f"{TOKEN_NAME} in {path} has characters that no token has. Copy it again.")
    return token


def _settings(folder: Path) -> Settings:
    try:
        return read_settings(folder / "settings.toml")
    except ValueError as error:
        raise CannotStart(str(error)) from None
    except OSError as error:
        raise CannotStart(f"{folder / 'settings.toml'} can't be read ({type(error).__name__}).") from None


@contextmanager
def _only_one(state: Path, token: str) -> Iterator[None]:
    """One for this folder, and one for this bot: two programs with one token take each other's
    messages. That lock is in the user's temp folder, where a second checkout finds it too."""
    bot = hashlib.sha256(token.encode()).hexdigest()[:32]
    with _locked(state / "bridge.lock"), _locked(Path(tempfile.gettempdir()) / f"zalo-bridge-{bot}.lock"):
        yield


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    """Windows lets go of the lock when the program ends, however that happens."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        file = open(path, "ab")
    except OSError as error:
        raise CannotStart(f"{path.parent} can't be written to ({type(error).__name__}).") from None
    with file:
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise CannotStart("The bridge runs already, in another pane.") from None
        yield


@contextmanager
def _logging(state: Path, token: str, to_pane: bool) -> Iterator[None]:
    """To a file, and to the pane."""
    handlers: list[logging.Handler] = [RotatingFileHandler(state / "bridge.log", maxBytes=LOG_BYTES, backupCount=1,
                                                           encoding="utf-8", errors="backslashreplace")]
    if to_pane:
        handlers.append(logging.StreamHandler(sys.stdout))
    root = logging.getLogger()
    for handler in handlers:
        handler.setFormatter(WithoutToken(token))
        root.addHandler(handler)
    ours = logging.getLogger("zalo_bridge")
    level = ours.level
    ours.setLevel(logging.INFO)
    try:
        yield
    finally:
        ours.setLevel(level)
        for handler in handlers:
            root.removeHandler(handler)
            handler.close()
