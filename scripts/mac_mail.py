"""
Mac Mail.app integration via JXA (JavaScript for Automation).
Reads email from locally synced accounts — zero network calls.

All queries go directly to Mail.app in realtime (no bulk sync needed).
Read messages are cached in SQLite for future instant access.

Usage:
  python mac_mail.py accounts
  python mac_mail.py mailboxes ACCOUNT
  python mac_mail.py list [--account ACCOUNT] [--mailbox MAILBOX] [--top N] [--unread]
  python mac_mail.py read MAIL_ID
  python mac_mail.py search QUERY [--account ACCOUNT] [--mailbox MAILBOX] [--top N]
  python mac_mail.py stats
"""

import argparse
import json
import subprocess
import sys

from db import get_conn, upsert_email, get_email_by_id, get_db_stats


def run_jxa(script, timeout=60):
    """Run a JXA script via osascript and return parsed JSON."""
    result = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script],
        capture_output=True, text=True, timeout=timeout
    )
    if result.returncode != 0:
        print(f"ERROR: JXA script failed: {result.stderr.strip()}", file=sys.stderr)
        sys.exit(1)
    output = result.stdout.strip()
    if not output:
        return None
    try:
        return json.loads(output)
    except json.JSONDecodeError as e:
        print(f"ERROR: Invalid JSON from JXA: {e}", file=sys.stderr)
        return None


def list_accounts():
    return run_jxa('''
        const Mail = Application("Mail")
        const accounts = Mail.accounts()
        JSON.stringify(accounts.map(a => ({
            name: a.name(),
            type: a.accountType(),
            email: a.emailAddresses().length > 0 ? a.emailAddresses()[0] : "",
            enabled: a.enabled()
        })))
    ''')


def list_mailboxes(account_name):
    return run_jxa(f'''
        const Mail = Application("Mail")
        const acct = Mail.accounts.byName({json.dumps(account_name)})
        const mboxes = acct.mailboxes()
        JSON.stringify(mboxes.map(mb => ({{
            name: mb.name(),
            unread: mb.unreadCount(),
            count: mb.messages.length
        }})))
    ''')


def _mb_expr(account_name, mailbox_name):
    """Build JXA expression to reference a mailbox."""
    if account_name and mailbox_name:
        return f'Mail.accounts.byName({json.dumps(account_name)}).mailboxes.byName({json.dumps(mailbox_name)})'
    elif account_name:
        # Auto-detect inbox name: try common names
        return f'''(function() {{
            const acct = Mail.accounts.byName({json.dumps(account_name)})
            const names = acct.mailboxes().map(m => m.name())
            for (const n of ["收件箱", "INBOX", "Inbox", "inbox"]) {{
                if (names.includes(n)) return acct.mailboxes.byName(n)
            }}
            return acct.mailboxes[0]
        }})()'''
    else:
        return 'Mail.inbox()'


def list_messages(account_name=None, mailbox_name=None, top=10, unread_only=False,
                  date_on=None, date_after=None, date_before=None, preview=False):
    """
    List messages directly from Mail.app (realtime).
    Supports date filtering: --date (specific day), --after, --before (YYYY-MM-DD).
    --preview: include first 100 chars of body (slower).
    """
    mb = _mb_expr(account_name, mailbox_name)

    # Build date filter JS code
    filter_lines = []
    if unread_only:
        filter_lines.append("if (m.readStatus()) continue;")
    if date_on:
        filter_lines.append(f'const d = m.dateReceived().toISOString().slice(0,10); if (d !== {json.dumps(date_on)}) {{ if (d < {json.dumps(date_on)}) break; continue; }}')
    if date_after:
        filter_lines.append(f'if (m.dateReceived().toISOString() < {json.dumps(date_after + "T00:00:00Z")}) break;')
    if date_before:
        filter_lines.append(f'if (m.dateReceived().toISOString() > {json.dumps(date_before + "T23:59:59Z")}) continue;')

    filter_code = "\n                ".join(filter_lines)
    # When filtering by date, scan more messages (2000 covers ~6 months, ~50s)
    scan_limit = 2000 if any([date_on, date_after, date_before]) else top

    preview_field = ""
    if preview:
        preview_field = 'preview: (m.content() || "").substring(0, 100),'

    # Longer timeout when scanning many messages or fetching previews
    timeout = 120
    if any([date_on, date_after, date_before]):
        timeout = 300
    if preview:
        timeout = max(timeout, 300)

    return run_jxa(f'''
        const Mail = Application("Mail")
        const mb = {mb}
        const total = Math.min(mb.messages.length, {scan_limit})
        const result = []
        for (let i = 0; i < total && result.length < {top}; i++) {{
            try {{
                const m = mb.messages[i]
                {filter_code}
                result.push({{
                    id: m.id(),
                    subject: m.subject(),
                    sender: m.sender(),
                    date: m.dateReceived().toISOString(),
                    read: m.readStatus(),
                    {preview_field}
                }})
            }} catch(e) {{}}
        }}
        JSON.stringify(result)
    ''', timeout=timeout)


