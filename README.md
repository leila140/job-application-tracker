# Job Application Tracker

A small Flask + SQLite web app to track job applications (Bewerbungs-Tracker):
add applications, follow their status, search/filter, get follow-up reminders,
keep contact + follow-up history, and export to CSV.

## Features

- Track applications with company, position, city, link, applied date, status,
  contact name/email and notes.
- Statuses: `planned`, `sent`, `interview`, `rejected`, `offer`.
- Dashboard with counts per status.
- Search by company/position, filter by status and date range.
- Sortable columns, pagination and a "days since applied" column.
- Follow-up reminders for `sent` applications older than a configurable window
  (default 14 days), with a "mark followed up" action that resets the timer.
- Per-application follow-up history.
- Export the current filtered list to CSV (UTF-8, Excel-friendly).

## Requirements

- Python 3.10+
- Flask

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run

```powershell
python app.py
```

Open http://127.0.0.1:5000

The SQLite database (`tracker.db`) is created automatically on first run and is
seeded with a few sample applications.

## Configuration

- `SECRET_KEY` — Flask session secret. Set it in the environment for anything
  beyond local use:

  ```powershell
  $env:SECRET_KEY = "a-long-random-value"
  ```

- Follow-up window — editable from the dashboard (stored in the database,
  default 14 days). No restart required.

## Project layout

```
app.py            Flask app and routes
db.py             SQLite connection, schema init, migrations, settings
schema.sql        Table definitions
templates/        Jinja templates (base, dashboard, applications, form)
static/style.css  Styling
```

## CSV export

Use the **Export CSV** button on the Applications page. The export respects the
active search/filter parameters. Columns: ID, Company, Position, City, Link,
Applied Date, Status, Contact Name, Contact Email, Notes, Created At, Updated At.

## License

Released under the [MIT License](LICENSE).
