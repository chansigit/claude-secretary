"""
Interactive email TUI (Terminal User Interface) using curses.

Controls:
  ↑/↓  or j/k  Navigate emails
  Enter         Read selected email
  r             Mark as read
  u             Mark as unread
  1-4           Switch account (1=Stanford 2=Gmail 3=清华校友 4=Outlook)
  n             Only show unread
  a             Show all
  /             Search
  q             Quit (or go back from reading view)
"""

import curses
import json
import os
import subprocess
import sys
import textwrap
import threading


# Account list — order matters for number keys
ACCOUNTS = ["Stanford", "Gmail", "清华校友", "Outlook"]
PROJECT_DIR = "/Users/chensijie/Projects/claude-secretary"
CACHE_DIR = os.path.join(PROJECT_DIR, "data", "tui_cache")


def _cache_path(account, unread_only):
    os.makedirs(CACHE_DIR, exist_ok=True)
    tag = f"{account}_{'unread' if unread_only else 'all'}"
    return os.path.join(CACHE_DIR, f"{tag}.json")


def load_cache(account, unread_only):
    """Load cached email list. Returns (emails, is_stale)."""
    path = _cache_path(account, unread_only)
    if not os.path.exists(path):
        return [], True
    try:
        with open(path) as f:
            data = json.load(f)
        return data, False
    except (json.JSONDecodeError, IOError):
        return [], True


def save_cache(account, unread_only, emails):
    path = _cache_path(account, unread_only)
    try:
        with open(path, "w") as f:
            json.dump(emails, f)
    except IOError:
        pass


def run_cmd(args, timeout=120):
    """Run a mac_mail.py command and return parsed JSON."""
    cmd = [
        sys.executable, f"{PROJECT_DIR}/scripts/mac_mail.py"
    ] + args
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        return None
    output = result.stdout.strip()
    if not output:
        return None
    try:
        return json.loads(output)
    except json.JSONDecodeError:
        return None


def fetch_emails(account, unread_only=False, top=30):
    args = ["list", "--account", account, "--top", str(top)]
    if unread_only:
        args.append("--unread")
    emails = run_cmd(args) or []
    save_cache(account, unread_only, emails)
    return emails


def fetch_emails_async(account, unread_only, top, callback):
    """Fetch emails in background thread, call callback(emails) when done."""
    def _worker():
        emails = fetch_emails(account, unread_only, top)
        callback(emails)
    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t


def read_email(mail_id, account):
    return run_cmd(["read", str(mail_id), "--account", account], timeout=60)


def mark_email(mail_id, action, account):
    return run_cmd(["mark", action, str(mail_id), "--account", account], timeout=30)


def search_emails(query, account, top=20):
    return run_cmd(["search", query, "--account", account, "--top", str(top)], timeout=120)


def format_sender(sender, max_len=25):
    """Shorten sender to fit column."""
    if "<" in sender:
        name = sender.split("<")[0].strip().strip('"')
        if name:
            sender = name
    if len(sender) > max_len:
        sender = sender[:max_len - 1] + "…"
    return sender


def format_date(iso_date):
    """Extract readable date from ISO string."""
    if not iso_date:
        return ""
    # "2026-03-27T17:00:50.000Z" -> "03-27 17:00"
    try:
        date_part = iso_date[:10]
        time_part = iso_date[11:16]
        return f"{date_part[5:]} {time_part}"
    except (IndexError, TypeError):
        return iso_date[:16]


