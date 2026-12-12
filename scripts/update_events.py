"""Turn the troop's public Google Calendar into events.json for the website.

Run by .github/workflows/calendar.yml. Plain weekly meetings are left out of the
events, so the page shows campouts and special events; their dates go in "meetings"
for the visit form. If the calendar can't be read this fails
and the last good events.json stays in place.
"""
import json
import re
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events

FEED = "https://calendar.google.com/calendar/ical/wyomingtroop221bsa%40gmail.com/public/basic.ics"
TZ = ZoneInfo("America/New_York")
ROUTINE = {"troop meeting", "plc meeting"}


def day(d):
    return f"{d:%b} {d.day}"


def clock(t, suffix=True):
    s = str(t.hour % 12 or 12) + (f":{t.minute:02}" if t.minute else "")
    if suffix:
        s += " am" if t.hour < 12 else " pm"
    return s


def place(text):
    lines = [p.strip() for p in text.split("\n") if p.strip(" ,")]
    if not lines:
        return ""
    if re.fullmatch(r"tbd|tdb|tba", lines[0], re.I):
        return "Location to be announced"
    if lines[0][0].isdigit():  # only a street address, so keep the town too
        return re.sub(r",?\s*United States$", "", ", ".join(lines)).strip(" ,")
    return lines[0]


def shape(ev):
    name = " ".join(str(ev.get("SUMMARY", "")).split())
    if not name or name.lower() in ROUTINE or ev.get("STATUS") == "CANCELLED":
        return None
    start = ev["DTSTART"].dt
    end = ev["DTEND"].dt if "DTEND" in ev else start
    where = place(str(ev.get("LOCATION", "")))

    if isinstance(start, datetime):
        start, end = start.astimezone(TZ), end.astimezone(TZ)
        same_half = (start.hour < 12) == (end.hour < 12)
        when = f"{clock(start, not same_half)}–{clock(end)}" if end > start else clock(start)
        first, last = start.date(), end.date()
    else:
        first, last = start, max(start, end - timedelta(days=1))  # all-day end is exclusive
        if first == last:
            when = ""
        elif first.month == last.month:
            when = f"{day(first)}–{last.day}"
        else:
            when = f"{day(first)}–{day(last)}"

    low = name.lower()
    if re.match(r"camp-?out\b", low):
        tag = "Campout"
        name = re.sub(r"^camp-?out\s*[-–:]\s*", "Campout: ", name, flags=re.I)
    elif "summer camp" in low:
        tag = "Summer camp"
    elif "merit badge" in low:
        tag = "Merit badges"
    elif "court of honor" in low:
        tag = "Ceremony"
    elif low.startswith("troop meeting"):
        tag = "Meeting"
    elif first != last:
        tag = "Overnight"
    else:
        tag = "Event"
    if low.startswith("troop meeting"):
        name = re.sub(r"^troop meeting\s*[-–:]\s*", "", name, flags=re.I)
        name = name[:1].upper() + name[1:]
        when = f"Monday troop meeting, {when}" if first.weekday() == 0 else f"Troop meeting, {when}"

    return {"start": first.isoformat(), "end": last.isoformat(), "title": name,
            "detail": " · ".join(p for p in (when, where) if p), "tag": tag}


def meeting_day(ev):
    """Date of a regular Monday meeting. Special nights are skipped: they may be elsewhere."""
    name = " ".join(str(ev.get("SUMMARY", "")).split()).lower()
    if name != "troop meeting" or ev.get("STATUS") == "CANCELLED":
        return None
    start = ev["DTSTART"].dt
    start = start.astimezone(TZ).date() if isinstance(start, datetime) else start
    return start.isoformat() if start.weekday() == 0 else None


def main():
    with urllib.request.urlopen(FEED, timeout=60) as r:
        cal = icalendar.Calendar.from_ical(r.read())
    today = datetime.now(TZ).date()
    found = list(recurring_ical_events.of(cal).between(today, today + timedelta(days=365)))
    events = sorted(filter(None, map(shape, found)), key=lambda e: (e["start"], e["title"]))
    meetings = sorted(set(filter(None, map(meeting_day, found))))
    # The month makes sure there is a commit at least monthly: GitHub switches off
    # scheduled jobs in public repos after 60 days without activity.
    out = {"month": f"{today:%Y-%m}", "meetings": meetings, "events": events}
    with open("events.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{len(events)} events, {len(meetings)} meetings")


if __name__ == "__main__":
    main()
