"""
Mac Calendar.app integration via JXA (JavaScript for Automation).
Reads calendar events from locally synced accounts — zero network calls.

Usage:
  python mac_calendar.py calendars
  python mac_calendar.py today
  python mac_calendar.py week
  python mac_calendar.py range START_DATE END_DATE
  python mac_calendar.py date YYYY-MM-DD
  python mac_calendar.py search QUERY [--days N]
"""

import argparse
import json
import subprocess
import sys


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


def list_calendars():
    return run_jxa('''
        const Cal = Application("Calendar")
        const calendars = Cal.calendars()
        JSON.stringify(calendars.map(c => ({
            name: c.name(),
            description: c.description() || "",
            writable: c.writable(),
        })))
    ''')


def _get_events_jxa(start_expr, end_expr, include_attendees=False):
    """Build JXA to fetch events between two date expressions."""
    attendee_block = ""
    attendee_field = ""
    if include_attendees:
        attendee_block = """
                    const attendees = []
                    try {
                        const atts = e.attendees()
                        for (const a of atts) {
                            attendees.push({
                                name: a.displayName() || "",
                                email: a.email() || "",
                                status: a.participationStatus() || "",
                            })
                        }
                    } catch(err) {}"""
        attendee_field = "attendees: attendees,"

    return f'''
        const Cal = Application("Calendar")
        const startDate = {start_expr}
        const endDate = {end_expr}
        const calendars = Cal.calendars()
        const result = []
        for (const cal of calendars) {{
            try {{
                const events = cal.events.whose({{
                    _and: [
                        {{startDate: {{_greaterThan: startDate}}}},
                        {{startDate: {{_lessThan: endDate}}}}
                    ]
                }})()
                for (const e of events) {{
                    {attendee_block}
                    result.push({{
                        id: e.uid(),
                        summary: e.summary() || "(no title)",
                        start: e.startDate().toISOString(),
                        end: e.endDate().toISOString(),
                        location: e.location() || "",
                        description: (e.description() || "").substring(0, 300),
                        calendar: cal.name(),
                        allDay: e.alldayEvent(),
                        status: e.status(),
                        url: e.url() || "",
                        {attendee_field}
                    }})
                }}
            }} catch(err) {{}}
        }}
        result.sort((a, b) => a.start.localeCompare(b.start))
        JSON.stringify(result)
    '''


def get_events_today():
    return run_jxa(_get_events_jxa(
        'new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate())',
        'new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate() + 1)',
        include_attendees=True,
    ))


def get_events_week():
    return run_jxa(_get_events_jxa(
        'new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate())',
        'new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate() + 7)',
    ))


def get_events_range(start_date, end_date):
    """start_date, end_date in YYYY-MM-DD format."""
    return run_jxa(_get_events_jxa(
        f'new Date({json.dumps(start_date)} + "T00:00:00")',
        f'new Date({json.dumps(end_date)} + "T23:59:59")',
    ), timeout=120)


def get_events_date(date_str):
    """Get events for a specific date (YYYY-MM-DD) — includes attendees."""
    return run_jxa(_get_events_jxa(
        f'new Date({json.dumps(date_str)} + "T00:00:00")',
        f'new Date({json.dumps(date_str)} + "T23:59:59")',
        include_attendees=True,
    ), timeout=120)


