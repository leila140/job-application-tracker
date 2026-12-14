import csv
import datetime
import io
import os

from flask import (
    Flask,
    abort,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

import db
from db import STATUSES, get_db

PER_PAGE = 10
SORTABLE_COLUMNS = {"company", "position", "city", "applied_date", "status"}
DEFAULT_SORT = "applied_date"
DEFAULT_DIR = "desc"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")
db.init_app(app)


def _as_dict(row):
    return {k: row[k] for k in row.keys()} if row is not None else None


def _as_dicts(rows):
    return [{k: r[k] for k in r.keys()} for r in rows]


def _safe_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _days_ago(value):
    if not value:
        return None
    try:
        parsed = datetime.date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None
    return (datetime.date.today() - parsed).days


def _form_data(form):
    return {
        "company": form.get("company", "").strip(),
        "position": form.get("position", "").strip(),
        "city": form.get("city", "").strip(),
        "link": form.get("link", "").strip(),
        "applied_date": form.get("applied_date", "").strip(),
        "status": form.get("status", "planned").strip(),
        "contact_name": form.get("contact_name", "").strip(),
        "contact_email": form.get("contact_email", "").strip(),
        "notes": form.get("notes", "").strip(),
    }


def _validate(data):
    errors = []
    if not data["company"]:
        errors.append("Company is required.")
    if not data["position"]:
        errors.append("Position is required.")
    if data["status"] not in STATUSES:
        errors.append("Invalid status.")
    try:
        datetime.date.fromisoformat(data["applied_date"])
    except (ValueError, TypeError):
        errors.append("A valid applied date is required.")
    return errors


def _build_filters(args):
    q = (args.get("q") or "").strip()
    status = (args.get("status") or "").strip()
    date_from = (args.get("date_from") or "").strip()
    date_to = (args.get("date_to") or "").strip()

    where, params = [], []
    if q:
        where.append("(company LIKE ? OR position LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if status in STATUSES:
        where.append("status = ?")
        params.append(status)
    if date_from:
        where.append("applied_date >= ?")
        params.append(date_from)
    if date_to:
        where.append("applied_date <= ?")
        params.append(date_to)

    return q, status, date_from, date_to, where, params


def _filtered_sql(where):
    sql = "SELECT * FROM applications"
    if where:
        sql += " WHERE " + " AND ".join(where)
    return sql


@app.template_global()
def sort_url(column):
    args = request.args.to_dict()
    current = args.get("sort", DEFAULT_SORT)
    direction = args.get("dir", DEFAULT_DIR).lower()
    new_dir = "asc" if not (current == column and direction == "asc") else "desc"
    args["sort"] = column
    args["dir"] = new_dir
    args.pop("page", None)
    return url_for("applications", **args)


@app.template_global()
def page_url(page):
    args = request.args.to_dict()
    args["page"] = page
    return url_for("applications", **args)


@app.template_global()
def export_url():
    args = request.args.to_dict()
    args.pop("page", None)
    return url_for("export_csv", **args)


@app.route("/")
def dashboard():
    database = get_db()
    totals = {s: 0 for s in STATUSES}
    for row in database.execute(
        "SELECT status, COUNT(*) AS c FROM applications GROUP BY status"
    ):
        if row["status"] in totals:
            totals[row["status"]] = row["c"]
    total_all = sum(totals.values())

    window = db.get_followup_days(database)

    sent = database.execute(
        """SELECT a.*,
                  (SELECT MAX(f.created_at) FROM followups f
                   WHERE f.application_id = a.id) AS last_followup
           FROM applications a
           WHERE a.status = 'sent'"""
    ).fetchall()

    reminders = []
    for row in sent:
        reference = row["last_followup"] or row["applied_date"]
        days = _days_ago(reference)
        if days is not None and days > window:
            item = _as_dict(row)
            item["days_waiting"] = days
            reminders.append(item)
    reminders.sort(key=lambda r: r["days_waiting"], reverse=True)

    return render_template(
        "dashboard.html",
        totals=totals,
        total_all=total_all,
        reminders=reminders,
        statuses=STATUSES,
        followup_days=window,
    )


@app.route("/applications")
def applications():
    args = request.args
    q, status, date_from, date_to, where, params = _build_filters(args)

    sort = args.get("sort", DEFAULT_SORT)
    if sort not in SORTABLE_COLUMNS:
        sort = DEFAULT_SORT
    direction = args.get("dir", DEFAULT_DIR).lower()
    if direction not in ("asc", "desc"):
        direction = DEFAULT_DIR

    page = max(1, _safe_int(args.get("page"), 1))

    base = _filtered_sql(where)
    database = get_db()
    total = database.execute(f"SELECT COUNT(*) FROM ({base})", params).fetchone()[0]
    total_pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page = min(page, total_pages)
    offset = (page - 1) * PER_PAGE

    rows = database.execute(
        f"{base} ORDER BY {sort} {direction.upper()}, id DESC LIMIT ? OFFSET ?",
        params + [PER_PAGE, offset],
    ).fetchall()
    rows = _as_dicts(rows)
    for row in rows:
        row["days_since"] = _days_ago(row["applied_date"])

    return render_template(
        "applications.html",
        applications=rows,
        statuses=STATUSES,
        q=q,
        status=status,
        date_from=date_from,
        date_to=date_to,
        sort=sort,
        direction=direction,
        page=page,
        total_pages=total_pages,
        total=total,
        per_page=PER_PAGE,
    )


@app.route("/applications/add", methods=["GET", "POST"])
def add_application():
    if request.method == "POST":
        data = _form_data(request.form)
        errors = _validate(data)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "form.html", application=data, statuses=STATUSES, mode="add",
                followups=[],
            )
        database = get_db()
        database.execute(
            """INSERT INTO applications
                   (company, position, city, link, applied_date, status,
                    contact_name, contact_email, notes)
               VALUES (:company, :position, :city, :link, :applied_date, :status,
                       :contact_name, :contact_email, :notes)""",
            data,
        )
        database.commit()
        flash("Application added.", "success")
        return redirect(url_for("applications"))

    blank = {"status": "planned", "applied_date": datetime.date.today().isoformat()}
    return render_template(
        "form.html", application=blank, statuses=STATUSES, mode="add", followups=[]
    )


@app.route("/applications/<int:app_id>/edit", methods=["GET", "POST"])
def edit_application(app_id):
    database = get_db()
    row = database.execute(
        "SELECT * FROM applications WHERE id = ?", (app_id,)
    ).fetchone()
    if row is None:
        abort(404)

    followups = _as_dicts(
        database.execute(
            "SELECT * FROM followups WHERE application_id = ? ORDER BY created_at DESC, id DESC",
            (app_id,),
        ).fetchall()
    )

    if request.method == "POST":
        data = _form_data(request.form)
        errors = _validate(data)
        if errors:
            for e in errors:
                flash(e, "error")
            data["id"] = app_id
            return render_template(
                "form.html", application=data, statuses=STATUSES, mode="edit",
                followups=followups,
            )
        data["id"] = app_id
        database.execute(
            """UPDATE applications
               SET company = :company, position = :position, city = :city,
                   link = :link, applied_date = :applied_date, status = :status,
                   contact_name = :contact_name, contact_email = :contact_email,
                   notes = :notes, updated_at = datetime('now')
               WHERE id = :id""",
            data,
        )
        database.commit()
        flash("Application updated.", "success")
        return redirect(url_for("edit_application", app_id=app_id))

    return render_template(
        "form.html", application=_as_dict(row), statuses=STATUSES, mode="edit",
        followups=followups,
    )


@app.route("/applications/<int:app_id>/delete", methods=["POST"])
def delete_application(app_id):
    database = get_db()
    database.execute("DELETE FROM applications WHERE id = ?", (app_id,))
    database.commit()
    flash("Application deleted.", "success")
    return redirect(url_for("applications"))


@app.route("/applications/<int:app_id>/status", methods=["POST"])
def update_status(app_id):
    new_status = request.form.get("status", "")
    if new_status not in STATUSES:
        flash("Invalid status.", "error")
        return redirect(request.referrer or url_for("applications"))

    database = get_db()
    database.execute(
        "UPDATE applications SET status = ?, updated_at = datetime('now') WHERE id = ?",
        (new_status, app_id),
    )
    database.commit()
    flash("Status updated.", "success")
    return redirect(request.referrer or url_for("applications"))


@app.route("/applications/<int:app_id>/followup", methods=["POST"])
def add_followup(app_id):
    database = get_db()
    row = database.execute(
        "SELECT id FROM applications WHERE id = ?", (app_id,)
    ).fetchone()
    if row is None:
        abort(404)

    note = request.form.get("note", "").strip()
    database.execute(
        "INSERT INTO followups (application_id, note) VALUES (?, ?)",
        (app_id, note),
    )
    database.commit()
    flash("Follow-up recorded.", "success")
    return redirect(request.referrer or url_for("edit_application", app_id=app_id))


@app.route("/settings/followup", methods=["POST"])
def update_followup_setting():
    raw = request.form.get("followup_days", "").strip()
    try:
        value = int(raw)
        if value <= 0:
            raise ValueError
    except (ValueError, TypeError):
        flash("Follow-up window must be a positive whole number of days.", "error")
        return redirect(url_for("dashboard"))

    db.set_setting(get_db(), "followup_days", value)
    flash(f"Follow-up window set to {value} days.", "success")
    return redirect(url_for("dashboard"))


@app.route("/export")
def export_csv():
    q, status, date_from, date_to, where, params = _build_filters(request.args)
    rows = _as_dicts(
        get_db()
        .execute(
            _filtered_sql(where) + " ORDER BY applied_date DESC, id DESC", params
        )
        .fetchall()
    )

    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(
        ["ID", "Company", "Position", "City", "Link", "Applied Date", "Status",
         "Contact Name", "Contact Email", "Notes", "Created At", "Updated At"]
    )
    for r in rows:
        writer.writerow(
            [r["id"], r["company"], r["position"], r["city"], r["link"],
             r["applied_date"], r["status"], r["contact_name"], r["contact_email"],
             r["notes"], r["created_at"], r["updated_at"]]
        )

    response = make_response(output.getvalue())
    response.headers["Content-Disposition"] = "attachment; filename=applications.csv"
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    return response


if __name__ == "__main__":
    app.run(debug=True)
