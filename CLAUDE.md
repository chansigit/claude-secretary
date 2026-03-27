# claude-secretary

Personal email, calendar, and task management system running locally on Mac via Claude Code Skills.

## Architecture

All data access goes through **Mac native apps** (Mail.app, Calendar.app) via **JXA** (JavaScript for Automation / osascript). Zero network calls for reading. Sends via Mail.app.

**Why not Microsoft Graph API?** Stanford Azure AD blocks all third-party app registrations. We tried public client IDs and user-registered apps — all return 403/50105.

## Scripts

| Script | Purpose |
|--------|---------|
| `scripts/mac_mail.py` | Email: list, read, search, send, reply, mark read/unread, unified inbox |
| `scripts/mac_calendar.py` | Calendar: today, week, agenda, date range, search, conflict detection |
| `scripts/mail_tui.py` | Interactive curses TUI for email (run in Terminal.app: `./mail`) |
| `scripts/tasks.py` | Local task manager (JSON-based) |
| `scripts/db.py` | SQLite layer for email caching + FTS5 search (trigram tokenizer for CJK) |
| `scripts/ms_*.py` | **Unused backups** — Microsoft Graph API scripts, kept for future use if Stanford unblocks |

## Skills

| Skill | Trigger |
|-------|---------|
| `email-microsoft` | Reading, sending, managing email |
| `calendar-microsoft` | Viewing calendar events |
| `email-digest` | AI-powered email summary/categorization |
| `task-from-email` | Extract action items from emails |

## Running

```bash
cd ~/Projects/claude-secretary
source venv/bin/activate

# Email
python scripts/mac_mail.py inbox                                     # all accounts unread
python scripts/mac_mail.py list --account Stanford --top 10          # list
python scripts/mac_mail.py read MAIL_ID --account Stanford           # read
python scripts/mac_mail.py search "keyword" --account Stanford       # search
python scripts/mac_mail.py send --to x@y.com -s "Subject" -b "Body" --account Stanford
python scripts/mac_mail.py reply MAIL_ID -b "Reply" --account Stanford

# Calendar
python scripts/mac_calendar.py today
python scripts/mac_calendar.py agenda --days 7
python scripts/mac_calendar.py search "seminar"

# Tasks
python scripts/tasks.py list --status todo
python scripts/tasks.py add "Do X" --due 2026-04-08 --priority high

# Interactive TUI (must run in Terminal.app)
./mail
```

## Key constraints

- Mail.app AppleScript: 10-20 emails per query is safe; date queries scan up to 2000 msgs (~6 months, ~50s)
- Calendar attendee lists can be huge (100+); `agenda`/`week` skip attendees for speed; `today`/`date` include them
- TUI caches email lists in `data/tui_cache/` for instant startup
- FTS5 trigram tokenizer: queries < 3 chars fall back to SQL LIKE
- Accounts: Stanford (primary), Gmail, 清华校友, Outlook

## Data

- `data/secretary.db` — SQLite email cache + FTS index
- `data/tasks.json` — local tasks
- `data/tui_cache/` — TUI email list cache
- `data/ms_token_cache.bin` — MS Graph token (unused, gitignored)