def read_message(mail_id, account_name=None, mailbox_name=None):
    """Read full message. Check local cache first, then Mail.app."""
    conn = get_conn()
    cached = get_email_by_id(conn, str(mail_id))
    if cached and cached.get("body_text"):
        conn.close()
        return cached
    conn.close()

    # Search in specific account's inbox, or all accounts' inboxes
    mb = _mb_expr(account_name, mailbox_name)
    try:
        numeric_id = int(mail_id)
    except (ValueError, TypeError):
        print(f"ERROR: Invalid mail ID: {mail_id} (must be a number)", file=sys.stderr)
        sys.exit(1)
    data = run_jxa(f'''
        const Mail = Application("Mail")
        const mb = {mb}
        const targetId = {numeric_id}
        let found = null
        const total = Math.min(mb.messages.length, 200)
        for (let i = 0; i < total; i++) {{
            try {{
                const m = mb.messages[i]
                if (m.id() === targetId) {{
                    found = {{
                        id: m.id(),
                        subject: m.subject(),
                        sender: m.sender(),
                        date: m.dateReceived().toISOString(),
                        read: m.readStatus(),
                        content: m.content() || "",
                        toRecipients: m.toRecipients().map(r => ({{name: r.name(), address: r.address()}})),
                        ccRecipients: m.ccRecipients().map(r => ({{name: r.name(), address: r.address()}})),
                    }}
                    break
                }}
            }} catch(e) {{}}
        }}
        JSON.stringify(found)
    ''', timeout=120)

    if not data:
        return None

    sender = data.get("sender", "")
    from_name, from_email = _parse_sender(sender)

    # Cache in SQLite for future reads
    conn = get_conn()
    email_data = {
        "id": str(data["id"]),
        "subject": data.get("subject", ""),
        "from_name": from_name,
        "from_email": from_email,
        "to": [r["address"] for r in data.get("toRecipients", [])],
        "cc": [r["address"] for r in data.get("ccRecipients", [])],
        "received_at": data.get("date", ""),
        "unread": not data.get("read", True),
        "importance": "normal",
        "has_attachments": False,
        "body_preview": data.get("content", "")[:200],
        "body_text": data.get("content", ""),
        "folder": "inbox",
    }
    upsert_email(conn, email_data)
    conn.commit()
    result = get_email_by_id(conn, str(mail_id))
    conn.close()
    return result


def search_messages(query, account_name=None, mailbox_name=None, top=10):
    """
    Search via Mail.app's whose clause (subject/sender contains query).
    Searches subject and sender fields. Returns up to `top` results.
    """
    mb = _mb_expr(account_name, mailbox_name)
    safe_query = json.dumps(query)

    return run_jxa(f'''
        const Mail = Application("Mail")
        const mb = {mb}
        const query = {safe_query}.toLowerCase()
        const total = mb.messages.length
        const limit = Math.min({top}, total)
        const result = []
        for (let i = 0; i < total && result.length < limit; i++) {{
            try {{
                const m = mb.messages[i]
                const subj = (m.subject() || "").toLowerCase()
                const sender = (m.sender() || "").toLowerCase()
                if (subj.includes(query) || sender.includes(query)) {{
                    result.push({{
                        id: m.id(),
                        subject: m.subject(),
                        sender: m.sender(),
                        date: m.dateReceived().toISOString(),
                        read: m.readStatus(),
                    }})
                }}
            }} catch(e) {{}}
        }}
        JSON.stringify(result)
    ''', timeout=120)


def _parse_sender(sender_str):
    """Parse 'Name <email>' into (name, email)."""
    if "<" in sender_str and ">" in sender_str:
        parts = sender_str.rsplit("<", 1)
        name = parts[0].strip().strip('"')
        email = parts[1].rstrip(">").strip()
        return name, email
    return "", sender_str.strip()


