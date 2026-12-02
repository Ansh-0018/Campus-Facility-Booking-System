
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)
from werkzeug.security import check_password_hash

from database import (
    init_db, get_db, log_action, get_user_by_id
)

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key-before-deployment"

OPERATING_START = "08:00"
OPERATING_END = "20:00"


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        if session.get("role") != "admin":
            flash("Only an administrator can perform this action.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped


def current_user():
    if "user_id" not in session:
        return None
    return get_user_by_id(session["user_id"])


@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    facilities = db.execute("""
        SELECT * FROM facilities
        ORDER BY name
    """).fetchall()

    if session.get("role") == "admin":
        bookings = db.execute("""
            SELECT b.*, u.name AS user_name, f.name AS facility_name
            FROM bookings b
            JOIN users u ON b.user_id = u.id
            JOIN facilities f ON b.facility_id = f.id
            ORDER BY b.created_at DESC
        """).fetchall()
    else:
        bookings = db.execute("""
            SELECT b.*, u.name AS user_name, f.name AS facility_name
            FROM bookings b
            JOIN users u ON b.user_id = u.id
            JOIN facilities f ON b.facility_id = f.id
            WHERE b.user_id = ?
            ORDER BY b.created_at DESC
        """, (session["user_id"],)).fetchall()

    return render_template(
        "index.html",
        facilities=facilities,
        bookings=bookings,
        user=current_user(),
        is_admin=session.get("role") == "admin",
        today=datetime.now().strftime("%Y-%m-%d"),
        operating_start=OPERATING_START,
        operating_end=OPERATING_END
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if (
            user
            and user["is_active"]
            and check_password_hash(user["password_hash"], password)
        ):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]

            log_action(
                user["id"], "LOGIN", "user", user["id"],
                "Successful login"
            )
            return redirect(url_for("index"))

        flash("Invalid login or inactive account.", "error")

    return render_template("index.html", login_page=True)


@app.route("/logout")
@login_required
def logout():
    user_id = session["user_id"]
    log_action(user_id, "LOGOUT", "user", user_id, "User logged out")
    session.clear()
    return redirect(url_for("login"))


@app.route("/book", methods=["POST"])
@login_required
def create_booking():
    db = get_db()
    user = get_user_by_id(session["user_id"])

    if not user or not user["is_active"]:
        session.clear()
        flash("Your account is inactive. Please contact the administrator.", "error")
        return redirect(url_for("login"))

    try:
        facility_id = int(request.form.get("facility_id", "0"))
        participants = int(request.form.get("participants", "0"))
    except ValueError:
        flash("Please select a facility and enter valid participant numbers.", "error")
        return redirect(url_for("index"))

    booking_date = request.form.get("booking_date", "").strip()
    start_time = request.form.get("start_time", "").strip()
    end_time = request.form.get("end_time", "").strip()
    purpose = request.form.get("purpose", "").strip()
    responsible_person = request.form.get("responsible_person", "").strip()
    special_permission = request.form.get("special_permission") == "yes"

    if not all([
        booking_date, start_time, end_time,
        purpose, responsible_person
    ]):
        flash("Please fill in all required fields.", "error")
        return redirect(url_for("index"))

    try:
        date_value = datetime.strptime(booking_date, "%Y-%m-%d").date()
        start_value = datetime.strptime(start_time, "%H:%M").time()
        end_value = datetime.strptime(end_time, "%H:%M").time()
    except ValueError:
        flash("Invalid date or time format.", "error")
        return redirect(url_for("index"))

    if date_value < datetime.now().date():
        flash("Past dates cannot be booked.", "error")
        return redirect(url_for("index"))

    if start_value >= end_value:
        flash("The start time must be earlier than the end time.", "error")
        return redirect(url_for("index"))

    if start_time < OPERATING_START or end_time > OPERATING_END:
        flash(
            f"Bookings must be between {OPERATING_START} and {OPERATING_END}.",
            "error"
        )
        return redirect(url_for("index"))

    if participants < 1:
        flash("At least one participant is required.", "error")
        return redirect(url_for("index"))

    facility = db.execute(
        "SELECT * FROM facilities WHERE id = ?",
        (facility_id,)
    ).fetchone()

    if not facility or not facility["is_active"]:
        flash("This facility is not available for booking.", "error")
        return redirect(url_for("index"))

    if facility["status"] != "Available":
        flash(
            f"This facility is currently {facility['status'].lower()}.",
            "error"
        )
        return redirect(url_for("index"))

    if participants > facility["capacity"]:
        flash(
            f"Participant count exceeds the facility capacity of {facility['capacity']}.",
            "error"
        )
        return redirect(url_for("index"))

    # A special-permission request cannot be submitted without the flag.
    if facility["requires_approval"] and not special_permission:
        flash("This facility requires special permission.", "error")
        return redirect(url_for("index"))

    # Pending and approved bookings both hold the requested time slot.
    conflict = db.execute("""
        SELECT id FROM bookings
        WHERE facility_id = ?
          AND booking_date = ?
          AND status IN ('Pending', 'Approved')
          AND start_time < ?
          AND end_time > ?
    """, (facility_id, booking_date, end_time, start_time)).fetchone()

    if conflict:
        flash("This facility already has a booking during that time.", "error")
        return redirect(url_for("index"))

    status = "Pending" if (
        special_permission or facility["requires_approval"]
    ) else "Approved"

    cursor = db.execute("""
        INSERT INTO bookings (
            user_id, facility_id, booking_date, start_time, end_time,
            purpose, responsible_person, participants, special_permission,
            status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        user["id"], facility_id, booking_date, start_time, end_time,
        purpose, responsible_person, participants,
        int(special_permission), status
    ))

    booking_id = cursor.lastrowid
    log_action(
        user["id"], "CREATE", "booking", booking_id,
        f"Booking created with status {status}"
    )
    db.commit()

    flash(f"Booking submitted successfully. Status: {status}.", "success")
    return redirect(url_for("index"))


@app.route("/booking/<int:booking_id>/approve", methods=["POST"])
@admin_required
def approve_booking(booking_id):
    db = get_db()
    booking = db.execute(
        "SELECT * FROM bookings WHERE id = ?", (booking_id,)
    ).fetchone()

    if not booking or booking["status"] != "Pending":
        flash("This booking does not exist or is not pending.", "error")
        return redirect(url_for("index"))

    facility = db.execute(
        "SELECT * FROM facilities WHERE id = ?",
        (booking["facility_id"],)
    ).fetchone()

    if not facility or not facility["is_active"] or facility["status"] != "Available":
        flash("The facility is currently unavailable.", "error")
        return redirect(url_for("index"))

    conflict = db.execute("""
        SELECT id FROM bookings
        WHERE facility_id = ?
          AND booking_date = ?
          AND id != ?
          AND status = 'Approved'
          AND start_time < ?
          AND end_time > ?
    """, (
        booking["facility_id"], booking["booking_date"], booking_id,
        booking["end_time"], booking["start_time"]
    )).fetchone()

    if conflict:
        flash("Cannot approve: the time slot conflicts with another booking.", "error")
        return redirect(url_for("index"))

    db.execute("""
        UPDATE bookings
        SET status = 'Approved', updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (booking_id,))

    log_action(
        session["user_id"], "APPROVE", "booking", booking_id,
        "Booking approved by administrator"
    )
    db.commit()
    flash("Booking approved.", "success")
    return redirect(url_for("index"))


@app.route("/booking/<int:booking_id>/reject", methods=["POST"])
@admin_required
def reject_booking(booking_id):
    reason = request.form.get("reason", "").strip()
    if not reason:
        flash("A rejection reason is required.", "error")
        return redirect(url_for("index"))

    db = get_db()
    booking = db.execute(
        "SELECT * FROM bookings WHERE id = ?", (booking_id,)
    ).fetchone()

    if not booking or booking["status"] != "Pending":
        flash("Only pending bookings can be rejected.", "error")
        return redirect(url_for("index"))

    db.execute("""
        UPDATE bookings
        SET status = 'Rejected', cancellation_reason = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (reason, booking_id))

    log_action(
        session["user_id"], "REJECT", "booking", booking_id, reason
    )
    db.commit()
    flash("Booking rejected.", "success")
    return redirect(url_for("index"))


@app.route("/booking/<int:booking_id>/cancel", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    reason = request.form.get("reason", "").strip()
    if not reason:
        flash("Please enter a cancellation reason.", "error")
        return redirect(url_for("index"))

    db = get_db()
    booking = db.execute(
        "SELECT * FROM bookings WHERE id = ?", (booking_id,)
    ).fetchone()

    if not booking:
        flash("Booking not found.", "error")
        return redirect(url_for("index"))

    is_admin = session.get("role") == "admin"
    is_owner = booking["user_id"] == session["user_id"]

    if not (is_admin or is_owner):
        flash("You cannot cancel another user's booking.", "error")
        return redirect(url_for("index"))

    if booking["status"] not in ("Pending", "Approved"):
        flash("This booking cannot be cancelled now.", "error")
        return redirect(url_for("index"))

    db.execute("""
        UPDATE bookings
        SET status = 'Cancelled', cancellation_reason = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (reason, booking_id))

    log_action(
        session["user_id"], "CANCEL", "booking", booking_id,
        f"Cancellation reason: {reason}"
    )
    db.commit()
    flash("Booking cancelled. The reason has been recorded.", "success")
    return redirect(url_for("index"))


@app.route("/admin/facility/<int:facility_id>/status", methods=["POST"])
@admin_required
def update_facility_status(facility_id):
    status = request.form.get("status", "").strip()
    valid_statuses = {"Available", "Maintenance", "Allocated", "Retired"}

    if status not in valid_statuses:
        flash("Invalid facility status.", "error")
        return redirect(url_for("index"))

    db = get_db()
    facility = db.execute(
        "SELECT * FROM facilities WHERE id = ?", (facility_id,)
    ).fetchone()

    if not facility:
        flash("Facility not found.", "error")
        return redirect(url_for("index"))

    db.execute(
        "UPDATE facilities SET status = ? WHERE id = ?",
        (status, facility_id)
    )
    log_action(
        session["user_id"], "UPDATE_STATUS", "facility", facility_id,
        f"Status changed to {status}"
    )
    db.commit()
    flash("Facility status updated.", "success")
    return redirect(url_for("index"))


@app.route("/admin/audit")
@admin_required
def audit_history():
    rows = get_db().execute("""
        SELECT a.*, u.username
        FROM audit_log a
        LEFT JOIN users u ON a.actor_user_id = u.id
        ORDER BY a.created_at DESC
        LIMIT 200
    """).fetchall()
    return render_template("index.html", audit_rows=rows, audit_page=True)


with app.app_context():
    init_db()


if __name__ == "__main__":
    app.run(debug=True)