def draw_list_view(stdscr, emails, cursor, scroll_offset, account, unread_only, status_msg=""):
    """Draw the email list view."""
    h, w = stdscr.getmaxyx()
    stdscr.clear()

    # Header
    header = f" [{account}] {'Unread' if unread_only else 'All'} — {len(emails)} emails"
    acct_bar = " | ".join(f"{i+1}:{a}" for i, a in enumerate(ACCOUNTS))
    stdscr.attron(curses.color_pair(1))
    stdscr.addnstr(0, 0, header.ljust(w), w)
    stdscr.attroff(curses.color_pair(1))

    # Column headers
    col_header = f" {'':2} {'Sender':<25} {'Date':<12} Subject"
    stdscr.attron(curses.A_DIM)
    stdscr.addnstr(1, 0, col_header[:w], w)
    stdscr.attroff(curses.A_DIM)

    # Email list
    list_height = h - 5  # header + col header + 2 help lines + status
    visible_emails = emails[scroll_offset:scroll_offset + list_height]

    for idx, email in enumerate(visible_emails):
        real_idx = scroll_offset + idx
        y = idx + 2

        if y >= h - 3:
            break

        flag = "●" if not email.get("read", True) else " "
        sender = format_sender(email.get("sender", ""), 24)
        date = format_date(email.get("date", ""))
        subject = email.get("subject", "(no subject)")

        # Build line
        line = f" {flag} {sender:<25} {date:<12} {subject}"
        line = line[:w - 1]

        if real_idx == cursor:
            stdscr.attron(curses.color_pair(2))
            stdscr.addnstr(y, 0, line.ljust(w - 1), w - 1)
            stdscr.attroff(curses.color_pair(2))
        elif not email.get("read", True):
            stdscr.attron(curses.A_BOLD)
            stdscr.addnstr(y, 0, line, w - 1)
            stdscr.attroff(curses.A_BOLD)
        else:
            stdscr.addnstr(y, 0, line, w - 1)

    # Safe write helper — avoids curses error on last cell of last row
    def safe_write(y, x, text, attr):
        text = text[:w - 1] if y == h - 1 else text[:w]
        try:
            stdscr.attron(attr)
            stdscr.addstr(y, x, text.ljust(w - 1 if y == h - 1 else w)[:w - (1 if y == h - 1 else 0)])
            stdscr.attroff(attr)
        except curses.error:
            pass

    # Help bar (line h-3, h-2)
    help1 = " ↑↓ Navigate  Enter Read  r Read  u Unread  / Search  R Refresh  q Quit"
    help2 = f" 1-4 Switch: {acct_bar}  n Unread only  a Show all"
    safe_write(h - 3, 0, help1, curses.color_pair(3))
    safe_write(h - 2, 0, help2, curses.color_pair(3))

    # Status bar (bottom)
    pos_info = f"{cursor + 1}/{len(emails)}" if emails else "0/0"
    status_line = f" {status_msg}  [{pos_info}]"
    safe_write(h - 1, 0, status_line, curses.color_pair(1))

    stdscr.refresh()


def draw_read_view(stdscr, email_data):
    """Draw the email reading view."""
    h, w = stdscr.getmaxyx()
    stdscr.clear()

    if not email_data:
        stdscr.addstr(0, 0, "Failed to load email.")
        stdscr.addstr(2, 0, "Press q to go back.")
        stdscr.refresh()
        return [], 0

    # Header
    stdscr.attron(curses.color_pair(1))
    stdscr.addnstr(0, 0, " Reading Email".ljust(w), w)
    stdscr.attroff(curses.color_pair(1))

    # Metadata
    subject = email_data.get("subject", "(no subject)")
    from_name = email_data.get("from_name", "")
    from_email = email_data.get("from_email", email_data.get("sender", ""))
    date = email_data.get("received_at", email_data.get("date", ""))
    to = email_data.get("to_addresses", email_data.get("to", []))
    if isinstance(to, str):
        try:
            to = json.loads(to)
        except (json.JSONDecodeError, TypeError):
            to = [to]
    to_str = ", ".join(to) if isinstance(to, list) else str(to)

    meta_lines = [
        f"Subject: {subject}",
        f"From:    {from_name} <{from_email}>",
        f"To:      {to_str}",
        f"Date:    {date}",
        "─" * min(w - 2, 80),
    ]

    # Body
    body = email_data.get("body_text", email_data.get("content", "(no content)"))
    if not body:
        body = email_data.get("body_preview", "(no content)")

    # Wrap body text
    body_lines = []
    for paragraph in body.split("\n"):
        if paragraph.strip() == "":
            body_lines.append("")
        else:
            wrapped = textwrap.wrap(paragraph, width=min(w - 4, 100))
            body_lines.extend(wrapped if wrapped else [""])

    all_lines = meta_lines + body_lines
    return all_lines, len(meta_lines)


