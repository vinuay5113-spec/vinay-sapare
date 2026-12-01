"""CareDesk - a small Hospital Management System (Flask + SQLite)."""
import os
import sqlite3
from datetime import date, timedelta
from functools import wraps

from flask import (Flask, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "hospital.db")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, password TEXT);
CREATE TABLE IF NOT EXISTS patients(id INTEGER PRIMARY KEY, name TEXT NOT NULL, age INTEGER,
  gender TEXT, phone TEXT, blood_group TEXT, address TEXT, registered_on TEXT);
CREATE TABLE IF NOT EXISTS doctors(id INTEGER PRIMARY KEY, name TEXT NOT NULL, specialty TEXT,
  phone TEXT, available_days TEXT);
CREATE TABLE IF NOT EXISTS appointments(id INTEGER PRIMARY KEY,
  patient_id INTEGER REFERENCES patients(id) ON DELETE CASCADE,
  doctor_id INTEGER REFERENCES doctors(id) ON DELETE CASCADE,
  day TEXT, time TEXT, reason TEXT, status TEXT DEFAULT 'Scheduled');
CREATE TABLE IF NOT EXISTS bills(id INTEGER PRIMARY KEY,
  patient_id INTEGER REFERENCES patients(id) ON DELETE CASCADE,
  description TEXT, amount REAL, status TEXT DEFAULT 'Unpaid', issued_on TEXT);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    db = g.pop("db", None)
    if db:
        db.close()


