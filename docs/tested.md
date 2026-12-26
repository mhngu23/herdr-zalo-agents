# What has been tested

| What | How | State |
|---|---|---|
| Listing agents, choosing one, prompts, "finished" messages, `esc` | Real Herdr 0.9.5, one throwaway Claude Code 2.1.358 agent, a stand-in for Zalo, 2026-12-26 | ✅ Works |
| Bash and PowerShell requests: `yes`, `no`, wrong and used codes | The same | ✅ Works |
| A question with options: `pick` | The same | ✅ Works |
| A command with a masked part or cut off by the screen gets no "yes" | The same | ✅ Works |
| File edits, new files, web fetches | Screens recorded from real Claude Code, in the automated tests | 🧪 Automated tests |
| A long reply as a `.txt` file, the monthly limit, a damaged state file | Automated tests | 🧪 Automated tests |
| Anything with real Zalo | The [first checks](guide.md#4-first-checks) in the guide | ⏳ Not done yet |

The automated tests reach neither Herdr nor Zalo. CI runs them on Windows with Python 3.12, 3.13 and 3.14.

The bridge reads Claude Code's dialogs from the screen. A new version of Claude Code can draw them differently. A dialog
that isn't recognised gets no "yes".
