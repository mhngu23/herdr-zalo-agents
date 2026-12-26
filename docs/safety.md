# Safety and privacy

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

How a request is read, and when "yes" is withheld: [commands](commands.md#allowing-things-from-the-phone).
To report a problem privately: [SECURITY.md](../SECURITY.md).
