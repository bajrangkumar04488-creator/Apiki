#!/usr/bin/env python3
# apiki - final personal API (single-file)
# Put this content into ~/apiki (or apiki.py) and run: python apiki
# Dependencies: flask, pillow, (optional) numpy, imagehash
# Install (Termux / Linux): pip install flask pillow imagehash numpy

from flask import Flask, request, jsonify, send_file, make_response, g
import sqlite3, os, io, base64, re, time, threading, hashlib
from PIL import Image

# optional libs (graceful)
try:
    import imagehash
    IMAGEHASH_AVAILABLE = True
except Exception:
    IMAGEHASH_AVAILABLE = False

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except Exception:
    NUMPY_AVAILABLE = False

# CONFIG
DB_PATH = os.path.expanduser("~/apiki_db.sqlite3")
STORAGE_DIR = os.path.expanduser("~/apiki_files")
os.makedirs(STORAGE_DIR, exist_ok=True)

API_NAME = "Mohit"
API_KEY = "mohitapi@123"
API_PASS = "mohitapi@123"
PROMO = f"API: {API_NAME} — Personal & Local. Use ethically."

# initialize DB
def init_db():
    db = sqlite3.connect(DB_PATH)
    cur = db.cursor()
    cur.execute('''
      CREATE TABLE IF NOT EXISTS profiles(
        id INTEGER PRIMARY KEY,
        phone TEXT, norm TEXT, name TEXT, addr TEXT, added_at INTEGER
      );
    ''')
    cur.execute('''
      CREATE TABLE IF NOT EXISTS images(
        id INTEGER PRIMARY KEY,
        filename TEXT, phash TEXT, fmt TEXT, mode TEXT, width INTEGER, height INTEGER, added_at INTEGER
      );
    ''')
    cur.execute('''
      CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY, action TEXT, meta TEXT, ts INTEGER);
    ''')
    db.commit()
    db.close()

init_db()

app = Flask(__name__)

