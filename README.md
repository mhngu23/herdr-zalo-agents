<p align="center">
  <img alt="Herdr Zalo Agents: answer your coding agents from your phone. An illustrated Zalo chat shows an agent asking to run the tests, the owner allowing it with a one-time code, and the agent reporting that it has finished." src="docs/banner.png">
</p>

<p align="center">
  <a href="https://github.com/mhngu23/herdr-zalo-agents/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/mhngu23/herdr-zalo-agents/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
  <img alt="Windows" src="https://img.shields.io/badge/platform-Windows-0078d4">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-green"></a>
</p>

## Your coding agents, one Zalo chat away

A coding agent works for ten minutes, then stops to ask whether it may run a command. If you are
not at the PC, it waits until you are.

This bridge connects the agents that run in [Herdr](https://herdr.dev) on your Windows PC to one
private Zalo chat. It tells you when an agent has finished or needs an answer, passes on what you
write, and lets you allow or refuse a request.

| | At the PC only | With the bridge |
|---|---|---|
| An agent asks for permission | It waits until you are back | You see the command and answer from the phone |
| An agent finishes | You find out later | You get its last reply |
| The next task | Typed at the keyboard | A message such as `2: run the tests` |
| Several agents at once | One pane at a time | One list, each with a number |

It is made for one person and one PC. You start it by hand, and it listens to nobody but you.

> **Status:** early. It works with real Herdr and Claude Code, but has **not been used with real
> Zalo yet**, only with a stand-in. [What has been tested](docs/tested.md) has the details.

## See it

```
You   list
Bot   1  paper · opera - idle
      2  website - working
      Current: none

You   1: check the links in the README
Bot   Sent to 1, paper · opera.

Bot   1, paper · opera, asks for permission:
      (all that the dialog on the PC shows)

      yes K7QF - allow it this once
      no K7QF - refuse it
      The code works once, for 15 minutes.

You   yes K7QF
Bot   Allowed this once: 1, paper · opera.

Bot   1, paper · opera, finished. Last reply:
      All links work.
```

<sub>An example, not a recording. The banner at the top is an illustration.</sub>

## What it can do

| Ability | What you get | State |
|---|---|---|
| **Overview** | Every agent with its number, name and state | ✅ Available |
| **Prompts** | Write to the chosen agent, or to another with its number in front | ✅ Available |
| **Finished messages** | The last reply when an agent is done; a long one as a `.txt` file | ✅ Available |
| **Permission requests** | The whole request, answered once with a code that expires | ✅ Available · Claude Code only |
| **Questions** | Choose one of the options an agent offers | ✅ Available · Claude Code only |
| **Quiet** | Mute one agent, or everything | ✅ Available |
| **Answers in your own words** | | 🔜 Planned |
| **Start a new agent** in one of your projects | | 🔜 Planned |
| **Photos and files** from the phone, a screen view, quiet hours | | 🔜 Planned |

[All commands](docs/commands.md)

## Setup

You need Windows, [Herdr](https://herdr.dev), and Python 3.12 or newer. In PowerShell:

```powershell
git clone https://github.com/mhngu23/herdr-zalo-agents
cd herdr-zalo-agents
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
copy .env.example .env                     # then put the token of your bot in it
```

Skip the last line if there is a `.env` already, as it would be overwritten. Then, in a pane
**inside Herdr**:

```powershell
.venv\Scripts\python.exe -m zalo_bridge check    # tries the token and Herdr, sends nothing
.venv\Scripts\python.exe -m zalo_bridge          # starts it and shows a pairing code
```

The **[guide](docs/guide.md)** goes from creating the Zalo bot to your first message.

Everything stays in this folder, except an empty lock file in your temp folder. No setting of
Claude Code or Herdr is changed. To remove the bridge, delete the folder.

## Built to be careful

- **Only you.** One paired Zalo account in its private chat. Nobody else gets an answer.
- **Never allowed by default.** Each "yes" needs a new code that works once, for that request, for
  15 minutes. No answer never means yes.
- **No "yes" to what you can't see.** If a request is cut off, partly masked or not recognised, you
  can only refuse it from the phone.
- **No shell from chat.** Your text goes to an agent as a prompt. Commands that change Claude Code
  itself are refused.
- **Secrets are masked** before anything is sent, but the bridge can miss some.

What your agents say passes through Zalo's servers and stays in the chat. For confidential work,
[hide the folder](docs/commands.md#hide-a-project) or don't run the bridge. Read
[safety and privacy](docs/safety.md) before you rely on it.

## More

| | |
|---|---|
| [Guide](docs/guide.md) | Create the bot, pair your phone, first checks, and what to do when something fails |
| [Commands](docs/commands.md) | Everything you can write, what can be allowed, hidden folders, and Zalo's monthly limit |
| [Safety and privacy](docs/safety.md) | What is protected, and what isn't |
| [What has been tested](docs/tested.md) | What was run live, and what has automated tests only |
| [Design](docs/design.md) | How it works, and why |
| [Contributing](CONTRIBUTING.md) and [security](SECURITY.md) | Setup, tests, and how to report a problem privately |
| [Changelog](CHANGELOG.md) | What changed in each version |

## Licence

[MIT](LICENSE). Parts adapted from another project keep their own notice in
[licenses/](licenses/herdr-telegram-agents.txt).

## Acknowledgements

The idea and parts of this come from
[herdr-telegram-agents](https://github.com/permgps/herdr-telegram-agents) by Alexander (permgps), a
Telegram plugin for Herdr: how to notice that an agent has finished, how to read its last reply, and
the patterns that mask secrets. It is MIT-licensed. The Zalo client is adapted from
[research-partner-agent](https://github.com/mhngu23/research-partner-agent).

This is an independent project, not made or endorsed by Herdr, Zalo or Anthropic.
