# Privacy & threat model

**Short version:** Mochi runs entirely on your Mac. It has no servers, accounts, telemetry or analytics. The
only network connection it makes is to Ollama on `localhost`, and a CI test fails if that ever changes.

## What Mochi captures

| Captured | Not captured |
|---|---|
| Front app name, window title, browser URL (Chrome-family & Safari) | Password managers, System Settings |
| Text on screen via OCR, only when the screen changed | Banking, PayPal, login, sign-in, checkout pages |
| Keyboard/mouse idle time (not keystrokes) | Incognito / private Chrome-family windows |
| Whether Spotify/Music is playing; your git commit messages (repos you choose) | Microphone, unless you click 🎙 (push-to-talk) |

Before anything is stored, screen text is scrubbed of card numbers, emails, phone numbers, API keys and
`password: …`-style values.

## Lifecycle

Screenshots are deleted right after OCR. Screen text is wiped once summarized (~10 minutes). Titles, URLs,
summaries and the search index are encrypted at rest (Fernet, key in your Keychain) and deleted after 30 days.
"Delete all my data…" wipes the database. The data folder `~/.mochi` is readable only by your account (0700).

## Threats considered

| Threat | Mitigation |
|---|---|
| Data sent to a cloud service | No network code except the localhost AI client; enforced by `tests/test_privacy.py` (runtime guard + static audit) |
| Database copied, backed up, synced or read by another account | Field-level encryption with a Keychain-stored key; `~/.mochi` is 0700 |
| Secrets visible on screen | Sensitive apps/pages never captured; secrets redacted from OCR; OCR text short-lived |
| Over-sharing with AI assistants via MCP | MCP shares summaries only by default (`mcp_detail`); you choose which assistant to connect |
| Always-on microphone | Push-to-talk only, on-device recognition |

**Out of scope:** malware already running as your user (it could read the screen itself), and Safari private
windows, which macOS doesn't let apps detect. Pause Mochi (nap time) before using them.

## Connecting AI assistants (MCP)

The MCP server makes no network connections, but whatever it returns becomes part of your conversation with
the assistant that asked. If that assistant is a cloud service, those summaries go to its provider. Use a local
MCP client to keep everything on-device.
