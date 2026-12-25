# Design: Herdr agents from Zalo

Draft of 2026-12-26, before any code. One owner, one PC, one private Zalo chat.

## What a chat looks like

```
You   list
Bot   1  Opera Paper Review      idle
      2  teamsagent              working
      3  Edunity                 waiting for you
      Current: 1

You   2
Bot   Now on 2, teamsagent (working). Last reply:
      "All tests pass. I'm updating the guide..."

You   also check the README links
Bot   Sent to 2, teamsagent.

You   1: summarise the open review comments
Bot   Sent to 1, Opera Paper Review.

Bot   1, Opera Paper Review, finished:
      "There are four open comments..."

Bot   3, Edunity, asks for permission.
      Bash:
        git push origin fix/upload
      Reply "yes K7QF" to allow this once, or "no K7QF".
      The code works for 15 minutes.

You   yes K7QF
Bot   Allowed once: 3, Edunity.
```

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
| `mute`, `unmute` | Stops or resumes messages nobody asked for |
| `shutdown` | Stops the bridge. It can only be started again on the PC |
| `help` | This list |

A number belongs to one agent until the bridge restarts and is never reused, so an old "2:" cannot reach
a different agent. A command word is only read as one when it is the whole message. To send such a word as a
prompt, write `2: list`. With no current agent, plain text goes nowhere and the bot asks you to pick one.

## What was checked

On this PC, with Herdr 0.9.5 and Claude Code 2.1.358:

- Plain Python can call Herdr's named pipe and subscribe to its events. No Go and no extra library needed.
- Herdr gives the exact Claude session of a pane, so the right transcript can be read for the last reply. The
  Telegram plugin takes the newest transcript in the folder, which can be wrong with two agents in one folder.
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

**Who.** Only paired Zalo IDs, and only in a private chat. Nobody is paired at the start. Pairing takes a
one-time code shown on the PC, valid for 10 minutes and 5 tries. Everyone else gets no answer.

**What can be sent to an agent.** Text goes through Herdr's `agent.prompt` only, never to a shell. Herdr itself
refuses a prompt while an agent waits at a dialog. The only keys the bridge can press are `esc` and the digit of
an option it has just checked. There is no command for raw keys.

**Permission requests.**
- The message shows the whole request. A long one comes as several messages or a `.txt` file.
- If the whole request cannot be shown, "yes" is not offered. You can still say no, or answer at the PC.
- "yes" only ever picks the plain, one-time "Yes". "Don't ask again" and "auto mode" are never offered.
- Each request gets its own random code, valid for 15 minutes and usable once.
- Just before pressing a key, the bridge checks that the same request is still on the screen. If anything
  changed, it presses nothing and says so. A gap of some milliseconds remains if you answer at the PC at that
  very moment.
- Nothing is ever answered by default, by timeout or by a message without a code.

**Old messages.** A message more than 2 minutes old when it arrives is not acted on. The bot says so.

**Secrets.** Tokens, keys, passwords and `.env`-style values are masked in everything sent. This is pattern
matching and can miss some. If something in a permission request was masked, the message says so.

**Log.** Each command is logged with who, when and its kind, not its text.

**Privacy, plainly:** everything an agent says to you here leaves the PC, passes through Zalo's servers in
Vietnam and stays in the chat. For confidential work, mute the bridge or don't run it.

## Staying within 3000 messages a month

That is about 100 a day.

- Permission requests and questions are sent for every agent.
- "Finished" is sent only for a turn you started from Zalo.
- Nothing is sent for working, idle, started or closed. `list` shows those.
- A long reply is cut to one message; `last` sends all of it.
- The bridge counts what it sends. At 2400 it warns you once. From 2800 it sends only permission requests,
  questions and answers to your commands.

## How it is built

Python 3.12 or newer, one process, `aiohttp` in a virtual environment inside this folder.

| Part | Job |
|---|---|
| `zalo` | Calls Zalo and polls for messages. Adapted from the client in `paper-review-teams-agent` |
| `herdr` | Calls Herdr's pipe and follows its events |
| `claude` | Reads the last reply and the full permission request |
| `bridge` | Decides what to do. No network calls, so tests can cover all of it with a fake Zalo and a fake Herdr |
| `mask` | Hides secrets |

Python rather than Go because the Zalo client exists in Python, the Herdr side turned out to be small, and Go is
not installed here. Ideas taken from [herdr-telegram-agents](https://github.com/permgps/herdr-telegram-agents)
(MIT) are credited, and its notice is kept with any adapted code, such as the masking patterns.

You start it by hand in a Herdr pane and stop it with Ctrl+C or `shutdown`. It installs nothing on the system
and does not start with Windows.

## Left out

- One thread per agent, buttons and a live dashboard: Zalo has none of these.
- Raw keys, shell commands, `/git`, closing agents: more risk than use on a phone.
- Sharing agents with other people, and group chats.
- For agents other than Claude Code, the first version gives state and prompts, but no "yes".

## Order of work

1. Pair, list, pick, last reply, prompt, "finished", permission requests and questions.
2. A guide for creating the Zalo bot, and a first live test.
3. `new`, only in folders you list and never with permissions bypassed.
4. Files in, a screen view, quiet hours.

## Decisions for the owner

1. **May "yes" be given from the phone?** Recommended: yes, under the rules above.
2. **May the bridge add one hook to your Claude Code settings?** Recommended: yes. It saves each permission
   request to a file in this folder, so that the phone can show all of it. It decides nothing. It would apply to
   all Claude sessions on this PC, and those requests can contain secrets, so files are deleted once answered.
   Without it, a request that does not fit on the screen can only be refused from the phone.
3. **English commands and messages?** Recommended: English. Prompts can be in any language.
