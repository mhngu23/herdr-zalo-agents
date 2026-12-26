# Changelog

## 0.1.0 - not released yet

The first version. It has not been used with real Zalo yet.

- List the agents in Herdr, choose one, and send it prompts
- A message with the last reply when an agent finishes
- Permission requests and questions of Claude Code, answered with a one-time code
- Hidden folders, mutes, masked secrets, and a count for Zalo's monthly limit

Fixed after the second review:

- Secrets given to a flag (`--password`, `docker login -p`, `curl -u`) or in any `Authorization` header are masked
- No prompt is sent while the input line holds a text that was not sent, as the two would be joined
- No "yes" for a request with invisible characters or unusual spaces, and such characters can't hide a command
- A finished agent is told also while its screen can't be read, such as in a pane that is scrolled up
- A screen that can't be read for a moment no longer replaces a code that still works
- The same question with other options is told as a new one
- When the end of a reply does not arrive, the bridge says so
- When Zalo does not take the message that an agent waits, it is tried less and less often