def unified_inbox(top_per_account=5, unread_only=True):
    """Fetch recent messages from ALL accounts' inboxes in one call."""
    return run_jxa(f'''
        const Mail = Application("Mail")
        const inboxNames = ["收件箱", "INBOX", "Inbox", "inbox"]
        const accounts = Mail.accounts().filter(a => a.enabled())
        const result = []
        for (const acct of accounts) {{
            try {{
                const mboxes = acct.mailboxes()
                const names = mboxes.map(m => m.name())
                let mb = null
                for (const n of inboxNames) {{
                    if (names.includes(n)) {{ mb = acct.mailboxes.byName(n); break }}
                }}
                if (!mb) continue
                const total = mb.messages.length
                let count = 0
                for (let i = 0; i < total && count < {top_per_account}; i++) {{
                    try {{
                        const m = mb.messages[i]
                        {"if (m.readStatus()) continue;" if unread_only else ""}
                        result.push({{
                            id: m.id(),
                            account: acct.name(),
                            subject: m.subject(),
                            sender: m.sender(),
                            date: m.dateReceived().toISOString(),
                            read: m.readStatus(),
                        }})
                        count++
                    }} catch(e) {{}}
                }}
            }} catch(e) {{}}
        }}
        // Sort all by date descending
        result.sort((a, b) => b.date.localeCompare(a.date))
        JSON.stringify(result)
    ''', timeout=120)


def send_email(to, subject, body, cc=None, account_name=None):
    """Send a new email via Mail.app."""
    to_js = json.dumps(to if isinstance(to, list) else [to])
    cc_js = json.dumps(cc if cc else [])

    # Build account selector — use specific account's email address as sender
    if account_name:
        sender_expr = f'''
            const acct = Mail.accounts.byName({json.dumps(account_name)})
            const senderAddr = acct.emailAddresses()[0]
        '''
        sender_field = "sender: senderAddr,"
    else:
        sender_expr = ""
        sender_field = ""

    return run_jxa(f'''
        const Mail = Application("Mail")
        {sender_expr}
        const msg = Mail.OutgoingMessage({{
            subject: {json.dumps(subject)},
            content: {json.dumps(body)},
            visible: false,
            {sender_field}
        }})
        Mail.outgoingMessages.push(msg)
        // Add recipients
        const toAddrs = {to_js}
        for (const addr of toAddrs) {{
            const r = Mail.ToRecipient({{address: addr}})
            msg.toRecipients.push(r)
        }}
        const ccAddrs = {cc_js}
        for (const addr of ccAddrs) {{
            const r = Mail.CcRecipient({{address: addr}})
            msg.ccRecipients.push(r)
        }}
        // Send
        msg.send()
        JSON.stringify({{sent: true, to: toAddrs, subject: {json.dumps(subject)}}})
    ''', timeout=30)


def reply_to_email(mail_id, body, account_name=None, mailbox_name=None, reply_all=False):
    """Reply to an email. Fetches original, composes reply via Mail.app."""
    mb = _mb_expr(account_name, mailbox_name)
    try:
        numeric_id = int(mail_id)
    except (ValueError, TypeError):
        print(f"ERROR: Invalid mail ID: {mail_id}", file=sys.stderr)
        sys.exit(1)

    action = "replyTo" if not reply_all else "replyTo"
    return run_jxa(f'''
        const Mail = Application("Mail")
        const mb = {mb}
        const total = Math.min(mb.messages.length, 200)
        let found = null
        for (let i = 0; i < total; i++) {{
            try {{
                if (mb.messages[i].id() === {numeric_id}) {{
                    found = mb.messages[i]
                    break
                }}
            }} catch(e) {{}}
        }}
        if (!found) {{
            JSON.stringify({{error: "Message not found"}})
        }} else {{
            const reply = Mail.reply(found, {{replyToAll: {str(reply_all).lower()}}})
            // reply is an OutgoingMessage — set body
            reply.content = {json.dumps(body)} + "\\n\\n" + reply.content()
            reply.send()
            JSON.stringify({{sent: true, replied_to: found.subject(), reply_all: {str(reply_all).lower()}}})
        }}
    ''', timeout=30)


def mark_messages(mail_ids, read=True, account_name=None, mailbox_name=None):
    """Mark messages as read or unread in Mail.app."""
    mb = _mb_expr(account_name, mailbox_name)
    try:
        ids_js = json.dumps([int(i) for i in mail_ids])
    except (ValueError, TypeError):
        print(f"ERROR: Invalid mail ID(s) — must be numeric", file=sys.stderr)
        sys.exit(1)
    status = "true" if read else "false"

    return run_jxa(f'''
        const Mail = Application("Mail")
        const mb = {mb}
        const targetIds = new Set({ids_js})
        const total = Math.min(mb.messages.length, 500)
        let changed = 0
        for (let i = 0; i < total; i++) {{
            try {{
                const m = mb.messages[i]
                if (targetIds.has(m.id())) {{
                    m.readStatus = {status}
                    changed++
                    if (changed >= targetIds.size) break
                }}
            }} catch(e) {{}}
        }}
        JSON.stringify({{changed: changed, requested: targetIds.size}})
    ''', timeout=60)


