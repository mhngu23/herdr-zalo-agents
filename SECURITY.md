# Security

## Reporting a problem

Please report security problems privately, not in a public issue: use
**Security → Report a vulnerability** on this repository's GitHub page.

Include what you did, what happened, and what you expected. Remove tokens and private text first.

Only the newest version gets fixes.

## What counts

The bridge can approve commands on its owner's PC, so these are in scope:

- a request that can be allowed although the message didn't show all of it, or showed something else;
- a "yes" that works without its code, twice, after 15 minutes, or for another request;
- any way for someone other than the paired account to get an answer, a message or an action;
- text from Zalo that reaches a shell, or a key other than `esc` and the number of a checked option;
- the bot's token in a log, a message or an error;
- a common kind of key, token or password that is sent without being masked.

## Known limits

These are documented, not bugs ([safety and privacy](docs/safety.md)):

- Whoever holds the owner's unlocked phone can use the bridge.
- An agent that runs without asking for permission does what a message tells it.
- Masking can miss a secret, for example one split by a line continuation of the shell.