def read_view_loop(stdscr, email_data):
    """Handle the reading view with scrolling."""
    lines, meta_len = draw_read_view(stdscr, email_data)
    if not lines:
        stdscr.getch()
        return

    scroll = 0
    h, w = stdscr.getmaxyx()
    view_height = h - 3  # header + help bar + status bar

    while True:
        stdscr.clear()

        # Header
        stdscr.attron(curses.color_pair(1))
        stdscr.addnstr(0, 0, " Reading Email".ljust(w), w)
        stdscr.attroff(curses.color_pair(1))

        # Content
        visible = lines[scroll:scroll + view_height]
        for idx, line in enumerate(visible):
            y = idx + 1
            if y >= h - 2:
                break
            # Bold for metadata
            if scroll + idx < meta_len:
                stdscr.attron(curses.A_BOLD)
                stdscr.addnstr(y, 1, line[:w - 2], w - 2)
                stdscr.attroff(curses.A_BOLD)
            else:
                stdscr.addnstr(y, 2, line[:w - 3], w - 3)

        # Help bar + status bar (safe writes for last lines)
        help_line = " q Back  ↑↓ Scroll  PgUp/PgDn Page  Home/End Jump"
        pct = int((scroll / max(len(lines) - view_height, 1)) * 100) if len(lines) > view_height else 100
        status = f" Line {scroll + 1}/{len(lines)}  [{pct}%]"
        for y, text, pair in [(h - 2, help_line, 3), (h - 1, status, 1)]:
            text = text[:w - 1] if y == h - 1 else text[:w]
            try:
                stdscr.attron(curses.color_pair(pair))
                stdscr.addstr(y, 0, text.ljust(w - (1 if y == h - 1 else 0))[:w - (1 if y == h - 1 else 0)])
                stdscr.attroff(curses.color_pair(pair))
            except curses.error:
                pass

        stdscr.refresh()

        key = stdscr.getch()
        if key in (ord('q'), 27):  # q or ESC
            break
        elif key == curses.KEY_UP or key == ord('k'):
            scroll = max(0, scroll - 1)
        elif key == curses.KEY_DOWN or key == ord('j'):
            scroll = min(max(0, len(lines) - view_height), scroll + 1)
        elif key == curses.KEY_PPAGE:  # Page Up
            scroll = max(0, scroll - view_height)
        elif key == curses.KEY_NPAGE:  # Page Down
            scroll = min(max(0, len(lines) - view_height), scroll + view_height)
        elif key == curses.KEY_HOME:
            scroll = 0
        elif key == curses.KEY_END:
            scroll = max(0, len(lines) - view_height)


def get_search_input(stdscr):
    """Get search input from user."""
    h, w = stdscr.getmaxyx()
    stdscr.attron(curses.color_pair(1))
    stdscr.addnstr(h - 1, 0, " Search: ".ljust(w), w)
    stdscr.attroff(curses.color_pair(1))
    stdscr.refresh()

    curses.echo()
    curses.curs_set(1)
    try:
        query = stdscr.getstr(h - 1, 9, w - 10).decode("utf-8").strip()
    except Exception:
        query = ""
    curses.noecho()
    curses.curs_set(0)
    return query