# DB helper via Flask g
def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_db(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

# auth decorator
def auth_required(f):
    from functools import wraps
    @wraps(f)
    def wrapper(*args, **kwargs):
        key = request.headers.get("x-api-key") or request.args.get("api_key")
        pwd = request.headers.get("x-api-pass") or request.args.get("api_pass")
        if key != API_KEY or pwd != API_PASS:
            return jsonify({"error":"Unauthorized - provide api_key & api_pass"}), 401
        return f(*args, **kwargs)
    return wrapper

# utils
def normalize_phone(phone):
    if not phone: return ""
    digits = re.sub(r'\D', '', str(phone))
    return digits[-10:] if len(digits) >= 10 else digits

def small_log(action, meta=""):
    try:
        db = sqlite3.connect(DB_PATH)
        cur = db.cursor()
        cur.execute('INSERT INTO logs(action,meta,ts) VALUES(?,?,?)', (action, str(meta), int(time.time())))
        db.commit(); db.close()
    except Exception:
        pass  # don't break on logging

def compute_phash(img_pil):
    if not IMAGEHASH_AVAILABLE:
        return None
    try:
        return str(imagehash.phash(img_pil))
    except Exception:
        return None

def save_image_from_pil(img_pil, prefer_ext="jpg"):
    raw = io.BytesIO()
    img_pil.save(raw, format="JPEG", quality=85)
    raw_bytes = raw.getvalue()
    ts = int(time.time())
    short = hashlib.sha1(raw_bytes).hexdigest()[:8]
    filename = f"img_{ts}_{short}.jpg"
    path = os.path.join(STORAGE_DIR, filename)
    with open(path, "wb") as f:
        f.write(raw_bytes)
    return filename, path, raw_bytes

# endpoints
@app.route("/", methods=["GET"])
@auth_required
def home():
    feats = {
        "/profiles/add (POST)": "add profile {phone,name,addr}",
        "/profiles/lookup (GET)": "lookup by phone",
        "/profiles/list (GET)": "list profiles",
        "/profiles/delete (POST)": "delete by id {id}",
        "/profiles/vcard (GET)": "export profile vCard by id -> .vcf (surprise feature)",
        "/images/upload (POST)": "upload base64 image -> stores file + phash",
        "/images/compare (POST)": "compare two base64 images -> similarity",
        "/images/bgremove (POST)": "background remove (naive)",
        "/images/thumbnail (POST)": "create thumbnail (surprise feature) - returns base64",
        "/time (GET)": "server unix time"
    }
    # availability flags
    avail = {
        "imagehash": IMAGEHASH_AVAILABLE,
        "numpy": NUMPY_AVAILABLE
    }
    return jsonify({"message": f"Welcome to {API_NAME} API (v2)", "features": feats, "available": avail, "promo": PROMO})

# profiles: add
@app.route("/profiles/add", methods=["POST"])
@auth_required
def profiles_add():
    j = request.get_json(force=True, silent=True) or {}
    phone = j.get("phone",""); name = j.get("name",""); addr = j.get("addr","")
    norm = normalize_phone(phone)
    db = get_db(); cur = db.cursor()
    cur.execute('INSERT INTO profiles(phone,norm,name,addr,added_at) VALUES(?,?,?,?,?)', (phone, norm, name, addr, int(time.time())))
    db.commit()
    pid = cur.lastrowid
    small_log("profiles_add", f"{pid}|{norm}|{name}")
    return jsonify({"status":"ok", "id": pid, "norm": norm, "promo": PROMO})

# profiles lookup
@app.route("/profiles/lookup", methods=["GET"])
@auth_required
def profiles_lookup():
    q = request.args.get("phone","")
    norm = normalize_phone(q)
    db = get_db(); cur = db.cursor()
    cur.execute('SELECT * FROM profiles WHERE norm=?', (norm,))
    rows = [dict(r) for r in cur.fetchall()]
    return jsonify({"status":"ok","query": q, "norm": norm, "results": rows, "promo": PROMO})

# list profiles
@app.route("/profiles/list", methods=["GET"])
@auth_required
def profiles_list():
    db = get_db(); cur = db.cursor()
    cur.execute('SELECT * FROM profiles ORDER BY added_at DESC LIMIT 500')
    rows = [dict(r) for r in cur.fetchall()]
    return jsonify({"status":"ok","count": len(rows), "results": rows})

# delete
@app.route("/profiles/delete", methods=["POST"])
@auth_required
def profiles_delete():
    j = request.get_json(force=True, silent=True) or {}
    pid = j.get("id")
    if not pid:
        return jsonify({"error":"provide id"}), 400
    db = get_db(); cur = db.cursor()
    cur.execute('DELETE FROM profiles WHERE id=?', (pid,))
    db.commit()
    small_log("profiles_delete", pid)
    return jsonify({"status":"ok","deleted": pid})

# vCard export (surprise feature)
@app.route("/profiles/vcard", methods=["GET"])
@auth_required
def profiles_vcard():
    pid = request.args.get("id")
    if not pid:
        return jsonify({"error":"provide id param"}), 400
    db = get_db(); cur = db.cursor()
    cur.execute('SELECT * FROM profiles WHERE id=?', (pid,))
    row = cur.fetchone()
    if not row:
        return jsonify({"error":"not found"}), 404
    name = row["name"] or ""
    phone = row["phone"] or ""
    # build vCard (simple)
    vcard = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"FN:{name}",
        f"N:{name};;;;",
        f"TEL;TYPE=CELL:{phone}",
        "END:VCARD"
    ]
    vc = "\r\n".join(vcard) + "\r\n"
    small_log("vcard_export", f"id={pid}")
    resp = make_response(vc)
    resp.headers.set("Content-Type", "text/vcard; charset=utf-8")
    resp.headers.set("Content-Disposition", f'attachment;filename=profile_{pid}.vcf')
    return resp

# images: upload
@app.route("/images/upload", methods=["POST"])
@auth_required
def images_upload():
    j = request.get_json(force=True, silent=True) or {}
    b64 = j.get("image","")
    if not b64:
        return jsonify({"error":"missing image (base64)"}), 400
    try:
        raw = base64.b64decode(b64)
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        filename, path, raw_bytes = save_image_to_storage(img)
        ph = compute_phash(img)
        db = get_db(); cur = db.cursor()
        cur.execute('INSERT INTO images(filename,phash,fmt,mode,width,height,added_at) VALUES(?,?,?,?,?,?,?)',
                    (filename, ph or "", "JPEG", img.mode, img.size[0], img.size[1], int(time.time())))
        db.commit(); small_log("image_upload", filename)
        return jsonify({"status":"ok", "filename": filename, "phash": ph, "size": img.size, "promo": PROMO})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# helper to save image (PIL)
def save_image_to_storage(img_pil):
    bio = io.BytesIO()
    img_pil.save(bio, format="JPEG", quality=85)
    raw_bytes = bio.getvalue()
    ts = int(time.time())
    short = hashlib.sha1(raw_bytes).hexdigest()[:8]
    filename = f"img_{ts}_{short}.jpg"
    path = os.path.join(STORAGE_DIR, filename)
    with open(path, "wb") as f:
        f.write(raw_bytes)
    return filename, path, raw_bytes

