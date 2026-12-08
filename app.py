import os
import re
import sqlite3
import time
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from flask import Flask, jsonify, request, send_from_directory

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.environ.get("DATA_DIR", ".")
DB_PATH = os.path.join(DATA_DIR, "invites.db")
KST = timezone(timedelta(hours=9))

SEED_INVITES = [
    {
        "id": "keyring-JmKi5oUWLqyePmrN8MUOEg",
        "service": "keyring",
        "code": "JmKi5oUWLqye",
        "url": "https://keyringapp.ai/r/JmKi5oUWLqyePmrN8MUOEg",
        "source": "캐플 (12/08 06:49)",
        "note": "두 자리가 남았어요 (실시간 확인됨)",
        "status": "available",
    },
    {
        "id": "keyring-CJ7H954M",
        "service": "keyring",
        "code": "CJ7H954M",
        "url": "https://keyringapp.ai/invite?i=CJ7H954M&share_id=89e12d4c-c5d8-4e62-9610-ff75c4411dc6&share_channel=copy",
        "source": "타임스프레드 (12/07)",
        "note": "4인 입장 링크",
        "status": "available",
    },
    {
        "id": "keyring-NA97V45U",
        "service": "keyring",
        "code": "NA97V45U",
        "url": "https://keyringapp.ai/invite?i=NA97V45U&share_id=730e4265-e074-4a07-a3e7-68739043a136&share_channel=copy",
        "source": "X @raun_tarot (12/08 01:44)",
        "note": "오늘 새벽 공유 · 4인 입장",
        "status": "available",
    },
    {
        "id": "vooy-VY-YPLY-92CH",
        "service": "vooy",
        "code": "VY-YPLY-92CH",
        "url": "https://link.vooy.com/invite?invite_code=VY-YPLY-92CH",
        "source": "X @raun_tarot (12/08 01:44)",
        "note": "오늘 새벽 공유 · 선착순 소진 시 신고",
        "status": "available",
    },
    {
        "id": "vooy-VY-WNVX-8WMW",
        "service": "vooy",
        "code": "VY-WNVX-8WMW",
        "url": "https://link.vooy.com/invite?invite_code=VY-WNVX-8WMW&fallback_desktop=https%3A%2F%2Fapp.vooy.com%2Finvite%2FVY-WNVX-8WMW",
        "source": "스레드 @bookofanswer.kr (12/07)",
        "note": "선착순 잔여 확인 필요",
        "status": "check",
    },
    {
        "id": "vooy-VY-KY2W-FAA4",
        "service": "vooy",
        "code": "VY-KY2W-FAA4",
        "url": "https://link.vooy.com/invite?invite_code=VY-KY2W-FAA4&fallback_desktop=https%3A%2F%2Fapp.vooy.com%2Finvite%2FVY-KY2W-FAA4",
        "source": "당근 모임 (12/07)",
        "note": "선착순 잔여 확인 필요",
        "status": "check",
    },
]

OLD_IDS = [
    "keyring-VP397XEY",
    "keyring-TNS2H4NY",
    "vooy-VY-673G-VNRK",
    "vooy-VY-RH3H-HVEN",
    "vooy-VY-PX9C-WEQH",
]


