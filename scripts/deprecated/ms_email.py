"""
Microsoft Email CLI with local SQLite caching.

Sync strategy:
  - `sync` pulls new emails from Graph API into local SQLite
  - `list` / `search` / `read` query LOCAL database first (zero API calls)
  - `read` falls back to API if full body not yet cached, then caches it

Usage:
  python ms_email.py sync [--full] [--days N]
  python ms_email.py list [--top N] [--unread] [--folder FOLDER]
  python ms_email.py search QUERY [--from EMAIL] [--after DATE] [--before DATE] [--limit N]
  python ms_email.py read MESSAGE_ID
  python ms_email.py folders
  python ms_email.py stats
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from html import unescape

import requests
from ms_auth import get_token
from db import get_conn, upsert_email, search_emails, get_email_by_id, get_db_stats, get_sync_state, set_sync_state

GRAPH_BASE = "https://graph.microsoft.com/v1.0"


def api_get(url, token, params=None):
    """GET from Graph API. url can be a relative path or full URL (for pagination)."""
    headers = {"Authorization": f"Bearer {token}"}
    if url.startswith("http"):
        full_url = url
    else:
        full_url = f"{GRAPH_BASE}{url}"
    resp = requests.get(full_url, headers=headers, params=params)
    if resp.status_code != 200:
        print(f"ERROR: API returned {resp.status_code}: {resp.text}", file=sys.stderr)
        sys.exit(1)
    return resp.json()


def html_to_text(html):
    """Simple HTML to plain text conversion."""
    if not html:
        return ""
    text = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL)
    text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL)
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</(p|div|tr|li|h[1-6])>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'<[^>]+>', '', text)
    text = unescape(text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def sync_emails(token, full=False, days=7, folder="inbox"):
    """
    Pull emails from Graph API and cache them locally.
    - Incremental: only fetches emails newer than last sync
    - Full: fetches last N days of email
    """
    conn = get_conn()

    if full:
        since = (datetime.utcnow() - timedelta(days=days)).isoformat() + "Z"
        print(f"Full sync: fetching emails from last {days} days...", file=sys.stderr)
    else:
        last_sync = get_sync_state(conn, f"last_sync_{folder}")
        if last_sync:
            since = last_sync
            print(f"Incremental sync: fetching emails since {since}...", file=sys.stderr)
        else:
            since = (datetime.utcnow() - timedelta(days=days)).isoformat() + "Z"
            print(f"First sync: fetching emails from last {days} days...", file=sys.stderr)

    endpoint = f"/me/mailFolders/{folder}/messages"
    params = {
        "$top": 50,
        "$select": "id,subject,from,toRecipients,ccRecipients,receivedDateTime,isRead,importance,bodyPreview,hasAttachments,body",
        "$orderby": "receivedDateTime desc",
        "$filter": f"receivedDateTime ge {since}",
    }

    total = 0
    while endpoint:
        data = api_get(endpoint, token, params)
        for msg in data.get("value", []):
            from_addr = msg.get("from", {}).get("emailAddress", {})
            to_list = [r["emailAddress"]["address"] for r in msg.get("toRecipients", [])]
            cc_list = [r["emailAddress"]["address"] for r in msg.get("ccRecipients", [])]
            body = msg.get("body", {})
            body_content = body.get("content", "")
            body_type = body.get("contentType", "text")

            if body_type == "html":
                body_text = html_to_text(body_content)
                body_html = body_content
            else:
                body_text = body_content
                body_html = None

            email = {
                "id": msg["id"],
                "subject": msg.get("subject", "(no subject)"),
                "from_name": from_addr.get("name", ""),
                "from_email": from_addr.get("address", ""),
                "to": to_list,
                "cc": cc_list,
                "received_at": msg.get("receivedDateTime", ""),
                "unread": not msg.get("isRead", True),
                "importance": msg.get("importance", "normal"),
                "has_attachments": msg.get("hasAttachments", False),
                "body_preview": msg.get("bodyPreview", "")[:200],
                "body_text": body_text,
                "body_html": body_html,
                "folder": folder,
            }
            upsert_email(conn, email)
            total += 1

        # Handle pagination
        next_link = data.get("@odata.nextLink")
        if next_link:
            endpoint = next_link  # full URL, api_get handles it
            params = None  # nextLink includes all params
        else:
            endpoint = None

    set_sync_state(conn, f"last_sync_{folder}", datetime.utcnow().isoformat() + "Z")
    conn.commit()
    conn.close()
    return {"synced": total, "folder": folder}


def read_email_local(message_id, token=None):
    """
    Read email from local DB. If body is missing, fetch from API and cache.
    """
    conn = get_conn()
    email = get_email_by_id(conn, message_id)

    if email and email.get("body_text"):
        conn.close()
        return email

    # Body not cached — fetch from API
    if token is None:
        token = get_token()

    endpoint = f"/me/messages/{message_id}"
    params = {
        "$select": "id,subject,from,toRecipients,ccRecipients,receivedDateTime,isRead,body,importance,hasAttachments,attachments",
        "$expand": "attachments($select=name,contentType,size)",
    }
    msg = api_get(endpoint, token, params)
    from_addr = msg.get("from", {}).get("emailAddress", {})
    to_list = [r["emailAddress"]["address"] for r in msg.get("toRecipients", [])]
    cc_list = [r["emailAddress"]["address"] for r in msg.get("ccRecipients", [])]
    attachments = [
        {"name": a["name"], "type": a.get("contentType", ""), "size": a.get("size", 0)}
        for a in msg.get("attachments", [])
    ]
    body = msg.get("body", {})
    body_content = body.get("content", "")
    body_type = body.get("contentType", "text")

    if body_type == "html":
        body_text = html_to_text(body_content)
        body_html = body_content
    else:
        body_text = body_content
        body_html = None

    email_data = {
        "id": msg["id"],
        "subject": msg.get("subject", ""),
        "from_name": from_addr.get("name", ""),
        "from_email": from_addr.get("address", ""),
        "to": to_list,
        "cc": cc_list,
        "received_at": msg.get("receivedDateTime", ""),
        "unread": not msg.get("isRead", True),
        "importance": msg.get("importance", "normal"),
        "has_attachments": msg.get("hasAttachments", False),
        "body_text": body_text,
        "body_html": body_html,
        "attachments": attachments,
    }
    upsert_email(conn, email_data)
    conn.commit()

    result = get_email_by_id(conn, message_id)
    conn.close()
    return result


def list_folders_api(token):
    data = api_get("/me/mailFolders", token, {"$top": 50})
    folders = []
    for f in data.get("value", []):
        folders.append({
            "id": f["id"],
            "name": f["displayName"],
            "unread_count": f.get("unreadItemCount", 0),
            "total_count": f.get("totalItemCount", 0),
        })
    return folders


def main():
    parser = argparse.ArgumentParser(description="Microsoft Email CLI (with local cache)")
    sub = parser.add_subparsers(dest="command", required=True)

    # sync
    p_sync = sub.add_parser("sync", help="Sync emails from server to local DB")
    p_sync.add_argument("--full", action="store_true", help="Full re-sync (not just incremental)")
    p_sync.add_argument("--days", type=int, default=7, help="Days of history for full sync (default: 7)")
    p_sync.add_argument("--folder", default="inbox", help="Folder to sync")

    # list (local)
    p_list = sub.add_parser("list", help="List emails from local cache")
    p_list.add_argument("--top", type=int, default=20, help="Number of emails")
    p_list.add_argument("--unread", action="store_true", help="Unread only")
    p_list.add_argument("--folder", default=None, help="Filter by folder")

    # search (local)
    p_search = sub.add_parser("search", help="Full-text search emails locally")
    p_search.add_argument("query", nargs="?", help="Search keywords")
    p_search.add_argument("--from", dest="from_email", help="Filter by sender email")
    p_search.add_argument("--after", help="After date (YYYY-MM-DD)")
    p_search.add_argument("--before", help="Before date (YYYY-MM-DD)")
    p_search.add_argument("--importance", choices=["high", "normal", "low"], help="Filter by importance")
    p_search.add_argument("--limit", type=int, default=50, help="Max results")

    # read
    p_read = sub.add_parser("read", help="Read a specific email (local first, API fallback)")
    p_read.add_argument("message_id", help="Message ID")

    # folders (API)
    sub.add_parser("folders", help="List mail folders (from server)")

    # stats
    sub.add_parser("stats", help="Show local database statistics")

    args = parser.parse_args()

    if args.command == "sync":
        token = get_token()
        result = sync_emails(token, full=args.full, days=args.days, folder=args.folder)
    elif args.command == "list":
        conn = get_conn()
        result = search_emails(conn, unread_only=args.unread, folder=args.folder, limit=args.top)
        conn.close()
    elif args.command == "search":
        conn = get_conn()
        date_from = f"{args.after}T00:00:00Z" if args.after else None
        date_to = f"{args.before}T23:59:59Z" if args.before else None
        result = search_emails(conn, query=args.query, from_email=args.from_email,
                               date_from=date_from, date_to=date_to,
                               importance=args.importance, limit=args.limit)
        conn.close()
    elif args.command == "read":
        result = read_email_local(args.message_id)
    elif args.command == "folders":
        token = get_token()
        result = list_folders_api(token)
    elif args.command == "stats":
        conn = get_conn()
        result = get_db_stats(conn)
        conn.close()

    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
