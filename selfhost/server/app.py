"""Low-memory WSGI backend for Kalm Pich.

Runs behind Caddy/Gunicorn and uses only Python's standard library + SQLite.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("DATABASE_PATH", BASE_DIR / "data" / "game.db"))
GAME_SECRET = os.environ.get("GAME_SECRET", "")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "")
MAX_BOARD = 100
PRESENCE_MS = 120_000
CUP_MS = 72 * 60 * 60 * 1000
AVATARS = {"🦊", "🐯", "🐼", "🦁", "🐸", "🐨", "🐧", "🦄", "🐙", "🦋", "🐺", "🦅"}

# Keep this order exactly aligned with BANK in game.html. The server uses the
# seed to choose a phrase and calculate a safe score ceiling.
PHRASES = [
    "پنکه رومیزی هوشمند", "گوشی همراه هوشمند", "ساعت مچی دیجیتال", "هدفون بی سیم",
    "لپ تاپ گیمینگ", "شارژر سریع خودرو", "کیبورد مکانیکی", "تلویزیون هوشمند",
    "جاروبرقی رباتیک", "ماشین لباسشویی", "اسپیکر بلوتوثی", "پاوربانک پرظرفیت",
    "مودم اینترنت خانگی", "ساعت هوشمند ورزشی", "تبلت آموزشی کودکان", "چاپگر لیزری رنگی",
    "دوربین عکاسی حرفه ای", "یخچال فریزر ساید", "قهوه ترک تلخ", "چای دارچین عسل",
    "کباب کوبیده زعفرانی", "قرمه سبزی خانگی", "شیرینی نارگیلی", "بستنی وانیلی شکلاتی",
    "نان سنگک داغ", "سالاد شیرازی تازه", "آش رشته نذری", "زرشک پلو مرغ",
    "میرزا قاسمی شمالی", "حلیم گندم صبحانه", "فالوده شیرازی خنک", "شربت آلبالو خانگی",
    "دیزی سنگی سنتی", "دریای خزر شمالی", "کوه دماوند بلند", "جنگل ابر شاهرود",
    "کویر لوت گرم", "آبشار بیشه لرستان", "غروب آفتاب ساحلی", "باران بهاری ملایم",
    "برف زمستانی سنگین", "گل نرگس شیراز", "درخت سرو کهنسال", "رودخانه زاینده رود",
    "تالاب انزلی زیبا", "ستاره باران شب", "باغ ارم شیراز", "فوتبال ساحلی ایران",
    "والیبال ملی قهرمان", "کشتی فرنگی جهانی", "دوچرخه سواری کوهستان", "بسکتبال خیابانی",
    "تنیس روی میز", "دو ماراتن شهری", "وزنه برداری سنگین", "شنا قهرمانی آسیا",
    "اسکی روی برف", "میدان نقش جهان", "پل طبیعت تهران", "بازار وکیل شیراز",
    "تخت جمشید باستانی", "مسجد کبود تبریز", "برج آزادی تهران", "یزد بادگیر خشتی",
    "جزیره کیش مرجانی", "قطار سریع السیر", "فرودگاه بین المللی", "هتل پنج ستاره",
    "کاشان خانه تاریخی", "مبل راحتی چرمی", "فرش دستباف کاشان", "پرده کتان ساده",
    "آینه قدی دیواری", "چراغ خواب مطالعه", "گلدان سفالی رنگی", "میز ناهارخوری چوبی",
    "کمد دیواری بزرگ", "مهندس نرم افزار", "پزشک متخصص قلب", "معلم ریاضی دبیرستان",
    "خلبان هواپیمای مسافربری", "آشپز رستوران سنتی", "عکاس خبری جنگ", "راننده تاکسی شهری",
    "طراح گرافیک خلاق", "نویسنده رمان تاریخی", "وکیل پایه دادگستری", "یوزپلنگ ایرانی نایاب",
    "پلنگ برفی البرز", "عقاب طلایی کوهستان", "دلفین خلیج فارس", "اسب اصیل ترکمن",
    "گربه شیرازی سفید", "لاک پشت دریایی", "گوزن زرد ایرانی", "شترمرغ آفریقایی",
    "پروانه رنگین بال", "آرامش قبل طوفان", "خاطره روزهای کودکی", "لبخند صبح زود",
    "موسیقی سنتی ایرانی", "کتاب شعر حافظ", "فیلم سینمایی کمدی", "جشن نوروز باستانی",
    "شب یلدا بلند", "سفر بی بازگشت", "نقالی شاهنامه خوانی",
]


def now_ms() -> int:
    return int(time.time() * 1000)


def db_connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    schema = (BASE_DIR / "schema.sql").read_text(encoding="utf-8")
    with db_connect() as connection:
        connection.executescript(schema)
        timestamp = now_ms()
        connection.execute("DELETE FROM presence WHERE seen_at < ?", (timestamp - 24 * 60 * 60 * 1000,))
        connection.execute("DELETE FROM rounds WHERE started_at < ?", (timestamp - 7 * 24 * 60 * 60 * 1000,))
        connection.execute("DELETE FROM receipts WHERE created_at < ?", (timestamp - 30 * 24 * 60 * 60 * 1000,))
        connection.execute("DELETE FROM tournament_scores WHERE updated_at < ?", (timestamp - 30 * 24 * 60 * 60 * 1000,))


def clean_name(value: object) -> str:
    value = re.sub(r"[<>\x00-\x1f\x7f]", "", str(value or "بازیکن")).strip()
    return value[:18] or "بازیکن"


def clean_avatar(value: object) -> str:
    return str(value) if str(value) in AVATARS else "🦊"


def sign(player_id: str) -> str:
    return hmac.new(GAME_SECRET.encode(), player_id.encode(), hashlib.sha256).hexdigest()


def authorized(player_id: object, token: object) -> bool:
    player_id, token = str(player_id or ""), str(token or "")
    if not re.fullmatch(r"[a-f0-9-]{30,40}", player_id, re.I):
        return False
    if not re.fullmatch(r"[a-f0-9]{64}", token, re.I):
        return False
    return hmac.compare_digest(sign(player_id), token)


def cup_at(timestamp: int) -> dict:
    slot = timestamp // CUP_MS
    start_at = slot * CUP_MS
    return {
        "id": f"cup-{slot}",
        "title": "جام سه‌روزه کلم‌پیچ",
        "startAt": start_at,
        "endAt": start_at + CUP_MS,
        "prize": "نشان قهرمان + ۵۰۰ اعتبار",
    }


def js_first_random(seed: int) -> float:
    """First output of the xorshift generator used in game.html."""
    value = seed & 0xFFFFFFFF
    value ^= (value << 13) & 0xFFFFFFFF
    value &= 0xFFFFFFFF
    value ^= value >> 17
    value &= 0xFFFFFFFF
    value ^= (value << 5) & 0xFFFFFFFF
    value &= 0xFFFFFFFF
    return value / 4294967296


def phrase_index_for(seed: int) -> int:
    return min(len(PHRASES) - 1, int(js_first_random(seed) * len(PHRASES)))


def round_limits(level: int, phrase: str, is_daily: bool) -> tuple[int, int]:
    stream_len = len(phrase.replace(" ", ""))
    word_count = len(phrase.split())
    extra = min(3, (level - 1) // 4)
    chunk_count = min(max(word_count + extra, 2), max(2, stream_len // 2))
    max_time = max(20, min(35, 20 + (stream_len + 7) // 8 + (level - 1) // 6))
    base = chunk_count * 100
    # Allows the largest time/combo bonus the client can legitimately award.
    ceiling = base + max_time * 8 + round(base * 1.08)
    if is_daily:
        ceiling *= 2
    return max_time, ceiling


def public_state(connection: sqlite3.Connection, player_id: str) -> dict:
    timestamp = now_ms()
    cup = cup_at(timestamp)
    leaders = connection.execute(
        """SELECT id, name, avatar, score, level, wins
           FROM players ORDER BY score DESC, updated_at ASC LIMIT ?""",
        (MAX_BOARD,),
    ).fetchall()
    tournament = connection.execute(
        """SELECT player_id AS id, name, avatar, score, wins
           FROM tournament_scores WHERE cup_id = ?
           ORDER BY score DESC, updated_at ASC LIMIT ?""",
        (cup["id"], MAX_BOARD),
    ).fetchall()
    leaderboard = [dict(row) | {"rank": index + 1} for index, row in enumerate(leaders)]
    cup_board = [dict(row) | {"rank": index + 1} for index, row in enumerate(tournament)]
    my_rank = next((row["rank"] for row in leaderboard if row["id"] == player_id), None)
    my_cup_rank = next((row["rank"] for row in cup_board if row["id"] == player_id), None)
    online = connection.execute(
        "SELECT COUNT(*) FROM presence WHERE seen_at > ?", (timestamp - PRESENCE_MS,)
    ).fetchone()[0]
    return {
        "ok": True,
        "serverTime": timestamp,
        "online": online,
        "leaderboard": leaderboard,
        "tournament": cup_board,
        "cup": cup | {"myRank": my_cup_rank},
        "myRank": my_rank,
    }


def register(connection: sqlite3.Connection, body: dict) -> tuple[dict, int]:
    timestamp = now_ms()
    player_id = str(body.get("id") or "")
    token = str(body.get("token") or "")
    if not authorized(player_id, token):
        player_id = str(uuid.uuid4())
        token = sign(player_id)
    name, avatar = clean_name(body.get("name")), clean_avatar(body.get("avatar"))
    connection.execute(
        """INSERT INTO players(id,name,avatar,created_at,updated_at)
           VALUES(?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
             name=excluded.name, avatar=excluded.avatar, updated_at=excluded.updated_at""",
        (player_id, name, avatar, timestamp, timestamp),
    )
    connection.execute(
        """INSERT INTO presence(player_id,seen_at) VALUES(?,?)
           ON CONFLICT(player_id) DO UPDATE SET seen_at=excluded.seen_at""",
        (player_id, timestamp),
    )
    player = connection.execute(
        "SELECT id,name,avatar,score,level,wins FROM players WHERE id=?", (player_id,)
    ).fetchone()
    return {"ok": True, "player": dict(player), "token": token}, 200


def heartbeat(connection: sqlite3.Connection, body: dict) -> tuple[dict, int]:
    if not authorized(body.get("id"), body.get("token")):
        return {"ok": False, "error": "unauthorized"}, 401
    cursor = connection.execute(
        """UPDATE presence SET seen_at=? WHERE player_id=?""",
        (now_ms(), str(body["id"])),
    )
    if cursor.rowcount == 0:
        connection.execute(
            "INSERT INTO presence(player_id,seen_at) VALUES(?,?)",
            (str(body["id"]), now_ms()),
        )
    return {"ok": True}, 200


def start_round(connection: sqlite3.Connection, body: dict) -> tuple[dict, int]:
    if not authorized(body.get("id"), body.get("token")):
        return {"ok": False, "error": "unauthorized"}, 401
    try:
        level = int(body.get("level"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "invalid_level"}, 400
    if level < 1 or level > 10_000:
        return {"ok": False, "error": "invalid_level"}, 400
    is_daily = bool(body.get("daily"))
    if is_daily:
        day_key = time.strftime("%Y-%m-%d", time.gmtime()).encode()
        seed = int.from_bytes(hmac.new(GAME_SECRET.encode(), day_key, hashlib.sha256).digest()[:4], "big") or 1
    else:
        seed = secrets.randbelow(0xFFFFFFFF - 1) + 1
    phrase_index = phrase_index_for(seed)
    max_time, max_earned = round_limits(level, PHRASES[phrase_index], is_daily)
    timestamp = now_ms()
    round_id = str(uuid.uuid4())
    # A few seconds of transport grace; game scoring still uses max_time.
    expires_at = timestamp + (max_time + 8) * 1000
    connection.execute(
        """INSERT INTO rounds
           (id,player_id,seed,phrase_index,level,is_daily,max_earned,started_at,expires_at)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (round_id, str(body["id"]), seed, phrase_index, level, int(is_daily), max_earned, timestamp, expires_at),
    )
    connection.execute(
        "UPDATE presence SET seen_at=? WHERE player_id=?", (timestamp, str(body["id"]))
    )
    return {
        "ok": True,
        "round": {
            "id": round_id,
            "seed": seed,
            "startedAt": timestamp,
            "expiresAt": expires_at,
            "maxTime": max_time,
        },
    }, 200


