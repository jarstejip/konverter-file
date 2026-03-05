import os
import uuid
import hashlib
import logging
import time
import threading
from datetime import datetime, timedelta
from functools import wraps

# Muat .env jika ada (opsional, tidak wajib saat deploy di platform)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv tidak wajib dipasang
from flask import (
    Flask, render_template, request, jsonify,
    send_file, abort, session
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.utils import secure_filename
from werkzeug.middleware.proxy_fix import ProxyFix

# ──────────────────────────── CONFIG ──────────────────────────────
BASE_DIR        = os.path.dirname(os.path.abspath(__file__))

# Vercel serverless: filesystem read-only kecuali /tmp
# Windows dev: pakai static/ lokal
IS_VERCEL = os.environ.get("VERCEL") == "1"
if IS_VERCEL:
    UPLOAD_FOLDER    = "/tmp/konverterx_uploads"
    CONVERTED_FOLDER = "/tmp/konverterx_converted"
else:
    UPLOAD_FOLDER    = os.path.join(BASE_DIR, "static", "uploads")
    CONVERTED_FOLDER = os.path.join(BASE_DIR, "static", "converted")

ALLOWED_EXTENSIONS = {"pdf", "docx"}
MAX_FILE_SIZE   = 20 * 1024 * 1024   # 20 MB
FILE_TTL        = 15 * 60            # 15 minutes in seconds

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(CONVERTED_FOLDER, exist_ok=True)

# ──────────────────────────── APP SETUP ───────────────────────────
app = Flask(__name__)
# SECRET_KEY dari env var — stabil antar restart, wajib di production
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(32)
app.wsgi_app   = ProxyFix(app.wsgi_app, x_for=1)

# Security headers
@app.after_request
def set_security_headers(resp):
    resp.headers["X-Content-Type-Options"]  = "nosniff"
    resp.headers["X-Frame-Options"]         = "DENY"
    resp.headers["X-XSS-Protection"]        = "1; mode=block"
    resp.headers["Referrer-Policy"]         = "strict-origin-when-cross-origin"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "script-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:;"
    )
    return resp

# Rate limiter
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per day", "50 per hour"],
    storage_uri="memory://"
)

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, "app.log")),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ──────────────────────────── HELPERS ─────────────────────────────
def allowed_file(filename: str) -> bool:
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )

def safe_filename(original: str, ext: str) -> str:
    uid = uuid.uuid4().hex
    return f"{uid}.{ext}"

