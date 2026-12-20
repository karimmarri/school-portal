import os
import sqlite3
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
_raw_admin_pw = os.environ.get("ADMIN_PASSWORD", "change-me-now")
ADMIN_PASSWORD_HASH = generate_password_hash(_raw_admin_pw)

DB_PATH = Path(os.environ.get("DB_PATH", Path(__file__).with_name("school.db")))


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                class_grade TEXT NOT NULL,
                guardian_phone TEXT NOT NULL,
                fee_status TEXT NOT NULL DEFAULT 'Pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS fees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'Unpaid',
                paid_date TEXT,
                FOREIGN KEY (student_id) REFERENCES students (id)
            )
        """)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                exam_name TEXT NOT NULL,
                subject TEXT NOT NULL,
                marks_obtained REAL NOT NULL,
                total_marks REAL NOT NULL,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES students (id)
            )
            """
        )

@app.route("/", methods=["GET", "POST"])
def admit():
    if not session.get("is_admin"):
        return redirect(url_for("login"))
    if request.method == "POST":
        full_name = request.form["full_name"].strip()
        class_grade = request.form["class_grade"].strip()
        guardian_phone = request.form["guardian_phone"].strip()
        if full_name and class_grade and guardian_phone:
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO students (full_name, class_grade, guardian_phone) VALUES (?, ?, ?)",
                    (full_name, class_grade, guardian_phone),
                )
            return redirect(url_for("students"))
    return render_template("admit.html")


@app.route("/students")
def students():
    if not session.get("is_admin"):
        return redirect(url_for("login"))
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM students ORDER BY id DESC"
        ).fetchall()
    return render_template("students.html", students=rows)
@app.route("/fees", methods=["GET", "POST"])
def fees():
    if not session.get("is_admin"):
        return redirect(url_for("login"))
    with get_db() as conn:
        if request.method == "POST":
            student_id = request.form["student_id"].strip()
            amount = request.form["amount"].strip()
            status = request.form.get("status", "Unpaid").strip() or "Unpaid"
            paid_date = request.form.get("paid_date", "").strip() or None
            conn.execute(
                "INSERT INTO fees (student_id, amount, status, paid_date) VALUES (?, ?, ?, ?)",
                (student_id, amount, status, paid_date),
            )
            return redirect(url_for("fees"))

        students = conn.execute(
            "SELECT id, full_name, class_grade FROM students ORDER BY full_name ASC"
        ).fetchall()

        fee_records = conn.execute(
            """
            SELECT f.id, s.full_name, s.class_grade, f.amount, f.status, f.paid_date
            FROM fees f
            JOIN students s ON f.student_id = s.id
            ORDER BY f.id DESC
            """
        ).fetchall()

        fee_summary = conn.execute(
            """
            SELECT
                s.id,
                s.full_name,
                s.class_grade,
                COALESCE(SUM(f.amount), 0) AS total_billed,
                COALESCE(SUM(CASE WHEN f.status = 'Paid' THEN f.amount ELSE 0 END), 0) AS total_paid,
                COALESCE(SUM(CASE WHEN f.status != 'Paid' THEN f.amount ELSE 0 END), 0) AS total_due
            FROM students s
            LEFT JOIN fees f ON f.student_id = s.id
            GROUP BY s.id, s.full_name, s.class_grade
            ORDER BY s.full_name ASC
            """
        ).fetchall()

    return render_template(
        "fees.html",
        students=students,
        fee_records=fee_records,
        fee_summary=fee_summary,
    )
@app.route("/results", methods=["GET", "POST"])
def results():
    with get_db() as conn:
        if request.method == "POST":
            if not session.get("is_admin"):
                return redirect(url_for("login", next=request.path))
            student_id = request.form["student_id"].strip()
            exam_name = request.form["exam_name"].strip()
            subject = request.form["subject"].strip()
            marks_obtained = float(request.form["marks_obtained"])
            total_marks = float(request.form["total_marks"])
            conn.execute(
                """
                INSERT INTO results (student_id, exam_name, subject, marks_obtained, total_marks)
                VALUES (?, ?, ?, ?, ?)
                """,
                (student_id, exam_name, subject, marks_obtained, total_marks),
            )
            return redirect(url_for("results"))

        students = conn.execute(
            "SELECT id, full_name, class_grade FROM students ORDER BY full_name ASC"
        ).fetchall()
        result_rows = conn.execute(
            """
            SELECT r.id, s.full_name, s.class_grade, r.exam_name, r.subject,
                   r.marks_obtained, r.total_marks, r.updated_at
            FROM results r
            JOIN students s ON r.student_id = s.id
            ORDER BY r.id DESC
            """
        ).fetchall()

    return render_template(
        "results.html",
        students=students,
        result_rows=result_rows,
        is_admin=bool(session.get("is_admin")),
    )
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin_user = os.environ.get("ADMIN_USERNAME", "admin")
        admin_hash = os.environ.get("ADMIN_PASSWORD_HASH", "")

        valid_user = username == admin_user
        valid_pass = check_password_hash(admin_hash, password) if admin_hash else False

        if valid_user and valid_pass:
            session["is_admin"] = True
            return redirect(url_for("results"))
        error = "Invalid username or password."

    return render_template("login.html", error=error)
@app.route("/logout")
def logout():
    session.pop("is_admin", None)
    return redirect(url_for("results"))
if __name__ == "__main__":
    init_db()
    app.run(debug=True)