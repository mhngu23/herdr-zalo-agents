# Contributing

Thanks for looking at this. Small, focused pull requests are the easiest to review.

## Set up

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

You need Windows and Python 3.12 or newer. The tests need neither Herdr nor a Zalo bot.

## Before you open a pull request

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pyflakes zalo_bridge tests scripts
.venv\Scripts\python.exe scripts/check_docs.py
```

All three must pass. CI runs them on every pull request, the tests on Windows with Python 3.12, 3.13 and 3.14.

## How the code is organized

- `bridge.py` decides what to do and makes no network calls. Zalo, Herdr, the reply reader and the clock are behind the
  interfaces in `ports.py`. The [design](docs/design.md#how-it-is-built) says which file holds what.
- Tests drive the bridge from the outside: a message or an event goes in, and they check what is sent to Zalo and which
  prompts and keys go to Herdr. `tests/dialogs/` holds recorded screens of Claude Code.

## Rules that are not negotiable

- **Never answer a request by default**, after a timeout, or from an old message.
- **No "yes" for something the owner can't see in full.** When in doubt, only "no".
- **No shell from chat.** Text goes to an agent as a prompt. The only keys are `esc` and the number of a checked option.
- **Everything sent goes through `outbox.py`**, which masks secrets. Never print, log or commit a token.
- A change to `dialogs.py`, `codes.py`, `mask.py` or an answer in `bridge.py` needs a test that fails without it.

Recorded screens can hold names, paths and tokens. Remove them before you commit, and keep the width of each line.

## Release

1. Set the version in `pyproject.toml`, and give it a heading with the date in `CHANGELOG.md`.
2. When that is on `main`, push the tag: `git tag v0.1.0`, then `git push origin v0.1.0`.

The release workflow runs CI again, checks that the tag fits the version, and publishes a GitHub release with the text from
the changelog. To try it without publishing, start it by hand on the Actions page.