def file_hash(path: str) -> str:
    """Return SHA-256 hash of file content."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()

def validate_pdf_magic(path: str) -> bool:
    """Check PDF magic bytes."""
    with open(path, "rb") as f:
        return f.read(4) == b"%PDF"

def validate_docx_magic(path: str) -> bool:
    """DOCX is a ZIP — check ZIP magic bytes."""
    with open(path, "rb") as f:
        return f.read(4) == b"PK\x03\x04"

def cleanup_old_files():
    """Background thread: remove files older than FILE_TTL seconds."""
    while True:
        now = time.time()
        for folder in (UPLOAD_FOLDER, CONVERTED_FOLDER):
            for fname in os.listdir(folder):
                fpath = os.path.join(folder, fname)
                if os.path.isfile(fpath):
                    if now - os.path.getmtime(fpath) > FILE_TTL:
                        try:
                            os.remove(fpath)
                            logger.info(f"Cleaned up: {fname}")
                        except Exception as e:
                            logger.warning(f"Cleanup error {fname}: {e}")
        time.sleep(60)

# Start cleanup thread
cleaner = threading.Thread(target=cleanup_old_files, daemon=True)
cleaner.start()

# ──────────────────────────── ROUTES ──────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/convert", methods=["POST"])
@limiter.limit("10 per minute")
def convert():
    # ── 1. File presence check
    if "file" not in request.files:
        return jsonify({"error": "Tidak ada file yang dikirim."}), 400

    file = request.files["file"]
    mode = request.form.get("mode", "").strip()   # "pdf2docx" | "docx2pdf"

    if file.filename == "":
        return jsonify({"error": "Nama file kosong."}), 400

    if mode not in ("pdf2docx", "docx2pdf"):
        return jsonify({"error": "Mode konversi tidak valid."}), 400

    # ── 2. Extension check
    if not allowed_file(file.filename):
        return jsonify({"error": "Tipe file tidak didukung. Hanya PDF dan DOCX."}), 400

    ext_in = file.filename.rsplit(".", 1)[1].lower()
    if mode == "pdf2docx" and ext_in != "pdf":
        return jsonify({"error": "Mode PDF → DOCX membutuhkan file PDF."}), 400
    if mode == "docx2pdf" and ext_in != "docx":
        return jsonify({"error": "Mode DOCX → PDF membutuhkan file DOCX."}), 400

    # ── 3. Size check
    file.seek(0, 2)
    size = file.tell()
    file.seek(0)
    if size > MAX_FILE_SIZE:
        return jsonify({"error": f"Ukuran file melebihi batas 20 MB."}), 413

    # ── 4. Save upload
    original_name = secure_filename(file.filename)
    in_filename   = safe_filename(original_name, ext_in)
    in_path       = os.path.join(UPLOAD_FOLDER, in_filename)
    file.save(in_path)

    # ── 5. Magic-byte validation
    try:
        if ext_in == "pdf" and not validate_pdf_magic(in_path):
            os.remove(in_path)
            return jsonify({"error": "File bukan PDF yang valid."}), 400
        if ext_in == "docx" and not validate_docx_magic(in_path):
            os.remove(in_path)
            return jsonify({"error": "File bukan DOCX yang valid."}), 400
    except Exception:
        try: os.remove(in_path)
        except: pass
        return jsonify({"error": "Gagal memvalidasi file."}), 500

    # ── 6. Conversion
    start_time = time.time()
    try:
        if mode == "pdf2docx":
            out_ext      = "docx"
            out_filename = safe_filename("converted", out_ext)
            out_path     = os.path.join(CONVERTED_FOLDER, out_filename)
            _convert_pdf_to_docx(in_path, out_path)

        else:  # docx2pdf
            out_ext      = "pdf"
            out_filename = safe_filename("converted", out_ext)
            out_path     = os.path.join(CONVERTED_FOLDER, out_filename)
            _convert_docx_to_pdf(in_path, out_path)

    except Exception as e:
        logger.error(f"Conversion error: {e}")
        try: os.remove(in_path)
        except: pass
        return jsonify({"error": f"Konversi gagal: {str(e)}"}), 500

    # ── 7. Verify output exists
    if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        return jsonify({"error": "File hasil konversi tidak valid. Coba lagi."}), 500

    elapsed = round(time.time() - start_time, 2)
    out_size = os.path.getsize(out_path)

    logger.info(
        f"Converted [{mode}] {original_name} → {out_filename} "
        f"({out_size} bytes, {elapsed}s)"
    )

    # Clean the upload
    try: os.remove(in_path)
    except: pass

    return jsonify({
        "success": True,
        "download_id": out_filename,
        "original_name": original_name,
        "output_ext": out_ext,
        "size": out_size,
        "elapsed": elapsed,
    })

@app.route("/download/<filename>")
@limiter.limit("30 per minute")
def download(filename):
    # Strict filename validation — no path traversal
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        abort(400)
    # Only hex UUID + extension
    import re
    if not re.fullmatch(r"[0-9a-f]{32}\.(pdf|docx)", filename):
        abort(400)

    out_path = os.path.join(CONVERTED_FOLDER, filename)
    if not os.path.isfile(out_path):
        abort(404)

    ext = filename.rsplit(".", 1)[1]
    mime = "application/pdf" if ext == "pdf" else (
        "application/vnd.openxmlformats-officedocument"
        ".wordprocessingml.document"
    )
    download_name = f"konverterx_output.{ext}"

    return send_file(
        out_path,
        mimetype=mime,
        as_attachment=True,
        download_name=download_name
    )

@app.route("/health")
def health():
    return jsonify({"status": "ok", "time": datetime.utcnow().isoformat()})

# ──────────────────────────── CONVERTERS ──────────────────────────
def _convert_pdf_to_docx(pdf_path: str, docx_path: str):
    from pdf2docx import Converter
    cv = Converter(pdf_path)
    cv.convert(docx_path, start=0, end=None)
    cv.close()

def _convert_docx_to_pdf(docx_path: str, pdf_path: str):
    """
    Try docx2pdf (uses MS Word on Windows) first,
    fall back to LibreOffice if not available.
    """
    try:
        from docx2pdf import convert
        convert(docx_path, pdf_path)
    except Exception as e:
        logger.warning(f"docx2pdf failed ({e}), trying LibreOffice …")
        _convert_docx_to_pdf_libre(docx_path, pdf_path)

def _convert_docx_to_pdf_libre(docx_path: str, out_dir: str):
    import subprocess, shutil
    lo = shutil.which("libreoffice") or shutil.which("soffice")
    if not lo:
        raise RuntimeError(
            "Microsoft Word atau LibreOffice tidak ditemukan. "
            "Pastikan salah satu sudah terinstal."
        )
    result = subprocess.run(
        [lo, "--headless", "--convert-to", "pdf",
         "--outdir", os.path.dirname(out_dir), docx_path],
        capture_output=True, text=True, timeout=120
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)

# ──────────────────────────── ENTRY POINT ─────────────────────────
if __name__ == "__main__":
    # Host & port dari env var — tidak ada IP yang di-hardcode
    # Platform deployment (Railway, Render, Heroku) otomatis set PORT
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(debug=debug, port=port)
