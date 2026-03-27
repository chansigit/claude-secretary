"""
Fetch calendar events from Microsoft Graph API.

Usage:
  python ms_calendar.py today
  python ms_calendar.py week
  python ms_calendar.py range START_DATE END_DATE   (format: YYYY-MM-DD)
  python ms_calendar.py calendars
"""

import argparse
import json
import sys
from datetime import datetime, timedelta
import requests
from ms_auth import get_token

GRAPH_BASE = "https://graph.microsoft.com/v1.0"


def api_get(url, token, params=None):
    """GET from Graph API. url can be a relative path or full URL."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Prefer": 'outlook.timezone="America/Los_Angeles"',
    }
    if url.startswith("http"):
        full_url = url
    else:
        full_url = f"{GRAPH_BASE}{url}"
    resp = requests.get(full_url, headers=headers, params=params)
    if resp.status_code != 200:
        print(f"ERROR: API returned {resp.status_code}: {resp.text}", file=sys.stderr)
        sys.exit(1)
    return resp.json()


def get_events(token, start_dt, end_dt):
    endpoint = "/me/calendarView"
    params = {
        "startDateTime": start_dt,
        "endDateTime": end_dt,
        "$select": "id,subject,start,end,location,organizer,isAllDay,isCancelled,bodyPreview,onlineMeeting,attendees",
        "$orderby": "start/dateTime",
        "$top": 100,
    }
    data = api_get(endpoint, token, params)
    events = []
    for e in data.get("value", []):
        organizer = e.get("organizer", {}).get("emailAddress", {})
        location = e.get("location", {}).get("displayName", "")
        online = e.get("onlineMeeting", {})
        join_url = online.get("joinUrl", "") if online else ""

        attendees = []
        for a in e.get("attendees", []):
            addr = a.get("emailAddress", {})
            attendees.append({
                "name": addr.get("name", ""),
                "email": addr.get("address", ""),
                "status": a.get("status", {}).get("response", ""),
            })

        events.append({
            "id": e["id"],
            "subject": e.get("subject", "(no title)"),
            "start": e.get("start", {}).get("dateTime", ""),
            "end": e.get("end", {}).get("dateTime", ""),
            "all_day": e.get("isAllDay", False),
            "cancelled": e.get("isCancelled", False),
            "location": location,
            "organizer_name": organizer.get("name", ""),
            "organizer_email": organizer.get("address", ""),
            "preview": e.get("bodyPreview", "")[:150],
            "join_url": join_url,
            "attendees": attendees,
        })
    return events


def list_calendars(token):
    data = api_get("/me/calendars", token, {"$top": 50})
    calendars = []
    for c in data.get("value", []):
        calendars.append({
            "id": c["id"],
            "name": c["name"],
            "color": c.get("color", ""),
            "can_edit": c.get("canEdit", False),
            "is_default": c.get("isDefaultCalendar", False),
        })
    return calendars


def main():
    parser = argparse.ArgumentParser(description="Microsoft Calendar CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("today", help="Today's events")
    sub.add_parser("week", help="This week's events")

    p_range = sub.add_parser("range", help="Events in date range")
    p_range.add_argument("start", help="Start date (YYYY-MM-DD)")
    p_range.add_argument("end", help="End date (YYYY-MM-DD)")

    sub.add_parser("calendars", help="List calendars")

    args = parser.parse_args()
    token = get_token()

    if args.command == "today":
        now = datetime.now()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        end = now.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()
        result = get_events(token, start, end)
    elif args.command == "week":
        now = datetime.now()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        end = (now + timedelta(days=7)).replace(hour=23, minute=59, second=59, microsecond=0).isoformat()
        result = get_events(token, start, end)
    elif args.command == "range":
        # No timezone suffix — Graph API interprets per Prefer: outlook.timezone header
        start = f"{args.start}T00:00:00"
        end = f"{args.end}T23:59:59"
        result = get_events(token, start, end)
    elif args.command == "calendars":
        result = list_calendars(token)

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
