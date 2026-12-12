import json, os, re, secrets, subprocess, threading, time
from pathlib import Path
from urllib.parse import urlparse
import requests
from flask import Flask, jsonify, redirect, render_template, request, session, url_for, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("APP_SECRET", "")
if len(app.secret_key) < 32:
    raise RuntimeError("APP_SECRET must be at least 32 characters")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
                  PERMANENT_SESSION_LIFETIME=3600)
DATA = Path(os.environ.get("DATA_DIR", "/data"))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / "settings.json"
LOG = DATA / "xmrig.log"
LOCK = threading.Lock()
miner = None

def load():
    if DB.exists():
        try: return json.loads(DB.read_text())
        except Exception: return {}
    return {}

def save(data):
    tmp = DB.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    os.chmod(tmp, 0o600)
    tmp.replace(DB)

def csrf_token():
    if "_csrf" not in session: session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]

@app.before_request
def protect_post():
    if request.method == "POST":
        expected = session.get("_csrf", "")
        supplied = request.form.get("_csrf") or request.headers.get("X-CSRF-Token", "")
        if not expected or not secrets.compare_digest(expected, supplied):
            return jsonify(error="CSRF validation failed"), 400

@app.context_processor
def inject():
    return {"csrf": csrf_token, "logged_in": bool(session.get("admin"))}

def logged_in():
    return bool(session.get("admin"))

def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not logged_in(): return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def miner_status():
    global miner
    with LOCK:
        if miner and miner.poll() is not None: miner = None
        running = miner is not None
    summary = {}
    if running:
        try:
            r = requests.get("http://127.0.0.1:18088/2/summary", timeout=1)
            if r.ok: summary = r.json()
        except Exception: pass
    return running, summary

@app.get("/")
def index():
    if not load().get("password_hash"): return redirect(url_for("setup"))
    if not logged_in(): return redirect(url_for("login"))
    return redirect(url_for("dashboard"))

@app.route("/setup", methods=["GET", "POST"])
def setup():
    data = load()
    if data.get("password_hash"): return redirect(url_for("login"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            flash("管理员账号须为 3–32 位字母、数字或 _ . -")
        elif len(password) < 12:
            flash("密码至少 12 位。")
        else:
            save({"username": username, "password_hash": generate_password_hash(password),
                  "pool": "", "wallet": "", "cpu_hint": 50})
            session.clear()
            session["admin"] = username
            session.permanent = True
            flash("管理员初始化成功。")
            return redirect(url_for("dashboard"))
    return render_template("setup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    data = load()
    if not data.get("password_hash"): return redirect(url_for("setup"))
    if request.method == "POST":
        username, password = request.form.get("username", ""), request.form.get("password", "")
        if secrets.compare_digest(username, data.get("username", "")) and check_password_hash(data["password_hash"], password):
            session.clear()
            session["admin"] = username
            session.permanent = True
            return redirect(url_for("dashboard"))
        time.sleep(1)
        flash("账号或密码错误。")
    return render_template("login.html")

@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))

def validate_pool(value):
    value = value.strip()
    p = urlparse(value)
    if p.scheme not in ("stratum+tcp", "stratum+ssl", "stratum+tcps") or not p.hostname or not p.port:
        raise ValueError("矿池格式须为 stratum+tcp://主机:端口 或 stratum+ssl://主机:端口")
    if p.username or p.password or p.path or p.query or p.fragment:
        raise ValueError("矿池地址只填写协议、主机和端口，不要包含用户名或路径")
    return value

@app.get("/dashboard")
@login_required
def dashboard():
    data = load()
    running, summary = miner_status()
    return render_template("dashboard.html", data=data, running=running, summary=summary)

@app.post("/settings")
@login_required
def settings():
    data = load()
    try:
        pool = validate_pool(request.form.get("pool", ""))
        wallet = request.form.get("wallet", "").strip()
        # Monero primary addresses normally start with 4 or 8 and are 95 chars.
        if not re.fullmatch(r"[48][1-9A-HJ-NP-Za-km-z]{94}", wallet):
            raise ValueError("请输入有效格式的 Monero 主钱包地址（通常为 95 个字符）；不要使用助记词。")
        cpu = int(request.form.get("cpu_hint", "50"))
        if not 10 <= cpu <= 100: raise ValueError("CPU 使用提示须在 10–100 之间")
        running, _ = miner_status()
        if running: raise ValueError("请先停止挖矿，再修改配置。")
        data.update(pool=pool, wallet=wallet, cpu_hint=cpu)
        save(data)
        flash("设置已保存。")
    except Exception as e: flash(str(e))
    return redirect(url_for("dashboard"))

@app.post("/start")
@login_required
def start():
    global miner
    data = load()
    if not data.get("pool") or not data.get("wallet"):
        flash("请先保存矿池和钱包地址。")
        return redirect(url_for("dashboard"))
    with LOCK:
        if miner and miner.poll() is None:
            flash("挖矿进程已经在运行。")
            return redirect(url_for("dashboard"))
        cmd = [os.environ.get("XMRIG_BIN", "/usr/local/bin/xmrig"),
               "-o", data["pool"], "-u", data["wallet"], "-p", "x",
               "-a", "rx/0", "--cpu-max-threads-hint", str(data.get("cpu_hint", 50)),
               "--http-host", "127.0.0.1", "--http-port", "18088",
               "--http-access-token", secrets.token_urlsafe(24),
               "--http-no-restricted"]
        with open(LOG, "a", buffering=1) as log:
            log.write("\\n--- XMRig started by admin ---\\n")
            miner = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
    flash("已发送启动命令；请稍候查看运行状态。")
    return redirect(url_for("dashboard"))

@app.post("/stop")
@login_required
def stop():
    global miner
    with LOCK:
        if miner and miner.poll() is None:
            miner.terminate()
            try: miner.wait(timeout=10)
            except subprocess.TimeoutExpired:
                miner.kill()
            miner = None
    flash("挖矿进程已停止。")
    return redirect(url_for("dashboard"))

@app.get("/api/status")
@login_required
def api_status():
    running, s = miner_status()
    hashrate = s.get("hashrate", {}).get("total", [0])
    total = hashrate[0] if hashrate else 0
    return jsonify(running=running, hashrate=total,
                   accepted=s.get("results", {}).get("shares_good", 0),
                   rejected=s.get("results", {}).get("shares_total", 0) - s.get("results", {}).get("shares_good", 0)
                   if s.get("results") else 0,
                   uptime=s.get("uptime", 0), cpu=s.get("cpu", {}).get("threads", 0))

@app.get("/logs")
@login_required
def logs():
    content = LOG.read_text(errors="replace")[-12000:] if LOG.exists() else "暂无日志"
    return render_template("logs.html", content=content)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