# images compare (two base64)
@app.route("/images/compare", methods=["POST"])
@auth_required
def images_compare():
    if not IMAGEHASH_AVAILABLE:
        return jsonify({"error":"imagehash not installed; install 'imagehash' package to enable compare"}), 501
    j = request.get_json(force=True, silent=True) or {}
    a = j.get("a",""); b = j.get("b","")
    if not a or not b:
        return jsonify({"error":"provide fields 'a' and 'b' (base64 images)"}), 400
    try:
        ia = Image.open(io.BytesIO(base64.b64decode(a))).convert("RGB")
        ib = Image.open(io.BytesIO(base64.b64decode(b))).convert("RGB")
        p1 = imagehash.phash(ia); p2 = imagehash.phash(ib)
        dist = int(p1 - p2)
        maxbits = 64
        sim = round((1 - dist/maxbits) * 100, 2)
        small_log("images_compare", f"dist={dist}")
        return jsonify({"status":"ok","phash_a":str(p1),"phash_b":str(p2),"hamming": dist, "similarity_pct": sim, "promo": PROMO})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# images bgremove (naive) - uses numpy if available
@app.route("/images/bgremove", methods=["POST"])
@auth_required
def images_bgremove():
    j = request.get_json(force=True, silent=True) or {}
    b64 = j.get("image","")
    if not b64:
        return jsonify({"error":"missing image"}), 400
    if not NUMPY_AVAILABLE:
        return jsonify({"error":"numpy not installed; install 'numpy' to enable bgremove"}), 501
    try:
        raw = base64.b64decode(b64)
        img = Image.open(io.BytesIO(raw)).convert("RGBA")
        arr = np.array(img)
        h,w = arr.shape[:2]
        # sample corners for background color
        corners = np.vstack([
            arr[0:10,0:10,:3].reshape(-1,3),
            arr[0:10,w-10:w,:3].reshape(-1,3),
            arr[h-10:h,0:10,:3].reshape(-1,3),
            arr[h-10:h,w-10:w,:3].reshape(-1,3)
        ])
        bg_color = corners.mean(axis=0)
        color_diff = np.linalg.norm(arr[:,:,:3] - bg_color, axis=2)
        mask = color_diff > 40
        alpha = (mask * 255).astype(np.uint8)
        rgba = np.dstack([arr[:,:,:3], alpha])
        out_img = Image.fromarray(rgba)
        buf = io.BytesIO(); out_img.save(buf, format="PNG")
        b64out = base64.b64encode(buf.getvalue()).decode()
        small_log("bgremove", "ok")
        return jsonify({"status":"ok","image_b64": b64out, "note":"naive bg removal (threshold tunable)", "promo": PROMO})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# images thumbnail (surprise feature)
@app.route("/images/thumbnail", methods=["POST"])
@auth_required
def images_thumbnail():
    # accepts either base64 image in 'image' OR 'filename' param (file in storage)
    j = request.get_json(force=True, silent=True) or {}
    size = int(j.get("size", 128))
    b64 = j.get("image","")
    fname = j.get("filename","")
    try:
        if b64:
            img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
        elif fname:
            path = os.path.join(STORAGE_DIR, fname)
            if not os.path.exists(path):
                return jsonify({"error":"filename not found in storage"}), 404
            img = Image.open(path).convert("RGB")
        else:
            return jsonify({"error":"provide 'image' (base64) or 'filename'"}), 400
        img.thumbnail((size, size))
        buf = io.BytesIO(); img.save(buf, format="JPEG", quality=75)
        b64t = base64.b64encode(buf.getvalue()).decode()
        small_log("thumbnail", f"size={size}")
        return jsonify({"status":"ok","thumbnail_b64": b64t, "size": img.size, "promo": PROMO})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# time
@app.route("/time", methods=["GET"])
@auth_required
def time_endpoint():
    return jsonify({"status":"ok", "server_time": int(time.time()), "promo": PROMO})

# background upkeep thread to prune files if > limit (saves storage)
def upkeep_loop(max_mb=200):
    while True:
        try:
            total = 0
            for root, dirs, files in os.walk(STORAGE_DIR):
                for f in files:
                    total += os.path.getsize(os.path.join(root,f))
            mb = total / (1024*1024)
            if mb > max_mb:
                # remove oldest files (images) until under limit
                files = [(f, os.path.getmtime(os.path.join(STORAGE_DIR,f))) for f in os.listdir(STORAGE_DIR)]
                files.sort(key=lambda x: x[1])
                for f,_ in files[:10]:
                    try:
                        os.remove(os.path.join(STORAGE_DIR,f))
                    except Exception:
                        pass
            time.sleep(60)
        except Exception:
            time.sleep(60)

# start upkeep thread (daemon)
t = threading.Thread(target=upkeep_loop, args=(500,), daemon=True)
t.start()

if __name__ == "__main__":
    # run Flask dev server (for Termux / local testing)
    # Note: For long-term production use a WSGI server + proper HTTPS
    app.run(host="0.0.0.0", port=5000, debug=False)
