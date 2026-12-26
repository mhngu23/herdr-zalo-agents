# Design: Herdr agents from Zalo

Agreed with the owner on 2026-12-26, and brought up to date with what was built. One owner, one PC, one private Zalo chat.

## What a chat looks like

```
You   list
Bot   1  Paper review · opera - idle
      2  api-server - working
      3  website · shop - WAITING FOR YOU
      Current: 1

You   2
Bot   Now on 2, api-server (working). Last reply:
      All tests pass. I'm updating the guide...

You   also check the README links
Bot   Sent to 2, api-server.

You   1: summarise the open review comments
Bot   Sent to 1, Paper review · opera.

Bot   1, Paper review · opera, finished. Last reply:
      There are four open comments...

Bot   3, website · shop, asks for permission:
      (all that the dialog on the PC shows, with the command)

      yes K7QF - allow it this once
      no K7QF - refuse it
      The code works once, for 15 minutes.

You   yes K7QF
Bot   Allowed this once: 3, website · shop.
```

An agent is called by its name in Herdr, else by the label of its tab unless that is only a number, else by the last
part of its folder. That last part, the project, follows where it fits in 40 characters or another agent has the same
name. A longer name loses its middle, but never the part that tells two agents apart.

## Commands

| You write | What happens |
|---|---|
| `list` | Agents with number, name and state |
| `2` | Agent 2 becomes the current one, and its last reply is shown |
| any other text | Prompt to the current agent |
| `2: run the tests` | Prompt to agent 2; the current agent stays the same |
| `last`, `last 2` | The last reply again |
| `show`, `show 2` | What a waiting agent asks, with a new code |
| `yes CODE`, `no CODE` | Answers that one permission request |
| `pick CODE 2` | Chooses option 2 of that one question |
| `esc`, `esc 2` | Interrupts the agent's current turn |
| `mute`, `unmute` | Stops or resumes all messages you did not ask for, requests included |
| `mute 2`, `unmute 2` | The same for agent 2's "finished" messages |
| `shutdown` | Stops the bridge. It can only be started again on the PC |
| `help` | This list |

A number belongs to one agent, also after a restart, and is never reused, so an old "2:" cannot reach
a different agent. A command word is only read as one when it is the whole message. To send such a word as a
prompt, write `2: list`. With no current agent, plain text goes nowhere and the bot asks you to pick one.

## What was checked

On this PC, with Herdr 0.9.5 and Claude Code 2.1.358:

- Plain Python can call Herdr's named pipe and subscribe to its events. No Go and no extra library needed.
- Herdr gives the exact Claude session of a pane, so the right transcript can be read for the last reply.
  The Telegram plugin does the same, and falls back to the newest transcript in the folder without a session.
  The bridge does not: that one can be another agent's. It shows the end of the screen instead.
- **A permission dialog can hide part of the command.** For a 60-line command the dialog showed only the end,
  and the transcript did not hold the command until the dialog was answered. A Claude Code `PermissionRequest`
  hook did receive all of it.
- The same dialog offered "don't ask again" and "switch to auto mode" next to "Yes".

From Zalo's documentation, read on 2026-12-26:

- No buttons, message edits, reactions, threads or history are documented. Text is at most 2000 characters.
- The free plan allows 3000 sent messages a month per bot. Files up to 50 MB can be sent, `.txt` included.

Not known until a real bot runs: whether the bot may write hours after your last message, whether messages sent
while the bridge is off arrive later, and whether your Zalo ID stays the same.

## Safety rules

**Who.** Only the one paired Zalo account, and only in its private chat. Nobody is paired at the start. Pairing takes a
one-time code shown on the PC, valid for 10 minutes and 5 tries. Everyone else gets no answer.

