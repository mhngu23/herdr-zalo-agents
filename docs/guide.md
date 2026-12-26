# Guide: from nothing to your first message

Takes one phone with Zalo, and the PC where Herdr runs. All commands are in [commands](commands.md), the
limits in [safety and privacy](safety.md).

> Steps marked **(needs a real bot)** come from Zalo's documentation or from tests with a stand-in for Zalo. Nobody has
> tried them with real Zalo yet.

## 1. Create the bot

On your phone, following [Zalo's own steps](https://bot.zaloplatforms.com/docs/create-bot/) **(needs a real bot)**:

1. In Zalo, search for the official account **Zalo Bot Manager** and open its chat.
2. Choose **Tạo bot** in the menu. **Zalo Bot Creator** opens.
3. Enter a name. It has to start with `Bot`, for example `Bot My Agents`.
4. Tap **Tạo Bot**. Zalo sends you a message with the **token** of the bot, a long secret text.

Make a bot only for this. If another program uses the same token, the two take each other's messages.

## 2. Set up the PC

1. Do the [install steps](../README.md#setup) in the README, if you haven't yet.
2. Open the file `.env` in the project's folder with a text editor. Put the token right after the `=` and save:

   ```
   ZALO_BOT_TOKEN=your token here
   ```

   Paste it nowhere else. Whoever has it controls the bot. If it leaks, reset it in Zalo Bot Creator and put the new
   one in `.env`.
3. Is there a project that must never reach Zalo? [Hide its folder](commands.md#hide-a-project) now, before the first
   start.
4. Open a pane **in Herdr**, go to the project's folder, and run the check:

   ```powershell
   .venv\Scripts\python.exe -m zalo_bridge check
   ```

   **(needs a real bot)** You should see the name of your bot, "Herdr: works" and your agents. Those in hidden folders are
   marked "hidden"; this list is only shown on the PC.

## 3. Pair your phone

**(needs a real bot)**

1. In the same pane, start the bridge and leave the pane open:

   ```powershell
   .venv\Scripts\python.exe -m zalo_bridge
   ```

2. It shows a pairing code of 8 characters. Open the chat with your bot in Zalo and send it that code, nothing else.
3. The bot answers "Paired. Only this chat can use the bridge."

The code works for 10 minutes and 5 tries. For a new one, stop the bridge with Ctrl+C and start it again. Pairing is
needed only once.

To use another Zalo account later: stop the bridge, run `.venv\Scripts\python.exe -m zalo_bridge reset-pairing`, and start
it again.

## 4. First checks

**(needs a real bot)** Go through these once before you rely on it. Use a new Claude Code agent in an empty folder, in the
mode where it asks for permission, not one of your real projects. Say it is agent 1.

| Do this | What should happen |
|---|---|
| Write `list` | Your agents, each with a number |
| Write `1`, then `say hello` | "Sent to 1, ...", and then "finished" with its reply |
| Write `use PowerShell to create a file hello.txt`. When it asks for permission, answer `yes` and the code | "Allowed this once", and the file is there |
| Ask for a second file in the same way. Answer `no` and the code | "Refused", and there is no second file |
| Look at these messages on the phone | Commands and codes are easy to read, and nothing is missing |
| Stop the bridge, write `1: say hello`, wait 3 minutes, start the bridge | Either nothing comes, or "Not done". The agent gets nothing |
| Write nothing for some hours, then let an agent finish on the PC | The message still comes. If not, Zalo doesn't let the bot write after a long silence: don't count on messages while you are away for long |
| The next day, write `list` | It still answers. If not, Zalo may have changed your ID, and you have to pair again |
| Write `shutdown` | "The bridge has stopped", and the pane says "Stopped." |

If "yes" ever does something else than what the message showed, stop using it.

## 5. Every day

Start the bridge in a Herdr pane when you want it, and stop it when you don't.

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

- **Read the command itself** before you say yes. The line above it, such as "Run the tests", is written by the agent and
  proves nothing.
- An agent is called by its name in Herdr, else by the name of its tab, else by its folder. The project's folder follows
  where there is room. Give your agents names in Herdr, and the list is easier to read.
- To send an agent a word that is a command here, put its number in front: `2: list`.

## If something doesn't work

| What you see | What to do |
|---|---|
| "There is no token" | Put the token in `.env`, in the project's folder |
| "Zalo doesn't accept the token" | Copy the newest token from Zalo's message to `.env` |
| "This bot has a webhook" | Another service uses this bot. Create a new one for the bridge |
| "Herdr is not here" | Start the bridge in a pane inside Herdr, not in another window |
| "The bridge runs already, in another pane" | Use that one, or stop it first. It may run from another folder with the same token |
| The bot doesn't answer | Is the bridge running, and is the PC awake? Look at its pane, or at `state\bridge.log` |
| "You can only refuse it here" | The message says why. Answer on the PC, or make the pane larger and write `show 1` |
| "I don't see the input line", or the screen "can't be read" | On the PC, scroll that pane down and close any menu in it |
| "There is already a text in the input line" | Send or delete that text on the PC. Yours would be joined to it |
| "The end of the last reply did not arrive" | Write `last 1` to get all of it |
| "Not done: that message was not from the last 2 minutes" | Send it again. If it keeps coming, check the clock of the PC |
| A code no longer works | Write `show 1` for a new one |
| Zalo refused a text "because of a word in it" | Zalo blocks some words. Read it on the PC |
| "stopped without a reply" | The turn was interrupted, or ended before the agent wrote anything |
