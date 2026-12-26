# Commands

## Start and stop

Open a pane in Herdr, go to the project's folder, and run:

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

Nothing is sent while the input line of a Claude Code agent holds a text that you left there, as the two would be joined.
The bridge says so. Send or delete that text on the PC.

Some things are never passed on: commands that change Claude Code itself, such as `/permissions` or `/config`, `exit` and
`quit` alone, and texts that start with `!`, which would run in a shell.

## Hide a project

Agents in hidden folders never appear in Zalo and can't be reached from there. Make a file `settings.toml` in the project's
folder:

```toml
# Everything inside these folders is hidden too. Use single quotes.
hidden_folders = ['D:\private', 'D:\clients\secret']
```

Stop and start the bridge after a change. If the file has a mistake, the bridge says so and does not start.

## 3000 messages a month

That is the limit of Zalo's free plan for one bot, about 100 a day. The bridge counts what it sends. From 2400 on it says
so once, and tells you that an agent has finished only if you sent that agent something from Zalo this month. Requests
still come. `mute 2` keeps a busy agent quiet.