**What can be sent to an agent.** Text goes through Herdr's `agent.prompt` only, never to a shell. Herdr itself
refuses a prompt while an agent waits at a dialog, but it doesn't notice every dialog. So the bridge reads the screen
before each prompt and each `esc`. It sends nothing when a dialog is there, when the screen can't be read, or when
Claude Code's input line isn't on it. Nor does it send a prompt when that line holds a draft, as Claude Code would take
both as one text. Claude Code's own hints there are dim, and a draft isn't, so the screen is read with its colours. When
that isn't sure, it counts as a draft. For other kinds of agents a draft is not noticed.
The only keys the bridge can press are `esc` and the digit of an option it has just checked. There is no
command for raw keys.
`esc` is only pressed while a turn runs: at a dialog it would be an answer. A text that starts with "!" is refused,
because Claude Code runs it as a shell command.
"yes", "no" or "pick" alone, or followed by one short word that could be a code, also a mistyped one, counts as an
answer to a request and is never passed on as a prompt; `2: yes` sends it as one. A sentence such as "no, use the
other file" is a normal prompt.
Skills and commands such as `/clear` and `/compact` are passed on. Claude Code's own commands that change
permissions, settings, tools, accounts or folders, send the conversation away, or rewind or leave the session, are
refused in any case and also as
`2: /...`: `/permissions`, `/allowed-tools`, `/config`, `/settings`, `/hooks`, `/mcp`, `/plugin`, `/add-dir`,
`/sandbox`, `/model`, `/login`, `/logout`, `/exit`, `/quit` and their like. So is the start of such a name, because
Claude Code may complete it. The list is `FOR_THE_PC` in `zalo_bridge/commands.py`. `exit`, `quit` and `:q` without a
slash are refused too when they are the whole text, as Claude Code may take them for `/exit`.

**Permission requests.**
- The message shows everything the dialog shows, except what is masked. A long one comes as two messages or a `.txt`
  file.
- Its lines are those of the screen. A long line that Claude Code wrapped is not joined again: the bridge can't tell a
  wrap from a line break for sure, and a command joined to the comment before it would look like a part of that.
- If anything in it was masked, there is no "yes" and no `pick`: what looks like a secret can be a part of the command.
- If the dialog is cut off, or the bridge cannot tell, "yes" is not offered. You can still say no, or answer at the PC.
- "yes" needs a dialog that looks exactly like a recorded one of Claude Code 2.1.358: a shell command ("Bash command"
  or "PowerShell command"), a file edit, a new file or a web fetch. Any other gets no "yes" until its screen is
  recorded and added to `zalo_bridge/dialogs.py`. So does one with hidden lines, a line that touches
  the edge without going on in the next,
  characters that can't be seen or are written from right to left, a space other than the ordinary one, or a rule,
  title or option in an unexpected place.
- The line under the title, such as "Run the tests", is written by the agent. It proves nothing about the command.
- A question can be answered with `pick` when it is a single one with one choice. Several questions at once, tick boxes
  and an answer in your own words are for the PC.
- When Zalo refuses the text for a word in it, you can still say no, but not yes.
- "yes" only ever picks the plain, one-time "Yes". "Don't ask again" and "auto mode" are never offered.
- Each request gets its own random code, valid for 15 minutes and usable once. Five wrong codes in 10 minutes cancel all
  open ones, and so does a restart.
- Just before pressing a key, the bridge checks that the same request is still on the screen. If anything
  changed, it presses nothing and says so. A gap of some milliseconds remains if you answer at the PC at that
  very moment.
- Nothing is ever answered by default, by timeout or by a message without a code.

**Old messages.** A message more than 2 minutes old when it arrives is not acted on. The bot says so.

**Secrets.** Tokens, keys, passwords and `.env`-style values are masked in everything sent. This is pattern
matching and can miss some. On a screen a secret can go on in the next line. So it is also looked for with the lines
joined, and each part is masked where it stands. What follows a flag such as `--password` or `docker login -p`, or stands
in an `Authorization` header, is masked whatever its length, but a variable such as `$TOKEN` is not.
Of a private key without its end, only the lines that look like one are masked. If something in a request was
masked, you can still refuse it, and the message says why there is no "yes".

**Log.** Each command is logged with who, when and its kind, not its text.

**Privacy, plainly:** everything an agent says to you here leaves the PC, passes through Zalo's servers in
Vietnam and stays in the chat. For confidential work, mute the bridge or don't run it.

## Staying within 3000 messages a month

That is about 100 a day.

- Permission requests and questions are sent for every agent, also a muted one. Only `mute` alone stops them. While an
  agent waits, its screen is read every 5 seconds, as the next request can follow without a new state. One that Zalo
  did not take is tried again after 1, 2, 5, 15 and then every 60 minutes. A screen that can't be read for a moment
  changes nothing for a request that was already told.
- "Finished" is sent for every agent too, as the Telegram plugin does. `mute 2` silences one.
- Nothing is sent for working, idle, started or closed. `list` shows those.
- A reply takes at most two messages. Of a longer one you get the ending; `last` sends all of it as a `.txt` file.
- The bridge counts what it sends, per month in Vietnam time. At 2400 it warns you once, and "finished" is then sent
  only for agents you prompted from Zalo that month.