def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    conn = get_conn()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS invites (
                id TEXT PRIMARY KEY,
                service TEXT NOT NULL,
                code TEXT NOT NULL,
                url TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'available',
                claims INTEGER NOT NULL DEFAULT 0,
                reports INTEGER NOT NULL DEFAULT 0,
                checked_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        ver = conn.execute("SELECT value FROM meta WHERE key = 'seed_ver'").fetchone()
        if not ver or ver["value"] != "v2":
            for oid in OLD_IDS:
                conn.execute("DELETE FROM invites WHERE id = ?", (oid,))
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('seed_ver', 'v2')")

        now_iso = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
        for idx, item in enumerate(SEED_INVITES):
            conn.execute(
                """
                INSERT OR IGNORE INTO invites
                (id, service, code, url, source, note, status, claims, reports, checked_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                """,
                (
                    item["id"],
                    item["service"],
                    item["code"],
                    item["url"],
                    item["source"],
                    item["note"],
                    item["status"],
                    now_iso,
                    f"2026-12-08 10:{59 - idx:02d}",
                ),
            )
        conn.commit()
    finally:
        conn.close()


def fetch_items(conn):
    rows = conn.execute(
        """
        SELECT id, service, code, url, source, note, status, claims, reports, checked_at, created_at
        FROM invites
        ORDER BY
            CASE status WHEN 'available' THEN 0 WHEN 'check' THEN 1 ELSE 2 END ASC,
            created_at DESC,
            id ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def check_keyring_url(url):
    try:
        r = requests.get(url, timeout=2.5, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 404:
            return ("exhausted", "만료된 링크")
        m = re.search(r"<title>(.*?)</title>", r.text, re.S)
        title = m.group(1).strip() if m else ""
        if "마감" in title or "끝났어요" in title or "확인해 주세요" in title:
            return ("exhausted", "모집 마감됨 (실시간 확인)")
        if "남았어요" in title:
            clean = title.replace("· 키링", "").strip()
            return ("available", f"{clean} (실시간 확인)")
        if "키링" in title:
            return ("available", None)
    except Exception:
        pass
    return (None, None)


def scrape_duckduckgo():
    found = []
    headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120.0"}
    queries = [
        ("vooy", 'vooy "VY-" invite_code 2026'),
        ("keyring", '"keyringapp.ai/r/" 2026'),
    ]
    for svc, q in queries:
        try:
            r = requests.post(
                "https://html.duckduckgo.com/html/",
                data={"q": q},
                headers=headers,
                timeout=3.0,
            )
            if r.status_code != 200:
                continue
            text = r.text
            if svc == "vooy":
                codes = set(re.findall(r"VY-[A-Z0-9]{4}-[A-Z0-9]{4}", text))
                for c in codes:
                    if c == "VY-XXXX-XXXX":
                        continue
                    found.append(
                        {
                            "id": f"vooy-{c}",
                            "service": "vooy",
                            "code": c,
                            "url": f"https://link.vooy.com/invite?invite_code={c}",
                            "source": "실시간 웹 수집",
                            "note": "방금 탐색됨",
                            "status": "check",
                        }
                    )
            else:
                links = set(
                    re.findall(
                        r"https://keyringapp\.ai/(?:r/[A-Za-z0-9_-]+|invite\?i=[A-Za-z0-9_-]+)",
                        text,
                    )
                )
                for u in links:
                    code = u.split("/")[-1].split("i=")[-1][:12]
                    found.append(
                        {
                            "id": f"keyring-{code}",
                            "service": "keyring",
                            "code": code,
                            "url": u,
                            "source": "실시간 웹 수집",
                            "note": "방금 탐색됨",
                            "status": "check",
                        }
                    )
        except Exception:
            continue
    return found


def run_live_scan(force=False):
    init_db()
    conn = get_conn()
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'last_scan_ts'").fetchone()
        last_ts = float(row["value"]) if row else 0.0
        now_ts = time.time()
        if not force and (now_ts - last_ts) < 45:
            last_str_row = conn.execute("SELECT value FROM meta WHERE key = 'last_scan_str'").fetchone()
            return fetch_items(conn), (last_str_row["value"] if last_str_row else "방금 전"), 0

        now_str = datetime.now(KST).strftime("%m/%d %H:%M:%S")
        now_iso = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")

        scraped = scrape_duckduckgo()
        added = 0
        for item in scraped:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO invites
                (id, service, code, url, source, note, status, claims, reports, checked_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                """,
                (
                    item["id"],
                    item["service"],
                    item["code"],
                    item["url"],
                    item["source"],
                    item["note"],
                    item["status"],
                    now_str,
                    now_iso,
                ),
            )
            if cur.rowcount > 0:
                added += 1

        kr_rows = conn.execute(
            "SELECT id, url FROM invites WHERE service = 'keyring' AND status != 'exhausted' LIMIT 8"
        ).fetchall()
        if kr_rows:
            with ThreadPoolExecutor(max_workers=4) as ex:
                fut_map = {ex.submit(check_keyring_url, r["url"]): r["id"] for r in kr_rows}
                for fut in as_completed(fut_map, timeout=4.5):
                    iid = fut_map[fut]
                    try:
                        st, note_txt = fut.result()
                        if st and note_txt:
                            conn.execute(
                                "UPDATE invites SET status = ?, note = ?, checked_at = ? WHERE id = ?",
                                (st, note_txt, now_str, iid),
                            )
                        elif st:
                            conn.execute(
                                "UPDATE invites SET status = ?, checked_at = ? WHERE id = ?",
                                (st, now_str, iid),
                            )
                    except Exception:
                        pass

        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('last_scan_ts', ?)",
            (str(now_ts),),
        )
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('last_scan_str', ?)",
            (now_str,),
        )
        conn.commit()
        return fetch_items(conn), now_str, added
    finally:
        conn.close()


