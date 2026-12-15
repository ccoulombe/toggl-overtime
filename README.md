# Toggl Time Breakdown

CLI script ([toggl-overtime.py](toggl-overtime.py)) that fetches your time entries from the Toggl Track Reports API v3 and computes weekly and total overtime over a given date range.

## Prerequisites

- Python >= 3.13
- `uv` or `pip`
- A Toggl Track API token (found in your Toggl Track **Profile Settings**)

## Setup

Install dependencies:

```bash
uv sync
```

Set your Toggl API token in a `.env` file at the project root (or export it in your shell):

```env
TOGGL_API_TOKEN=your_toggl_api_token_here
```

## Usage

```bash
uv run python toggl-overtime.py --start YYYY-MM-DD [OPTIONS]
```

### Options

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `--start YYYY-MM-DD` | Yes | — | Start date of the period (inclusive) |
| `--end YYYY-MM-DD` | No | Today | End date of the period (inclusive) |
| `--workspace ID` | No | Default workspace | Toggl workspace ID |
| `--weekly-hours HOURS` | No | `35` | Expected working hours per week (Mon–Fri) |
| `--summary` | No | `false` | Only display the summary totals |

## Examples

### Overtime from a start date until today (weekly breakdown + totals)

```bash
uv run python toggl-overtime.py --start 2026-12-01
```

Sample output:

```text
===== OVERTIME REPORT (2026-12-01 to 2026-12-14) =====

Week 49 (2026):
  Worked:   24h 51 minutes
  Expected: 28h 0 minutes
  Overtime: -3h 9 minutes

Week 50 (2026):
  Worked:   41h 37 minutes
  Expected: 35h 0 minutes
  Overtime: +6h 37 minutes

Week 51 (2026):
  Worked:   7h 48 minutes
  Expected: 7h 0 minutes
  Overtime: +0h 48 minutes

===== TOTALS =====
Total worked:   74h 16 minutes
Total expected: 70h 0 minutes
Total overtime: +4h 16 minutes
```

### Summary only for a specific period

```bash
uv run python toggl-overtime.py --start 2026-01-05 --end 2026-01-31 --summary
```

Sample output:

```text
===== OVERTIME REPORT (2026-01-05 to 2026-01-31) =====

Total worked:   145h 15 minutes
Total expected: 140h 0 minutes
Total overtime: +5h 15 minutes
```

### Custom weekly hours and workspace

```bash
uv run python toggl-overtime.py --start 2026-01-01 --end 2026-06-30 --weekly-hours 40 --workspace 1234567
```

## How Overtime Is Calculated

- **Expected hours:** Counted from Monday–Friday weekdays in the requested range at `weekly_hours / 5` per weekday (partial start/end weeks are prorated automatically).
- **Weekend hours:** All hours tracked on Saturdays and Sundays count toward `Worked` with `0` expected hours, so they count directly as overtime.
- **Holidays & time off:** Unlogged days off (vacation, sick leave, public holidays) are still counted as expected weekdays unless logged as time entries in Toggl.
- **Long ranges:** Date ranges longer than 1 year are automatically split into 365-day API requests.
