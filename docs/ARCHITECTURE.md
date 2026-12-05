# Architecture

Mochi is a single local process (PySide6 UI + two worker threads) plus Ollama for the AI. No servers,
no accounts, and no network access beyond `localhost`, which a test enforces.

```mermaid
flowchart LR
    subgraph Mac["Your Mac (nothing leaves it)"]
        direction LR
        subgraph Capture["Watcher thread · adaptive 5s / 15s / 30s"]
            W[Front app, window title, URL<br/>osascript + System Events] --> P{Privacy filter<br/>blocklist · incognito}
            P -->|allowed| S[Screenshot] --> D{Perceptual diff<br/>96x60 thumbnail}
            D -->|changed| O[Apple Vision OCR] --> R[Redact secrets]
            D -->|same| Skip[(skip OCR)]
        end
        R --> DB[(SQLite<br/>fields encrypted<br/>key in Keychain)]
        P -->|blocked| DB
        subgraph Sched["Scheduler thread · every 20s"]
            Sum[Summarize 10 min<br/>rules + local LLM] --> Mem[Index memory<br/>embeddings]
            Rem[Reminders · deadlines] ; Rep[Daily report 6pm]
        end
        DB <--> Sched
        Sum <--> OL[Ollama · localhost<br/>llama3.2 / nomic-embed]
        Mem <--> OL
        UI[Pet + chat panel<br/>Qt signals] <--> DB
        MCP[mcp_server.py<br/>stdio JSON-RPC] <--> DB
    end
    MCP <-.->|tool results, summaries only| Client[MCP client<br/>Claude Desktop / Cursor / local]
```

## Moving parts

| Module | Job |
|---|---|
| `engine.py` | **Watcher** (capture, moods, XP, focus sessions, detection of jobs/doomscrolling/music/commits) and **Scheduler** (summaries, memory indexing, reminders, deadlines, daily report, pruning). |
| `capture.py` | macOS glue: front window, idle time, battery, screenshots with perceptual diffing, Vision OCR. |
| `privacy.py` | What is never captured, and redaction of secrets in screen text. |
| `db.py` + `crypto.py` | SQLite with per-field Fernet encryption, decrypted transparently by the row factory. |
| `brain.py` | The only AI client; refuses non-localhost servers. Summaries, reminders parsing, feedback, embeddings. |
| `memory.py` | Local RAG: documents per activity, embeddings, hybrid semantic + keyword search, grounded answers. |
| `insights.py` | Pure logic: deadlines, job detection, courses, standups, briefings, task matching. Unit-tested. |
| `pet.py`, `chat.py`, `skins.py` | The UI: three characters sharing one engine, chat with built-in commands before falling back to the LLM. |
| `doctor.py` | Diagnoses every install problem seen so far, with a fix for each. |
| `mcp_server.py` | Zero-dependency MCP server (10 tools), conformance-tested with the official SDK client. |

## Data lifecycle

| Data | Where | Kept |
|---|---|---|
| Screenshots | private temp folder | deleted immediately after OCR |
| Screen text (OCR) | DB, encrypted | until summarized (~10 min), then wiped |
| App, window title, URL | DB, title/URL encrypted | 30 days (`keep_days`) |
| 10-minute summaries, memory index | DB, encrypted | 30 days |
| Reminders, deadlines, job applications, XP | DB | until you delete them |
| Reports, weekly cards | `~/Documents/Mochi Reports` | yours to keep |

See [PRIVACY.md](../PRIVACY.md) for the threat model and [adr/](adr/) for the reasoning behind each decision.