def submit(connection: sqlite3.Connection, body: dict) -> tuple[dict, int]:
    if not authorized(body.get("id"), body.get("token")):
        return {"ok": False, "error": "unauthorized"}, 401
    try:
        earned, level = round(float(body.get("earned"))), round(float(body.get("level")))
    except (TypeError, ValueError):
        return {"ok": False, "error": "invalid_score"}, 400
    round_id, player_id = str(body.get("roundId") or ""), str(body["id"])
    if not re.fullmatch(r"[a-f0-9-]{30,40}", round_id, re.I):
        return {"ok": False, "error": "invalid_round"}, 400
    timestamp = now_ms()
    # Serialize the short scoring transaction so two simultaneous submissions
    # cannot both pass the duplicate-round check.
    connection.execute("BEGIN IMMEDIATE")
    game_round = connection.execute(
        "SELECT * FROM rounds WHERE id=? AND player_id=?", (round_id, player_id)
    ).fetchone()
    if not game_round:
        return {"ok": False, "error": "round_not_started"}, 409
    if game_round["submitted_at"] is not None:
        return {"ok": False, "error": "duplicate_round"}, 409
    if timestamp > game_round["expires_at"] or timestamp - game_round["started_at"] < 700:
        return {"ok": False, "error": "invalid_round_time"}, 409
    if level != game_round["level"] or earned < 10 or earned > game_round["max_earned"]:
        return {"ok": False, "error": "invalid_score"}, 400
    player = connection.execute("SELECT * FROM players WHERE id=?", (player_id,)).fetchone()
    if not player:
        return {"ok": False, "error": "player_not_found"}, 404
    if timestamp - player["last_submit_at"] < 900:
        return {"ok": False, "error": "too_fast"}, 429
    cup = cup_at(timestamp)
    try:
        connection.execute(
            """UPDATE players SET score=score+?, level=MAX(level,?), wins=wins+1,
               last_submit_at=?, updated_at=? WHERE id=?""",
            (earned, level, timestamp, timestamp, player_id),
        )
        connection.execute(
            "UPDATE rounds SET submitted_at=?, earned=? WHERE id=? AND submitted_at IS NULL",
            (timestamp, earned, round_id),
        )
        connection.execute(
            "INSERT INTO receipts(player_id,round_id,created_at) VALUES(?,?,?)",
            (player_id, round_id, timestamp),
        )
        connection.execute(
            """INSERT INTO tournament_scores(cup_id,player_id,name,avatar,score,wins,updated_at)
               VALUES(?,?,?,?,?,1,?)
               ON CONFLICT(cup_id,player_id) DO UPDATE SET
                 name=excluded.name, avatar=excluded.avatar,
                 score=tournament_scores.score+excluded.score,
                 wins=tournament_scores.wins+1, updated_at=excluded.updated_at""",
            (cup["id"], player_id, player["name"], player["avatar"], earned, timestamp),
        )
        connection.execute(
            """INSERT INTO presence(player_id,seen_at) VALUES(?,?)
               ON CONFLICT(player_id) DO UPDATE SET seen_at=excluded.seen_at""",
            (player_id, timestamp),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    score = connection.execute("SELECT score FROM players WHERE id=?", (player_id,)).fetchone()[0]
    cup_score = connection.execute(
        "SELECT score FROM tournament_scores WHERE cup_id=? AND player_id=?",
        (cup["id"], player_id),
    ).fetchone()[0]
    return {"ok": True, "score": score, "tournamentScore": cup_score}, 200


def response(start_response, payload: dict, status_code: int = 200):
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    statuses = {200: "200 OK", 204: "204 No Content", 400: "400 Bad Request", 401: "401 Unauthorized",
                404: "404 Not Found", 405: "405 Method Not Allowed", 409: "409 Conflict",
                413: "413 Payload Too Large", 429: "429 Too Many Requests", 500: "500 Internal Server Error"}
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(raw))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
    ]
    if ALLOWED_ORIGIN:
        headers.append(("Access-Control-Allow-Origin", ALLOWED_ORIGIN))
        headers.append(("Vary", "Origin"))
    start_response(statuses.get(status_code, f"{status_code} Error"), headers)
    return [raw]


