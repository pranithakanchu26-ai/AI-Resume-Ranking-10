import os, re, json, uuid, sqlite3
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
DB_PATH = BASE_DIR / "resume_platform.db"
ALLOWED_EXTENSIONS = {"pdf", "docx", "txt"}

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change-this-secret-before-deployment")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

# Simple transparent skill matcher. Replace/augment this with an ML model or an
# embedding service when deploying a production-grade ranking system.
SKILLS = [
    "python", "java", "javascript", "typescript", "react", "node.js", "flask",
    "django", "fastapi", "sql", "mysql", "postgresql", "mongodb", "aws",
    "docker", "kubernetes", "git", "html", "css", "machine learning",
    "deep learning", "data analysis", "pandas", "numpy", "tensorflow",
    "pytorch", "communication", "leadership", " problem solving", "c",
    "c++", "linux", "rest api", " cybersecurity", "excel"
]
PLANS = [
    {"id": "starter", "name": "Starter", "price": 0, "description": "Try resume screening with a small candidate pipeline.", "features": ["Up to 10 resumes", "Basic skill matching", "Candidate shortlist"]},
    {"id": "growth", "name": "Growth", "price": 499, "description": "For growing teams hiring regularly.", "features": ["Up to 100 resumes", "Detailed match reports", "Email notifications (AWS SNS-ready)"]},
    {"id": "pro", "name": "Professional", "price": 1499, "description": "For high-volume recruiting teams.", "features": ["Up to 500 resumes", "Priority screening workflow", "AWS integration-ready architecture"]}
]

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS candidates(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            filename TEXT NOT NULL, stored_name TEXT NOT NULL, name TEXT,
            email TEXT, phone TEXT, skills TEXT, score INTEGER,
            matched_skills TEXT, resume_text TEXT, created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            plan_id TEXT NOT NULL, plan_name TEXT NOT NULL, amount INTEGER NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        """)
init_db()

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def extract_text(path):
    ext = path.suffix.lower()
    try:
        if ext == ".txt":
            return path.read_text(encoding="utf-8", errors="ignore")
        if ext == ".pdf":
            from pypdf import PdfReader
            return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
        if ext == ".docx":
            from docx import Document
            return "\n".join(p.text for p in Document(str(path)).paragraphs)
    except Exception as exc:
        raise ValueError(f"Could not read this resume: {exc}")
    return ""

def analyze_resume(text, job_description):
    lower = text.lower()
    detected = sorted({s.strip() for s in SKILLS if s.strip() and s.strip() in lower})
    target = {s.strip().lower() for s in re.split(r"[,;\n]", job_description) if s.strip()}
    if not target:
        target = {"python", "sql", "communication"}
    matched = sorted(target.intersection(set(detected)))
    score = round(100 * len(matched) / max(1, len(target)))
    email = re.search(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text, re.I)
    phone = re.search(r"(?:\+?\d[\d\s().-]{7,}\d)", text)
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    candidate_name = lines[0][:100] if lines else "Candidate"
    return candidate_name, email.group(0) if email else "", phone.group(0) if phone else "", detected, matched, score

def notify_new_candidate(user_email, candidate_name, score):
    """Optional AWS SNS hook. Configure AWS_REGION and SNS_TOPIC_ARN to enable."""
    topic = os.environ.get("SNS_TOPIC_ARN")
    if not topic:
        return
    try:
        import boto3
        boto3.client("sns", region_name=os.environ.get("AWS_REGION", "ap-south-1")).publish(
            TopicArn=topic,
            Subject="New resume screened",
            Message=f"{candidate_name} was screened with a {score}% skill match."
        )
    except Exception as exc:
        app.logger.warning("SNS notification skipped: %s", exc)

@app.route("/")
def index():
    return redirect(url_for("dashboard") if session.get("user_id") else url_for("login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Enter your name, a valid email, and a password with at least 8 characters.", "danger")
        else:
            try:
                with db() as con:
                    con.execute("INSERT INTO users(name,email,password_hash,created_at) VALUES(?,?,?,?)",
                                (name, email, generate_password_hash(password), datetime.utcnow().isoformat()))
                flash("Account created. Please log in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("An account with that email already exists.", "danger")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["user_email"] = user["email"]
            return redirect(url_for("dashboard"))
        flash("Incorrect email or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    with db() as con:
        candidates = con.execute("SELECT * FROM candidates WHERE user_id=? ORDER BY score DESC, id DESC",
                                 (session["user_id"],)).fetchall()
    return render_template("dashboard.html", candidates=candidates, total=len(candidates),
                           average=round(sum(c["score"] for c in candidates)/len(candidates)) if candidates else 0)

@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload_resume():
    if request.method == "POST":
        file = request.files.get("resume")
        job_description = request.form.get("job_description", "")
        if not file or not file.filename:
            flash("Choose a resume file first.", "danger")
        elif not allowed_file(file.filename):
            flash("Only PDF, DOCX, and TXT files are supported.", "danger")
        else:
            original = secure_filename(file.filename)
            stored = f"{uuid.uuid4().hex}_{original}"
            path = UPLOAD_DIR / stored
            file.save(path)
            try:
                resume_text = extract_text(path)
                if not resume_text.strip():
                    raise ValueError("No readable text found. Try a text-based PDF or DOCX file.")
                name, email, phone, skills, matched, score = analyze_resume(resume_text, job_description)
                with db() as con:
                    con.execute("""INSERT INTO candidates(user_id,filename,stored_name,name,email,phone,skills,score,matched_skills,resume_text,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (session["user_id"], original, stored, name, email, phone, json.dumps(skills),
                     score, json.dumps(matched), resume_text[:50000], datetime.utcnow().isoformat()))
                notify_new_candidate(session.get("user_email"), name, score)
                flash(f"Resume screened successfully — {score}% match.", "success")
                return redirect(url_for("dashboard"))
            except Exception as exc:
                path.unlink(missing_ok=True)
                flash(str(exc), "danger")
    return render_template("upload.html")

@app.route("/candidate/<int:candidate_id>")
@login_required
def candidate_detail(candidate_id):
    with db() as con:
        candidate = con.execute("SELECT * FROM candidates WHERE id=? AND user_id=?",
                                (candidate_id, session["user_id"])).fetchone()
    if not candidate:
        flash("Candidate not found.", "danger")
        return redirect(url_for("dashboard"))
    return render_template("candidate.html", c=candidate,
                           skills=json.loads(candidate["skills"] or "[]"),
                           matched=json.loads(candidate["matched_skills"] or "[]"))

@app.route("/candidate/<int:candidate_id>/delete", methods=["POST"])
@login_required
def delete_candidate(candidate_id):
    with db() as con:
        c = con.execute("SELECT stored_name FROM candidates WHERE id=? AND user_id=?",
                        (candidate_id, session["user_id"])).fetchone()
        if c:
            con.execute("DELETE FROM candidates WHERE id=? AND user_id=?", (candidate_id, session["user_id"]))
            (UPLOAD_DIR / c["stored_name"]).unlink(missing_ok=True)
    flash("Candidate removed.", "success")
    return redirect(url_for("dashboard"))

# Recruiter plans are presented as the requested product listing; checkout creates
# a local demo order. No real payment is collected.
@app.route("/products")
@login_required
def products():
    return render_template("products.html", plans=PLANS)

@app.route("/cart", methods=["GET", "POST"])
@login_required
def cart():
    if request.method == "POST":
        plan_id = request.form.get("plan_id")
        if plan_id not in [p["id"] for p in PLANS]:
            flash("Please select a valid plan.", "danger")
        else:
            session["cart_plan"] = plan_id
            flash("Plan added to your cart.", "success")
            return redirect(url_for("cart"))
    plan = next((p for p in PLANS if p["id"] == session.get("cart_plan")), None)
    return render_template("cart.html", plan=plan)

@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    plan = next((p for p in PLANS if p["id"] == session.get("cart_plan")), None)
    if not plan:
        flash("Your cart is empty. Choose a plan first.", "warning")
        return redirect(url_for("products"))
    if request.method == "POST":
        with db() as con:
            cur = con.execute("INSERT INTO orders(user_id,plan_id,plan_name,amount,status,created_at) VALUES(?,?,?,?,?,?)",
                              (session["user_id"], plan["id"], plan["name"], plan["price"], "Demo order placed",
                               datetime.utcnow().isoformat()))
            order_id = cur.lastrowid
        session.pop("cart_plan", None)
        return redirect(url_for("order_detail", order_id=order_id))
    return render_template("checkout.html", plan=plan)

@app.route("/orders")
@login_required
def orders():
    with db() as con:
        rows = con.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    return render_template("orders.html", orders=rows)

@app.route("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    with db() as con:
        order = con.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, session["user_id"])).fetchone()
    if not order:
        flash("Order not found.", "danger")
        return redirect(url_for("orders"))
    return render_template("order_detail.html", order=order)

@app.errorhandler(413)
def too_large(_):
    flash("File is too large. Maximum upload size is 10 MB.", "danger")
    return redirect(url_for("upload_resume"))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=os.environ.get("FLASK_DEBUG") == "1")
