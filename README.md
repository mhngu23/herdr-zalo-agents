# Herdr agents from Zalo

See and steer the coding agents that run in [Herdr](https://herdr.dev) on your Windows PC, from one private Zalo
chat. The chat tells you when an agent finishes or needs an answer, passes on what you write, and lets you allow or
refuse a permission request.

It is made for one person and one PC. You start it by hand, and it listens to nobody but you.

> **What was tested:** on 2026-12-26 the program ran against the real Herdr 0.9.5 with one throwaway Claude Code
> 2.1.358 agent, while a small local server played the part of Zalo. It has **not** been used with real Zalo yet. The
> [guide](docs/guide.md#4-first-checks) has a short list to go through first.

First time? Follow the **[guide](docs/guide.md)**: it goes from creating the Zalo bot to your first message.

## Install

You need Windows, Herdr, and Python 3.12 or newer. In PowerShell, in this folder:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install aiohttp python-dotenv
copy .env.example .env
```

Skip the first two lines if there is a `.venv` folder already, and the last one if there is a `.env`, as it would be
overwritten. Everything stays in this folder: nothing is installed on
the system, and no setting of Claude Code or Herdr is changed. To remove it, delete the folder.

Then put the token of your bot in `.env`. The [guide](docs/guide.md#1-create-the-bot) shows how to get one.

## Start and stop

Open a pane in Herdr, go to this folder, and run:

```powershell
.venv\Scripts\python.exe -m zalo_bridge
```

It runs as long as that pane is open. Stop it with Ctrl+C, or write `shutdown` in Zalo. After that it can only be started
again on the PC. It never starts by itself.

| Command | What it does |
|---|---|
| `.venv\Scripts\python.exe -m zalo_bridge` | Runs the bridge. Shows a pairing code when no account is paired |
| `.venv\Scripts\python.exe -m zalo_bridge check` | Tries the token and Herdr. Sends nothing to anyone |
| `.venv\Scripts\python.exe -m zalo_bridge reset-pairing` | Forgets the paired Zalo account |

Add `--folder D:\somewhere` to use the `.env`, `settings.toml` and `state` of another folder.

## What you can write in Zalo

| You write | What happens |
|---|---|
| `list` | Shows the agents with number, name and state |
| `2` | Chooses agent 2 and shows its last reply |
| any other text | Goes to the chosen agent |
| `2: run the tests` | Goes to agent 2; the chosen agent stays the same |
| `last`, `last 2` | The last reply again. A long one comes as a `.txt` file |
| `show`, `show 2` | What a waiting agent asks, with a new code |
| `yes CODE`, `no CODE` | Allows that request once, or refuses it |
| `pick CODE 2` | Chooses option 2 of that question |
| `esc`, `esc 2` | Interrupts the agent |
| `mute 2`, `unmute 2` | No "finished" messages from agent 2, or have them again. Its requests still come |
| `mute`, `unmute` | The same for every message you did not ask for, requests included |
| `shutdown` | Stops the bridge |
| `help` | This list |

A command counts only when it is the whole message. An agent keeps its number, also after a restart.

## Allowing things from the phone

A request comes with a code, such as `K7QF`. It works once, for that request, for 15 minutes. Without a code nothing is
ever allowed, and no answer never means yes.

- **"yes" works for** shell commands (Bash and PowerShell), file edits, new files and web fetches of Claude Code.
- **You can only refuse** everything else: MCP tools, notebooks, plan approval, folder trust, and any request that
  doesn't fit on the screen of the PC. A wider or higher pane helps with that last one. The same goes for a request in
  which something was masked, as you don't see all of it.
- **"yes" is for this one time.** "Don't ask again" and "auto mode" are never offered.
- **`pick` works for** a single question with one choice. Several questions at once, tick boxes and answers in your own
  words are for the PC.
- **For agents other than Claude Code** you get the state and can send prompts, but not say yes.

Some things are never passed on: commands that change Claude Code itself, such as `/permissions` or `/config`, `exit` and
`quit` alone, and texts that start with `!`, which would run in a shell.

## Hide a project

Agents in hidden folders never appear in Zalo and can't be reached from there. Make a file `settings.toml` in this
folder:

```toml
# Everything inside these folders is hidden too. Use single quotes.
hidden_folders = ['D:\private', 'D:\clients\secret']
```

Stop and start the bridge after a change. If the file has a mistake, the bridge says so and does not start.

## Safety and privacy

- **Everything an agent says here passes through Zalo's servers and stays in the chat.** For confidential work, hide the
  folder, or don't run the bridge.
- Passwords, keys and tokens are masked, but the bridge can miss some.
- Only the one paired Zalo account is heard, and only in its private chat. Others get no answer. Pairing takes a code
  that is shown on the PC.
- **Whoever holds your unlocked phone, or is logged in to your Zalo, can use the bridge.** Phone lost? Stop the bridge on
  the PC, or write `shutdown` from another device that is logged in to your Zalo.
- A prompt is as powerful as one you type on the PC. If an agent runs without asking for permission, a message from
  Zalo can make it do anything it could do for you there.
- The bridge can press only `esc` and the number of an option it has just checked. When a request has changed, it
  presses nothing and says so. A gap of some milliseconds remains if you answer on the PC at that very moment.
- A message older than 2 minutes when it arrives is not acted on.
- The token is only in `.env`. The folder `state` holds the pairing, the numbers and a log. The log says who wrote when,
  and what kind of command it was, not the text. Git ignores both.

## 3000 messages a month

That is the limit of Zalo's free plan for one bot, about 100 a day. The bridge counts what it sends. From 2400 on it says
so once, and tells you that an agent has finished only if you sent that agent something from Zalo this month. Requests
still come. `mute 2` keeps a busy agent quiet.

## More

- [Guide](docs/guide.md): create the bot, pair, first use, problems
- [Design](docs/design.md): how it works, and why
- Tests: `.venv\Scripts\python.exe -m pytest`, after
  `.venv\Scripts\python.exe -m pip install pytest pytest-asyncio`. They reach neither Herdr nor Zalo.

## Credit

The idea and parts of this come from
[herdr-telegram-agents](https://github.com/permgps/herdr-telegram-agents) by Alexander (permgps), a Telegram plugin for
Herdr: how to notice that an agent has finished, how to read its last reply, and the patterns that mask secrets. It is
under the MIT license; its notice is in [licenses/herdr-telegram-agents.txt](licenses/herdr-telegram-agents.txt).
