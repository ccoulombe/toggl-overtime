#!/usr/bin/env python3
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta
import os
import sys

from dotenv import load_dotenv
import requests

WEEKLY_HOURS = 35
TOGGL_API_BASE = "https://api.track.toggl.com"
MAX_RANGE_DAYS = 365


def iter_date_chunks(start_date, end_date):
    chunk_start = start_date
    while chunk_start <= end_date:
        chunk_end = min(chunk_start + timedelta(days=MAX_RANGE_DAYS - 1), end_date)
        yield chunk_start, chunk_end
        chunk_start = chunk_end + timedelta(days=1)


def fetch_user(session):
    response = session.get(f"{TOGGL_API_BASE}/api/v9/me", timeout=30)
    response.raise_for_status()
    return response.json()


def fetch_total_hours(session, workspace_id, start_date, end_date, user_id):
    url = f"{TOGGL_API_BASE}/reports/api/v3/workspace/{workspace_id}/search/time_entries/totals"
    total_seconds = 0

    for chunk_start, chunk_end in iter_date_chunks(start_date, end_date):
        payload = {
            "start_date": chunk_start.isoformat(),
            "end_date": chunk_end.isoformat(),
            "user_ids": [user_id],
        }
        response = session.post(url, json=payload, timeout=30)
        response.raise_for_status()
        total_seconds += (response.json() or {}).get("seconds") or 0

    return total_seconds / 3600


def fetch_entries(session, workspace_id, start_date, end_date, user_id):
    url = f"{TOGGL_API_BASE}/reports/api/v3/workspace/{workspace_id}/search/time_entries"
    entries = []
    seen_ids = set()

    for chunk_start, chunk_end in iter_date_chunks(start_date, end_date):
        payload = {
            "start_date": chunk_start.isoformat(),
            "end_date": chunk_end.isoformat(),
            "user_ids": [user_id],
            "grouped": True,
        }

        while True:
            response = session.post(url, json=payload, timeout=30)
            response.raise_for_status()

            for group in response.json() or []:
                for entry in group.get("time_entries", []):
                    entry_id = entry.get("id")
                    if entry_id is not None:
                        if entry_id in seen_ids:
                            continue
                        seen_ids.add(entry_id)
                    entries.append(entry)

            next_row = response.headers.get("X-Next-Row-Number")
            if not next_row:
                break

            next_row_number = int(next_row)
            if next_row_number <= payload.get("first_row_number", 0):
                break
            payload["first_row_number"] = next_row_number

    return entries


def group_by_week(entries):
    weekly_hours = defaultdict(float)

    for entry in entries:
        seconds = entry.get("seconds", 0)
        if seconds <= 0 or not entry.get("start"):
            continue

        start = datetime.fromisoformat(entry["start"]).astimezone()
        year, week, _ = start.isocalendar()
        weekly_hours[(year, week)] += seconds / 3600

    return weekly_hours


def expected_hours_by_week(start_date, end_date, weekly_hours):
    weekdays_by_week = defaultdict(int)

    day = start_date
    while day <= end_date:
        year, week, weekday = day.isocalendar()
        weekdays_by_week[(year, week)] += 1 if weekday <= 5 else 0
        day += timedelta(days=1)

    return {
        week_key: weekdays * weekly_hours / 5
        for week_key, weekdays in weekdays_by_week.items()
    }


def calculate_overtime(worked_by_week, expected_by_week):
    breakdown = []
    total_worked = 0.0
    total_expected = 0.0

    for year, week in sorted(expected_by_week.keys() | worked_by_week.keys()):
        worked = worked_by_week.get((year, week), 0.0)
        expected = expected_by_week.get((year, week), 0.0)
        overtime = worked - expected

        breakdown.append({
            "year": year,
            "week": week,
            "worked": worked,
            "expected": expected,
            "overtime": overtime,
        })

        total_worked += worked
        total_expected += expected

    return breakdown, total_worked, total_expected


def format_hours(hours, signed=False):
    total_minutes = round(abs(hours) * 60)
    h, m = divmod(total_minutes, 60)
    if total_minutes == 0:
        sign = ""
    elif hours < 0:
        sign = "-"
    elif signed:
        sign = "+"
    else:
        sign = ""
    unit = "minute" if m == 1 else "minutes"
    return f"{sign}{h}h {m} {unit}"


def print_report(
    breakdown, total_worked, total_expected, start_date, end_date, summary_only=False
):
    print(f"\n===== OVERTIME REPORT ({start_date} to {end_date}) =====\n")

    if not summary_only:
        for row in breakdown:
            print(f"Week {row['week']:02d} ({row['year']}):")
            print(f"  Worked:   {format_hours(row['worked'])}")
            print(f"  Expected: {format_hours(row['expected'])}")
            print(f"  Overtime: {format_hours(row['overtime'], signed=True)}\n")
        print("===== TOTALS =====")

    print(f"Total worked:   {format_hours(total_worked)}")
    print(f"Total expected: {format_hours(total_expected)}")
    print(f"Total overtime: {format_hours(total_worked - total_expected, signed=True)}\n")


def parse_date(value):
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid date '{value}'. Expected YYYY-MM-DD."
        ) from exc


def main():
    parser = argparse.ArgumentParser(
        description="Calculate Toggl overtime over a given period."
    )
    parser.add_argument(
        "--start", required=True, type=parse_date, help="Start date (YYYY-MM-DD)"
    )
    parser.add_argument(
        "--end",
        type=parse_date,
        default=date.today(),
        help="End date (YYYY-MM-DD, defaults to today)",
    )
    parser.add_argument(
        "--workspace",
        type=int,
        help="Workspace ID (defaults to your default Toggl workspace)",
    )
    parser.add_argument(
        "--weekly-hours",
        type=float,
        default=WEEKLY_HOURS,
        help=f"Expected weekly hours (default: {WEEKLY_HOURS})",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Only display the summary totals",
    )

    args = parser.parse_args()
    if args.start > args.end:
        parser.error("--start must be on or before --end.")
    if args.weekly_hours < 0:
        parser.error("--weekly-hours must be non-negative.")

    load_dotenv()

    api_token = os.getenv("TOGGL_API_TOKEN")
    if not api_token:
        print(
            "Error: TOGGL_API_TOKEN not found in environment or .env",
            file=sys.stderr,
        )
        sys.exit(1)

    expected_by_week = expected_hours_by_week(args.start, args.end, args.weekly_hours)

    try:
        with requests.Session() as session:
            session.auth = (api_token, "api_token")
            user = fetch_user(session)
            workspace_id = (
                args.workspace
                if args.workspace is not None
                else user["default_workspace_id"]
            )
            if args.summary:
                total_worked = fetch_total_hours(
                    session, workspace_id, args.start, args.end, user["id"]
                )
                total_expected = sum(expected_by_week.values())
                breakdown = []
            else:
                entries = fetch_entries(
                    session, workspace_id, args.start, args.end, user["id"]
                )
                worked_by_week = group_by_week(entries)
                breakdown, total_worked, total_expected = calculate_overtime(
                    worked_by_week, expected_by_week
                )
    except requests.HTTPError as exc:
        print(
            f"Toggl API error ({exc.response.status_code}): {exc.response.text}",
            file=sys.stderr,
        )
        sys.exit(1)
    except requests.RequestException as exc:
        print(f"Request failed: {exc}", file=sys.stderr)
        sys.exit(1)

    print_report(
        breakdown,
        total_worked,
        total_expected,
        args.start,
        args.end,
        summary_only=args.summary,
    )


if __name__ == "__main__":
    main()