- An agent has finished when it is `done`, or `idle` for 5 seconds after working. A message Zalo did not take is
  tried again up to four times, over about 80 minutes. When only the first part of a reply arrived, a line says so.
- "Finished" also comes while the screen can't be read, with the reply from the transcript. If a dialog was behind it,
  that is told once the screen can be read.
- When a Claude agent stops without a reply, such as after `no` or `esc`, you get one line that says so, without its
  screen. `last` shows the end of the screen.
- When Zalo says there were too many messages, nothing is sent for an hour or until your next message. When it
  refuses a text for a word in it, you get a short notice instead.

## How it is built

Python 3.12 or newer, one process, `aiohttp` in a virtual environment inside this folder.

| Part | Job |
|---|---|
| `zalo` | Calls Zalo and polls for messages. Adapted from the client in [research-partner-agent](https://github.com/mhngu23/research-partner-agent) |
| `herdr` | Calls Herdr's pipe and follows its events |
| `claude` | Reads the last reply |
| `ports` | What the bridge needs from Zalo, Herdr, the reply reader and the clock |
| `commands` | Reads what you wrote, and holds the list of refused Claude Code commands |
| `pairing` | The one account that may use the bridge |
| `numbers`, `mutes`, `quota` | What is kept for each agent and month, saved through `state` |
| `settings` | The hidden folders |
| `turns` | Notices when an agent has finished |
| `waits` | Notices when an agent may be asking something |
| `dialogs` | Reads a dialog from the screen, and decides if "yes" or `pick` can be offered |
| `codes` | The codes for answers |
| `outbox` | The only way to the owner: masks, splits and counts |
| `bridge` | Decides what to do. No network calls, so tests can cover all of it with a fake Zalo and a fake Herdr |
| `mask` | Hides secrets |
| `seen` | Remembers handled Zalo messages, as Zalo may deliver one twice |
| `app` | The program: reads the token and the settings, allows one bridge at a time, keeps the connections |

Python rather than Go because the Zalo client exists in Python, the Herdr side turned out to be small, and Go is
not installed here. Ideas taken from [herdr-telegram-agents](https://github.com/permgps/herdr-telegram-agents)
(MIT) are credited, and its notice is kept with any adapted code, such as the masking patterns.

You start it by hand in a Herdr pane and stop it with Ctrl+C or `shutdown`. It installs nothing on the system
and does not start with Windows. In the project's folder, with the Python of its virtual environment:

| Command | What it does |
|---|---|
| `python -m zalo_bridge` | Runs the bridge. Shows a pairing code when nobody is paired |
| `python -m zalo_bridge check` | Tries the token and Herdr. Sends, prompts and presses nothing |
| `python -m zalo_bridge reset-pairing` | Forgets the paired account. Stop and start the bridge for a new code |

The token comes only from `ZALO_BOT_TOKEN` in `.env`, hidden folders from `settings.toml`. The bridge writes only to
`state`, its log `bridge.log` included, and that lock. When Zalo or Herdr is away, it tries again, less
and less often: up to a
minute apart for Zalo and 10 seconds for Herdr. When a pane is scrolled up on the PC, its live screen can't be read, so
no prompt or key is sent to that agent.

Only one bridge runs for a folder, and only one for a token, also from a second checkout: two would take each other's
messages. The lock for the token is an empty file in the user's temp folder, named after a hash of the token. When
`mutes.json` is damaged, nothing is muted and the log says so.

## Left out

- One thread per agent, buttons and a live dashboard: Zalo has none of these.
- Raw keys, shell commands, `/git`, closing agents: more risk than use on a phone.
- Sharing agents with other people, and group chats.
- For agents other than Claude Code, the first version gives state and prompts, but no "yes".

## Order of work

1. Pair, list, pick, last reply, prompt, "finished", permission requests and questions. Done.
2. A [guide](guide.md) for creating the Zalo bot (written), and a first live test with it (still to do).
3. Answering a question in your own words.
4. `new`, only for folders directly inside the owner's projects folder, never with permissions bypassed.
5. Photos and files from the phone, 20 MB at most, deleted after 7 days. A screen view and quiet hours.

## What the owner decided

- "Yes" may be given from the phone, once per request and with a code that expires.
- No hook in Claude Code's settings. A cut-off request can only be refused from the phone. The hook stays an
  option if that turns out to be a nuisance.
- All agents in Herdr are shown; folders can be hidden in a settings file.
- Messages also come while the owner is at the PC. The bridge is started by hand.
- One paired Zalo account. English commands and messages.