def application(environ, start_response):
    if environ.get("PATH_INFO") != "/api/online":
        return response(start_response, {"ok": False, "error": "not_found"}, 404)
    if not GAME_SECRET or len(GAME_SECRET) < 24:
        return response(start_response, {"ok": False, "error": "server_not_configured"}, 500)
    method = environ.get("REQUEST_METHOD", "GET").upper()
    if method == "OPTIONS":
        start_response("204 No Content", [("Content-Length", "0")])
        return [b""]
    try:
        with db_connect() as connection:
            if method == "GET":
                player_id = parse_qs(environ.get("QUERY_STRING", "")).get("player", [""])[0]
                return response(start_response, public_state(connection, player_id))
            if method != "POST":
                return response(start_response, {"ok": False, "error": "method_not_allowed"}, 405)
            length = int(environ.get("CONTENT_LENGTH") or 0)
            if length > 16_384:
                return response(start_response, {"ok": False, "error": "payload_too_large"}, 413)
            body = json.loads(environ["wsgi.input"].read(length or 0) or b"{}")
            action = body.get("action")
            handlers = {"register": register, "heartbeat": heartbeat, "start": start_round, "submit": submit}
            if action not in handlers:
                return response(start_response, {"ok": False, "error": "unknown_action"}, 400)
            payload, code = handlers[action](connection, body)
            return response(start_response, payload, code)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return response(start_response, {"ok": False, "error": "invalid_request"}, 400)
    except Exception as error:
        print(f"online backend failed: {error!r}", flush=True)
        return response(start_response, {"ok": False, "error": "server_error"}, 500)


init_db()
