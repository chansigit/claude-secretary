# claude-secretary

A personal email, calendar, and task management system that runs entirely on your Mac. Built as a set of [Claude Code](https://claude.ai/claude-code) Skills, it replaces the need for Outlook/Gmail web interfaces by reading directly from Mac's native Mail.app and Calendar.app via JavaScript for Automation (JXA).

## Why

- **Privacy first** — all data stays on your Mac. Zero network calls for reading.
- **AI-powered** — Claude summarizes, categorizes, and prioritizes your inbox.
- **Multi-account** — Stanford, Gmail, Outlook, and more in one unified view.
- **Fast** — local SQLite cache with full-text search (supports CJK).
- **Scriptable** — every feature is a CLI command, composable with other tools.

## Architecture

```
┌──────────────────────────────────────────────────┐
│                  Claude Code                      │
│  Skills: email / calendar / digest / tasks        │
│  (AI reasoning + orchestration)                   │
└──────────────┬───────────────────┬────────────────┘
               │                   │
    ┌──────────▼──────────┐ ┌─────▼──────────┐
    │   mac_mail.py       │ │ mac_calendar.py │
    │   (JXA → Mail.app)  │ │ (JXA → Cal.app) │
    └──────────┬──────────┘ └────────────────┘
               │
    ┌──────────▼──────────┐
    │     db.py (SQLite)   │  ← email cache + FTS5
    └─────────────────────┘

    ┌─────────────────────┐   ┌──────────────┐
    │   mail_tui.py        │   │  tasks.py     │
    │   (curses TUI)       │   │  (JSON store) │
    └─────────────────────┘   └──────────────┘
```

**Data flow:**

1. **Reading** — JXA queries Mac native apps directly. No API keys, no OAuth, no tokens.
2. **Caching** — Read emails are stored in SQLite with trigram FTS5 index for instant search.
3. **AI** — Claude Code Skills invoke the CLI scripts, then apply reasoning (summarize, categorize, extract tasks).
4. **Sending** — Composes and sends via Mail.app's scripting interface.

## Features

### Email (`scripts/mac_mail.py`)

| Feature | Command |
|---------|---------|
| Unified inbox (all accounts) | `mac_mail.py inbox` |
| List recent | `mac_mail.py list --account Stanford --top 10` |
| Unread only | `mac_mail.py list --account Stanford --unread` |
| Date query (~6 months) | `mac_mail.py list --account Stanford --date 2025-12-31` |
| Full content | `mac_mail.py read MAIL_ID --account Stanford` |
| Search (CJK supported) | `mac_mail.py search "keyword" --account Stanford` |
| Send | `mac_mail.py send --to x@y.com -s "Subject" -b "Body" --account Stanford` |
| Reply / Reply All | `mac_mail.py reply MAIL_ID -b "Text" --account Stanford [--all]` |
| Mark read/unread | `mac_mail.py mark read 12345 --account Stanford` |
| Body preview in list | `mac_mail.py list --account Stanford --preview` |

### Calendar (`scripts/mac_calendar.py`)

| Feature | Command |
|---------|---------|
| Today's events | `mac_calendar.py today` |
| Weekly agenda | `mac_calendar.py agenda --days 7` |
| Specific date | `mac_calendar.py date 2026-03-30` |
| Date range | `mac_calendar.py range 2026-03-27 2026-04-10` |
| Search events | `mac_calendar.py search "seminar"` |
| Conflict detection | Automatic in all event queries |

### Tasks (`scripts/tasks.py`)

| Feature | Command |
|---------|---------|
| Add task | `tasks.py add "Title" --due 2026-04-08 --priority high` |
| List open tasks | `tasks.py list --status todo` |
| Complete task | `tasks.py done 1` |
| Link to email | `tasks.py add "Title" --from-email MAIL_ID` |

### Interactive TUI (`./mail`)

A full terminal email client with keyboard navigation:

| Key | Action |
|-----|--------|
| `↑↓` / `jk` | Navigate |
| `Enter` | Read email |
| `r` / `u` | Mark read / unread |
| `1-4` | Switch account |
| `n` / `a` | Unread only / Show all |
| `/` | Search |
| `R` | Refresh |
| `q` | Quit / Back |

Starts instantly from cache, refreshes in background.

### Claude Code Skills

| Skill | What it does |
|-------|-------------|
| `/email-microsoft` | Full email operations (read, send, manage) |
| `/calendar-microsoft` | Calendar queries and schedule management |
| `/email-digest` | AI-powered inbox summary with categorization and priority |
| `/task-from-email` | Extract action items from emails into local tasks |

## Setup

```bash
# Clone
git clone https://github.com/chansigit/claude-secretary.git
cd claude-secretary

# Python environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run the TUI
./mail

# Or use via Claude Code Skills
# (open this directory in Claude Code)
```

### Requirements

- macOS (uses Mail.app and Calendar.app)
- Python 3.10+
- Mail.app configured with your email accounts
- Calendar.app configured with your calendars
- [Claude Code](https://claude.ai/claude-code) (for AI-powered Skills)

## Design Decisions

**Why Mac native apps instead of Microsoft Graph API?**

We initially built a Graph API integration with OAuth2 device code flow and token caching. However, Stanford's Azure AD tenant blocks all third-party app registrations (both public client IDs and user-registered apps). Rather than fighting the auth system, we pivoted to reading from locally synced Mail.app/Calendar.app via JXA — which turned out to be simpler, faster, and more private.

**Why JXA over AppleScript?**

JXA (JavaScript for Automation) outputs native JSON, handles arrays/objects cleanly, and avoids AppleScript's string parsing fragility. Both use the same underlying Apple Events bridge.

**Why SQLite + FTS5 trigram?**

Emails read through the CLI are cached in SQLite for instant subsequent access. The trigram tokenizer supports substring matching and CJK text (Chinese characters), which the default `unicode61` tokenizer handles poorly.

**Why curses TUI?**

Built-in Python library, zero dependencies, runs in any terminal. Cached email lists enable instant startup with background refresh.

## Project Structure

```
claude-secretary/
├── CLAUDE.md                          # Claude Code project context
├── README.md
├── mail                               # TUI launcher (chmod +x)
├── requirements.txt                   # msal, requests
├── config.example.json                # MS Graph config template (unused)
├── .gitignore
├── .claude/skills/
│   ├── email-microsoft/SKILL.md
│   ├── calendar-microsoft/SKILL.md
│   ├── email-digest/SKILL.md
│   └── task-from-email/SKILL.md
├── scripts/
│   ├── mac_mail.py                    # Email core (506 lines)
│   ├── mac_calendar.py                # Calendar core (271 lines)
│   ├── mail_tui.py                    # Interactive TUI (511 lines)
│   ├── tasks.py                       # Task manager (130 lines)
│   ├── db.py                          # SQLite + FTS5 (244 lines)
│   └── deprecated/                    # MS Graph API scripts (backup)
│       ├── ms_auth.py
│       ├── ms_email.py
│       └── ms_calendar.py
└── data/                              # gitignored
    ├── secretary.db                   # SQLite email cache
    ├── tasks.json                     # Local tasks
    └── tui_cache/                     # TUI list cache
```

## License

MIT