def init_db():
    """Create tables and, on first run, add a demo admin plus sample data."""
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    if not db.execute("SELECT 1 FROM users").fetchone():
        t = date.today()
        d = lambda n: (t + timedelta(days=n)).isoformat()
        db.execute("INSERT INTO users(username,password) VALUES(?,?)",
                   ("admin", generate_password_hash("admin123")))
        db.executemany("INSERT INTO patients(name,age,gender,phone,blood_group,address,registered_on) VALUES(?,?,?,?,?,?,?)", [
            ("Aarav Sharma", 34, "Male", "555-0101", "B+", "12 Lake Road", d(-30)),
            ("Meera Iyer", 52, "Female", "555-0102", "O+", "48 Hill Street", d(-21)),
            ("Daniel Brooks", 41, "Male", "555-0103", "A-", "7 Cedar Lane", d(-14)),
            ("Fatima Khan", 29, "Female", "555-0104", "AB+", "90 Mill Avenue", d(-10)),
            ("Lucas Moreno", 67, "Male", "555-0105", "O-", "3 Harbor View", d(-8)),
            ("Priya Nair", 8, "Female", "555-0106", "A+", "21 Garden Close", d(-5)),
            ("Tom Becker", 45, "Male", "555-0107", "B-", "56 Elm Court", d(-3)),
            ("Sofia Rossi", 38, "Female", "555-0108", "O+", "14 Station Road", d(-1)),
        ])
        db.executemany("INSERT INTO doctors(name,specialty,phone,available_days) VALUES(?,?,?,?)", [
            ("Dr. Ananya Rao", "Cardiology", "555-0201", "Mon, Wed, Fri"),
            ("Dr. James Whitfield", "Orthopedics", "555-0202", "Tue, Thu"),
            ("Dr. Leila Haddad", "Pediatrics", "555-0203", "Mon to Thu"),
            ("Dr. Marcus Chen", "General Medicine", "555-0204", "Mon to Sat"),
            ("Dr. Elena Petrova", "Dermatology", "555-0205", "Wed, Fri"),
        ])
        db.executemany("INSERT INTO appointments(patient_id,doctor_id,day,time,reason,status) VALUES(?,?,?,?,?,?)", [
            (1, 1, d(0), "09:30", "Chest pain follow-up", "Scheduled"),
            (2, 4, d(0), "10:15", "Routine check-up", "Scheduled"),
            (6, 3, d(0), "11:00", "Fever and cough", "Completed"),
            (3, 2, d(1), "14:00", "Knee pain", "Scheduled"),
            (4, 5, d(1), "15:30", "Skin rash", "Scheduled"),
            (5, 1, d(2), "09:00", "ECG review", "Scheduled"),
            (7, 4, d(-2), "12:00", "Blood pressure check", "Completed"),
            (8, 5, d(-1), "16:00", "Allergy consultation", "Cancelled"),
        ])
        db.executemany("INSERT INTO bills(patient_id,description,amount,status,issued_on) VALUES(?,?,?,?,?)", [
            (1, "Cardiology consultation", 150.0, "Unpaid", d(0)),
            (6, "Pediatric consultation", 80.0, "Paid", d(0)),
            (7, "General check-up", 60.0, "Paid", d(-2)),
            (3, "X-ray, left knee", 120.0, "Unpaid", d(-3)),
            (5, "ECG and blood panel", 210.0, "Unpaid", d(-4)),
            (2, "Annual health screening", 340.0, "Paid", d(-9)),
        ])
    db.commit()
    db.close()


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if "user" not in session:
            return redirect(url_for("login"))
        return view(*a, **kw)
    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        row = get_db().execute("SELECT * FROM users WHERE username=?",
                               (request.form["username"].strip(),)).fetchone()
        if row and check_password_hash(row["password"], request.form["password"]):
            session["user"] = row["username"]
            return redirect(url_for("dashboard"))
        flash("Wrong username or password. Try again.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    db, today = get_db(), date.today().isoformat()
    one = lambda q, *a: db.execute(q, a).fetchone()[0]
    stats = {
        "patients": one("SELECT COUNT(*) FROM patients"),
        "doctors": one("SELECT COUNT(*) FROM doctors"),
        "today": one("SELECT COUNT(*) FROM appointments WHERE day=? AND status!='Cancelled'", today),
        "unpaid": one("SELECT COALESCE(SUM(amount),0) FROM bills WHERE status='Unpaid'"),
    }
    upcoming = db.execute("""SELECT a.*, p.name patient, d.name doctor FROM appointments a
        JOIN patients p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id
        WHERE a.day>=? AND a.status='Scheduled' ORDER BY a.day, a.time LIMIT 6""", (today,)).fetchall()
    recent = db.execute("SELECT * FROM patients ORDER BY id DESC LIMIT 5").fetchall()
    by_status = {r[0]: r[1] for r in db.execute("SELECT status, COUNT(*) FROM appointments GROUP BY status")}
    return render_template("dashboard.html", stats=stats, upcoming=upcoming,
                           recent=recent, by_status=by_status, today=today)


@app.route("/patients", methods=["GET", "POST"])
@login_required
def patients():
    db = get_db()
    if request.method == "POST":
        f = request.form
        db.execute("INSERT INTO patients(name,age,gender,phone,blood_group,address,registered_on) VALUES(?,?,?,?,?,?,?)",
                   (f["name"], f["age"], f["gender"], f["phone"], f["blood_group"], f["address"], date.today().isoformat()))
        db.commit()
        flash(f"Patient {f['name']} registered.", "ok")
        return redirect(url_for("patients"))
    q = request.args.get("q", "").strip()
    rows = db.execute("SELECT * FROM patients WHERE name LIKE ? OR phone LIKE ? ORDER BY id DESC",
                      (f"%{q}%", f"%{q}%")).fetchall()
    return render_template("patients.html", rows=rows, q=q)


@app.route("/doctors", methods=["GET", "POST"])
@login_required
def doctors():
    db = get_db()
    if request.method == "POST":
        f = request.form
        db.execute("INSERT INTO doctors(name,specialty,phone,available_days) VALUES(?,?,?,?)",
                   (f["name"], f["specialty"], f["phone"], f["available_days"]))
        db.commit()
        flash(f"{f['name']} added to the doctors list.", "ok")
        return redirect(url_for("doctors"))
    return render_template("doctors.html", rows=db.execute("SELECT * FROM doctors ORDER BY name").fetchall())


@app.route("/appointments", methods=["GET", "POST"])
@login_required
def appointments():
    db = get_db()
    if request.method == "POST":
        f = request.form
        db.execute("INSERT INTO appointments(patient_id,doctor_id,day,time,reason) VALUES(?,?,?,?,?)",
                   (f["patient_id"], f["doctor_id"], f["day"], f["time"], f["reason"]))
        db.commit()
        flash("Appointment booked.", "ok")
        return redirect(url_for("appointments"))
    rows = db.execute("""SELECT a.*, p.name patient, d.name doctor, d.specialty FROM appointments a
        JOIN patients p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id
        ORDER BY a.day DESC, a.time""").fetchall()
    return render_template("appointments.html", rows=rows, today=date.today().isoformat(),
                           patients=db.execute("SELECT id,name FROM patients ORDER BY name").fetchall(),
                           doctors=db.execute("SELECT id,name,specialty FROM doctors ORDER BY name").fetchall())


@app.post("/appointments/<int:id>/status")
@login_required
def appointment_status(id):
    status = request.form["status"]
    if status in ("Scheduled", "Completed", "Cancelled"):
        get_db().execute("UPDATE appointments SET status=? WHERE id=?", (status, id))
        get_db().commit()
    return redirect(url_for("appointments"))


@app.route("/billing", methods=["GET", "POST"])
@login_required
def billing():
    db = get_db()
    if request.method == "POST":
        f = request.form
        db.execute("INSERT INTO bills(patient_id,description,amount,issued_on) VALUES(?,?,?,?)",
                   (f["patient_id"], f["description"], f["amount"], date.today().isoformat()))
        db.commit()
        flash("Invoice created.", "ok")
        return redirect(url_for("billing"))
    rows = db.execute("""SELECT b.*, p.name patient FROM bills b JOIN patients p ON p.id=b.patient_id
                         ORDER BY b.id DESC""").fetchall()
    totals = db.execute("SELECT COALESCE(SUM(CASE WHEN status='Paid' THEN amount END),0) paid, "
                        "COALESCE(SUM(CASE WHEN status='Unpaid' THEN amount END),0) unpaid FROM bills").fetchone()
    return render_template("billing.html", rows=rows, totals=totals,
                           patients=db.execute("SELECT id,name FROM patients ORDER BY name").fetchall())


@app.post("/billing/<int:id>/pay")
@login_required
def pay_bill(id):
    get_db().execute("UPDATE bills SET status='Paid' WHERE id=?", (id,))
    get_db().commit()
    flash("Invoice marked as paid.", "ok")
    return redirect(url_for("billing"))


@app.post("/delete/<table>/<int:id>")
@login_required
def delete(table, id):
    if table not in ("patients", "doctors", "appointments", "bills"):  # whitelist
        return "Not found", 404
    get_db().execute(f"DELETE FROM {table} WHERE id=?", (id,))
    get_db().commit()
    flash("Record deleted.", "ok")
    return redirect(request.referrer or url_for("dashboard"))


init_db()

if __name__ == "__main__":
    app.run(debug=True)