def main():
    parser = argparse.ArgumentParser(description="Mac Mail.app Email CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("accounts", help="List Mail.app accounts")

    p_inbox = sub.add_parser("inbox", help="Unified inbox across all accounts")
    p_inbox.add_argument("--top", type=int, default=5, help="Messages per account")
    p_inbox.add_argument("--all", action="store_true", help="Include read messages too")

    p_mb = sub.add_parser("mailboxes", help="List mailboxes for an account")
    p_mb.add_argument("account", help="Account name")

    p_list = sub.add_parser("list", help="List recent messages")
    p_list.add_argument("--account", "-a", help="Account name")
    p_list.add_argument("--mailbox", "-m", help="Mailbox name")
    p_list.add_argument("--top", type=int, default=10, help="Number of messages")
    p_list.add_argument("--unread", action="store_true", help="Unread only")
    p_list.add_argument("--date", help="Specific date (YYYY-MM-DD)")
    p_list.add_argument("--after", help="After date (YYYY-MM-DD)")
    p_list.add_argument("--before", help="Before date (YYYY-MM-DD)")
    p_list.add_argument("--preview", action="store_true", help="Include body preview (slower)")

    p_read = sub.add_parser("read", help="Read full message content")
    p_read.add_argument("mail_id", help="Mail.app message ID")
    p_read.add_argument("--account", "-a", help="Account name (speeds up lookup)")
    p_read.add_argument("--mailbox", "-m", help="Mailbox name")

    p_search = sub.add_parser("search", help="Search emails by keyword")
    p_search.add_argument("query", help="Search keyword (matches subject & sender)")
    p_search.add_argument("--account", "-a", help="Account name")
    p_search.add_argument("--mailbox", "-m", help="Mailbox name")
    p_search.add_argument("--top", type=int, default=10, help="Max results")

    p_mark = sub.add_parser("mark", help="Mark messages as read/unread")
    p_mark.add_argument("action", choices=["read", "unread"], help="Mark as read or unread")
    p_mark.add_argument("mail_ids", nargs="+", help="One or more message IDs")
    p_mark.add_argument("--account", "-a", help="Account name")
    p_mark.add_argument("--mailbox", "-m", help="Mailbox name")

    p_send = sub.add_parser("send", help="Send a new email")
    p_send.add_argument("--to", required=True, nargs="+", help="Recipient(s)")
    p_send.add_argument("--subject", "-s", required=True, help="Subject")
    p_send.add_argument("--body", "-b", required=True, help="Body text")
    p_send.add_argument("--cc", nargs="+", help="CC recipient(s)")
    p_send.add_argument("--account", "-a", help="Send from this account")

    p_reply = sub.add_parser("reply", help="Reply to an email")
    p_reply.add_argument("mail_id", help="Message ID to reply to")
    p_reply.add_argument("--body", "-b", required=True, help="Reply body text")
    p_reply.add_argument("--account", "-a", help="Account name")
    p_reply.add_argument("--mailbox", "-m", help="Mailbox name")
    p_reply.add_argument("--all", action="store_true", help="Reply all")

    sub.add_parser("stats", help="Show local cache statistics")

    args = parser.parse_args()

    if args.command == "accounts":
        result = list_accounts()
    elif args.command == "inbox":
        result = unified_inbox(top_per_account=args.top, unread_only=not args.all)
    elif args.command == "mailboxes":
        result = list_mailboxes(args.account)
    elif args.command == "list":
        result = list_messages(account_name=args.account, mailbox_name=args.mailbox,
                               top=args.top, unread_only=args.unread,
                               date_on=args.date, date_after=args.after,
                               date_before=args.before, preview=args.preview)
    elif args.command == "read":
        result = read_message(args.mail_id, account_name=args.account, mailbox_name=args.mailbox)
    elif args.command == "search":
        result = search_messages(args.query, account_name=args.account,
                                 mailbox_name=args.mailbox, top=args.top)
    elif args.command == "mark":
        result = mark_messages(args.mail_ids, read=(args.action == "read"),
                               account_name=args.account, mailbox_name=args.mailbox)
    elif args.command == "send":
        result = send_email(to=args.to, subject=args.subject, body=args.body,
                            cc=args.cc, account_name=args.account)
    elif args.command == "reply":
        result = reply_to_email(args.mail_id, body=args.body,
                                account_name=args.account, mailbox_name=args.mailbox,
                                reply_all=args.all)
    elif args.command == "stats":
        conn = get_conn()
        result = get_db_stats(conn)
        conn.close()

    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