@app.get("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/api/load")
def load():
    init_db()
    conn = get_conn()
    try:
        items = fetch_items(conn)
        return jsonify(items=items)
    finally:
        conn.close()


@app.get("/api/live")
def live():
    force = request.args.get("force") == "1"
    items, last_scan, added = run_live_scan(force=force)
    return jsonify(items=items, last_scan=last_scan, added=added)


@app.post("/api/action")
def action():
    init_db()
    data = request.get_json(silent=True) or {}
    iid = str(data.get("id", "")).strip()
    act = str(data.get("action", "")).strip()
    if not iid or act not in ("claim", "exhausted", "restore"):
        return jsonify(ok=False, error="invalid_request"), 400

    conn = get_conn()
    try:
        if act == "claim":
            conn.execute("UPDATE invites SET claims = claims + 1 WHERE id = ?", (iid,))
        elif act == "exhausted":
            conn.execute(
                "UPDATE invites SET reports = reports + 1, status = 'exhausted' WHERE id = ?",
                (iid,),
            )
        elif act == "restore":
            conn.execute("UPDATE invites SET status = 'available' WHERE id = ?", (iid,))
        conn.commit()
        items = fetch_items(conn)
        return jsonify(ok=True, items=items)
    finally:
        conn.close()


@app.post("/api/submit")
def submit():
    init_db()
    data = request.get_json(silent=True) or {}
    service = str(data.get("service", "")).strip()
    raw = str(data.get("code_or_url", "")).strip()
    note = str(data.get("note", "")).strip()[:60] or "사용자 직접 공유"

    if service not in ("vooy", "keyring") or not raw:
        return jsonify(ok=False, error="서비스와 코드/링크를 입력해 주세요."), 400

    now_iso = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
    now_str = datetime.now(KST).strftime("%m/%d %H:%M")

    if service == "vooy":
        m = re.search(r"VY-[A-Z0-9]{4}-[A-Z0-9]{4}", raw.upper())
        if not m:
            return jsonify(ok=False, error="vooy 코드는 VY-XXXX-XXXX 형식이어야 해요."), 400
        code = m.group(0)
        url = raw if raw.startswith("http") else f"https://link.vooy.com/invite?invite_code={code}"
        iid = f"vooy-{code}"
        status = "available"
    else:
        if not raw.startswith("https://keyringapp.ai/"):
            return jsonify(ok=False, error="키링 초대 링크(https://keyringapp.ai/...)를 입력해 주세요."), 400
        url = raw
        code = raw.split("/")[-1].split("i=")[-1].split("&")[0][:12] or "KEYRING"
        iid = f"keyring-{code}"
        checked, checked_note = check_keyring_url(url)
        if checked == "exhausted":
            return jsonify(ok=False, error="이미 모집이 마감된 키링 링크예요."), 400
        status = checked or "available"
        if checked_note:
            note = checked_note

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO invites
            (id, service, code, url, source, note, status, claims, reports, checked_at, created_at)
            VALUES (?, ?, ?, ?, '직접 공유', ?, ?, 0, 0, ?, ?)
            """,
            (iid, service, code, url, note, status, now_str, now_iso),
        )
        conn.commit()
        items = fetch_items(conn)
        return jsonify(ok=True, items=items)
    finally:
        conn.close()