def search_events(query, days=30):
    """Search events by summary/location within the next N days."""
    safe_query = json.dumps(query)
    return run_jxa(f'''
        const Cal = Application("Calendar")
        const now = new Date()
        const startDate = new Date(now.getFullYear(), now.getMonth(), now.getDate() - {days})
        const endDate = new Date(now.getFullYear(), now.getMonth(), now.getDate() + {days})
        const query = {safe_query}.toLowerCase()
        const calendars = Cal.calendars()
        const result = []
        for (const cal of calendars) {{
            try {{
                const events = cal.events.whose({{
                    _and: [
                        {{startDate: {{_greaterThan: startDate}}}},
                        {{startDate: {{_lessThan: endDate}}}}
                    ]
                }})()
                for (const e of events) {{
                    const summary = (e.summary() || "").toLowerCase()
                    const location = (e.location() || "").toLowerCase()
                    const desc = (e.description() || "").toLowerCase()
                    if (summary.includes(query) || location.includes(query) || desc.includes(query)) {{
                        result.push({{
                            id: e.uid(),
                            summary: e.summary() || "(no title)",
                            start: e.startDate().toISOString(),
                            end: e.endDate().toISOString(),
                            location: e.location() || "",
                            calendar: cal.name(),
                            allDay: e.alldayEvent(),
                        }})
                    }}
                }}
            }} catch(err) {{}}
        }}
        result.sort((a, b) => a.start.localeCompare(b.start))
        JSON.stringify(result)
    ''', timeout=120)


def detect_conflicts(events):
    """Detect overlapping events from a list of events."""
    if not events:
        return []
    timed = [e for e in events if not e.get("allDay")]
    timed.sort(key=lambda e: e["start"])
    conflicts = []
    for i in range(len(timed)):
        for j in range(i + 1, len(timed)):
            if timed[j]["start"] < timed[i]["end"]:
                conflicts.append({
                    "event_a": timed[i]["summary"],
                    "event_b": timed[j]["summary"],
                    "overlap_start": timed[j]["start"],
                    "overlap_end": min(timed[i]["end"], timed[j]["end"]),
                })
            else:
                break
    return conflicts


def build_agenda(events):
    """Group events by date for agenda view."""
    days = {}
    for e in events or []:
        date_key = e["start"][:10]
        days.setdefault(date_key, []).append(e)
    return days


def main():
    parser = argparse.ArgumentParser(description="Mac Calendar.app CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("calendars", help="List all calendars")
    sub.add_parser("today", help="Today's events")
    sub.add_parser("week", help="Next 7 days' events")

    p_agenda = sub.add_parser("agenda", help="Agenda view — next N days grouped by date")
    p_agenda.add_argument("--days", type=int, default=7, help="Number of days (default: 7)")

    p_range = sub.add_parser("range", help="Events in date range")
    p_range.add_argument("start", help="Start date (YYYY-MM-DD)")
    p_range.add_argument("end", help="End date (YYYY-MM-DD)")

    p_date = sub.add_parser("date", help="Events on a specific date")
    p_date.add_argument("date_str", help="Date (YYYY-MM-DD)")

    p_search = sub.add_parser("search", help="Search events by keyword")
    p_search.add_argument("query", help="Search keyword")
    p_search.add_argument("--days", type=int, default=30, help="Search range in days (past and future)")

    args = parser.parse_args()

    if args.command == "calendars":
        result = list_calendars()
    elif args.command == "today":
        events = get_events_today() or []
        conflicts = detect_conflicts(events)
        result = {"events": events, "conflicts": conflicts}
    elif args.command == "week":
        events = get_events_week() or []
        conflicts = detect_conflicts(events)
        result = {"events": events, "conflicts": conflicts}
    elif args.command == "agenda":
        from datetime import datetime, timedelta
        now = datetime.now()
        start = now.strftime("%Y-%m-%d")
        end = (now + timedelta(days=args.days)).strftime("%Y-%m-%d")
        events = get_events_range(start, end) or []
        result = {
            "agenda": build_agenda(events),
            "conflicts": detect_conflicts(events),
            "total_events": len(events),
        }
    elif args.command == "range":
        events = get_events_range(args.start, args.end) or []
        conflicts = detect_conflicts(events)
        result = {"events": events, "conflicts": conflicts}
    elif args.command == "date":
        events = get_events_date(args.date_str) or []
        conflicts = detect_conflicts(events)
        result = {"events": events, "conflicts": conflicts}
    elif args.command == "search":
        result = search_events(args.query, days=args.days)

    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