def main(stdscr):
    # Setup colors
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_BLACK, curses.COLOR_CYAN)    # header/status
    curses.init_pair(2, curses.COLOR_BLACK, curses.COLOR_WHITE)   # selected row
    curses.init_pair(3, curses.COLOR_WHITE, curses.COLOR_BLUE)    # help bar
    curses.curs_set(0)
    stdscr.keypad(True)

    account = ACCOUNTS[0]  # default Stanford
    unread_only = False
    cursor = 0
    scroll_offset = 0
    pending_emails = [None]  # shared with background thread via list

    # Load cache instantly
    emails, is_stale = load_cache(account, unread_only)
    if emails:
        status_msg = f"Cached {len(emails)} emails — refreshing..."
    else:
        status_msg = "Loading..."

    draw_list_view(stdscr, emails, cursor, scroll_offset, account, unread_only, status_msg)

    # Refresh from Mail.app in background
    def on_fetch(result):
        pending_emails[0] = result

    fetch_emails_async(account, unread_only, 30, on_fetch)
    stdscr.timeout(500)  # non-blocking getch, check pending every 500ms

    while True:
        h, _ = stdscr.getmaxyx()
        list_height = h - 5

        # Keep cursor in bounds
        if emails:
            cursor = max(0, min(cursor, len(emails) - 1))
        else:
            cursor = 0

        # Scroll to keep cursor visible
        if cursor < scroll_offset:
            scroll_offset = cursor
        elif cursor >= scroll_offset + list_height:
            scroll_offset = cursor - list_height + 1

        # Check for background fetch results
        if pending_emails[0] is not None:
            emails = pending_emails[0]
            pending_emails[0] = None
            status_msg = f"Loaded {len(emails)} emails"
            if cursor >= len(emails) and emails:
                cursor = len(emails) - 1

        draw_list_view(stdscr, emails, cursor, scroll_offset, account, unread_only, status_msg)
        key = stdscr.getch()

        if key == -1:  # timeout, no key pressed
            continue

        if key in (ord('q'), 27):  # Quit
            break

        elif key == curses.KEY_UP or key == ord('k'):
            cursor = max(0, cursor - 1)

        elif key == curses.KEY_DOWN or key == ord('j'):
            cursor = min(len(emails) - 1, cursor + 1) if emails else 0

        elif key == curses.KEY_PPAGE:
            cursor = max(0, cursor - list_height)

        elif key == curses.KEY_NPAGE:
            cursor = min(len(emails) - 1, cursor + list_height) if emails else 0

        elif key in (curses.KEY_ENTER, 10, 13):  # Enter — read email
            if emails:
                email = emails[cursor]
                status_msg = "Loading email..."
                draw_list_view(stdscr, emails, cursor, scroll_offset, account, unread_only, status_msg)
                stdscr.timeout(-1)  # blocking while reading
                email_data = read_email(email["id"], account)
                if email_data:
                    read_view_loop(stdscr, email_data)
                    emails[cursor]["read"] = True
                else:
                    status_msg = "Failed to load email"
                stdscr.timeout(500)  # restore non-blocking

        elif key == ord('r'):  # Mark read
            if emails:
                email = emails[cursor]
                mark_email(email["id"], "read", account)
                emails[cursor]["read"] = True
                status_msg = f"Marked as read: {email.get('subject', '')[:40]}"

        elif key == ord('u'):  # Mark unread
            if emails:
                email = emails[cursor]
                mark_email(email["id"], "unread", account)
                emails[cursor]["read"] = False
                status_msg = f"Marked as unread: {email.get('subject', '')[:40]}"

        elif key == ord('n'):  # Unread only
            unread_only = True
            cursor = 0
            scroll_offset = 0
            cached, _ = load_cache(account, unread_only)
            if cached:
                emails = cached
                status_msg = f"Cached {len(emails)} unread — refreshing..."
            else:
                emails = []
                status_msg = "Loading unread..."
            fetch_emails_async(account, unread_only, 30, on_fetch)

        elif key == ord('a'):  # Show all
            unread_only = False
            cursor = 0
            scroll_offset = 0
            cached, _ = load_cache(account, unread_only)
            if cached:
                emails = cached
                status_msg = f"Cached {len(emails)} emails — refreshing..."
            else:
                emails = []
                status_msg = "Loading all..."
            fetch_emails_async(account, unread_only, 30, on_fetch)

        elif key == ord('/'):  # Search
            stdscr.timeout(-1)  # blocking for input
            query = get_search_input(stdscr)
            stdscr.timeout(500)
            if query:
                status_msg = f"Searching '{query}'..."
                draw_list_view(stdscr, emails, cursor, scroll_offset, account, unread_only, status_msg)
                results = search_emails(query, account)
                if results:
                    emails = results
                    cursor = 0
                    scroll_offset = 0
                    status_msg = f"Found {len(results)} results for '{query}'"
                else:
                    status_msg = f"No results for '{query}'"

        elif key in (ord('1'), ord('2'), ord('3'), ord('4')):
            idx = key - ord('1')
            if idx < len(ACCOUNTS):
                account = ACCOUNTS[idx]
                cursor = 0
                scroll_offset = 0
                cached, _ = load_cache(account, unread_only)
                if cached:
                    emails = cached
                    status_msg = f"[{account}] Cached {len(emails)} — refreshing..."
                else:
                    emails = []
                    status_msg = f"Loading {account}..."
                fetch_emails_async(account, unread_only, 30, on_fetch)

        elif key == ord('R'):  # Refresh
            status_msg = "Refreshing..."
            fetch_emails_async(account, unread_only, 30, on_fetch)


if __name__ == "__main__":
    curses.wrapper(main)
