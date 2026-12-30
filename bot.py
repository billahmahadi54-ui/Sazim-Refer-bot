import os
import json
import html
import time
import hashlib
import sqlite3
import logging
import threading
from datetime import datetime, timezone, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
import requests
import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException

# ==========================================
# কনফিগারেশন (এনএক্স ডার্ক™ রেফার ও আয় বট)
# ==========================================
BOT_TOKEN = os.environ.get(
    "BOT_TOKEN", "9043280595:AAH47WdlWCCoY-Hzr1flAgd2EajIxE6oyyA"
).strip()

ADMIN_ID = 5451749892
ADMIN_IDS = {5451749892}
ADMIN_USERNAMES = {
    "nx_drk_onr",
    "habibur_trader0",
    "trader_sazim_top",
}
SUPPORT_USERNAME = "@HABIBUR_TRADER0"

SECRET_ADMIN_COMMAND = "/admn22110"
CODE_VERSION = os.environ.get("BOT_CODE_VERSION", "v2026.12.30-banner-share").strip()

# কাস্টম রেফার ব্যানার ও শেয়ার ল্যান্ডিং পেজ (ঐচ্ছিক)
REFER_BANNER_URL = os.environ.get(
    "REFER_BANNER_URL",
    "https://i.ibb.co.com/zW6Njn9k/file-000000001f5c92119c0dc3290312f96d.png",
).strip()
# উদাহরণ: https://your-site.github.io/share.html  (থাকলে ?ref=UID ও ?bot=USERNAME যুক্ত হবে)
SHARE_LANDING_URL = os.environ.get("SHARE_LANDING_URL", "").strip()

# টাকা ভিত্তিক পুরস্কার সেটিংস
REFER_REWARD_TAKA = 2.0
WELCOME_BONUS_TAKA = 2.0
DAILY_BONUS_TAKA = 1.0
MIN_WITHDRAW_TAKA = 20.0

# একই ডিভাইসে সেলফ-রেফার অটো ব্যান
SAME_DEVICE_SELF_REFER_BAN = True
MAX_ACCOUNTS_PER_DEVICE_FOR_REFER = 1

# চ্যানেল ভেরিফিকেশন (বট অবশ্যই চ্যানেলে অ্যাডমিন থাকতে হবে)
FORCE_CHANNEL_URL = "https://t.me/+sfkY0vJed_dhNWZl"
FORCE_CHANNEL_ID = os.environ.get("FORCE_CHANNEL_ID", "").strip()
ENABLE_CHANNEL_LOCK = True
PRIVATE_CHANNEL_MODE = True

DHAKA_TZ = timezone(timedelta(hours=6))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "refer_earn_taka.db")
DB_FILE = os.environ.get("DB_FILE", DEFAULT_DB_PATH)
LEGACY_STATE_FILE = os.environ.get(
    "STATE_FILE", os.path.join(BASE_DIR, "refer_earn_taka_state.json")
)

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

HTTP_SESSION = requests.Session()
HTTP_SESSION.headers.update({"Connection": "keep-alive"})

bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=24)
BOT_USERNAME_CACHE = None


def esc(val):
    return html.escape(str(val if val is not None else ""))


def fmt_taka(amount):
    return f"৳{float(amount):.2f}"


def get_dhaka_date_str():
    return datetime.now(DHAKA_TZ).strftime("%Y-%m-%d")


def is_admin_user(user, username_override=None):
    if user is None:
        return False
    uid = getattr(user, "id", None)
    uname = (
        username_override
        if username_override is not None
        else (getattr(user, "username", None) or "")
    ).strip().lstrip("@").lower()
    if uname and uname in ADMIN_USERNAMES:
        return True
    try:
        if uid is not None and (int(uid) in ADMIN_IDS or int(uid) == int(ADMIN_ID)):
            return True
    except (ValueError, TypeError):
        pass
    return False


def format_user_display_name(user):
    if not user:
        return "সদস্য ✨"
    first = (getattr(user, "first_name", None) or "").strip()
    last = (getattr(user, "last_name", None) or "").strip()
    username = (getattr(user, "username", None) or "").strip().lstrip("@")
    full_name = f"{first} {last}".strip()
    if username and full_name:
        return f"@{username} ({full_name})"
    if username:
        return f"@{username}"
    if full_name:
        return full_name
    return f"ব্যবহারকারী {getattr(user, 'id', '')}".strip()


def get_bot_username():
    global BOT_USERNAME_CACHE
    if BOT_USERNAME_CACHE:
        return BOT_USERNAME_CACHE
    try:
        me = bot.get_me()
        if me and getattr(me, "username", None):
            BOT_USERNAME_CACHE = str(me.username).strip().lstrip("@")
            return BOT_USERNAME_CACHE
    except Exception:
        pass
    return "YourBotUsername"


def build_refer_link(user_id):
    return f"https://t.me/{get_bot_username()}?start=ref_{int(user_id)}"


def build_share_preview_link(user_id):
    bot_user = get_bot_username()
    with state_lock:
        base_url = SHARE_LANDING_URL.strip()
    if not base_url:
        return build_refer_link(user_id)
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}ref={int(user_id)}&bot={bot_user}"


def build_device_fingerprint(user):
    if not user:
        return "dev_unknown"
    lang = (getattr(user, "language_code", None) or "").strip().lower()
    is_prem = "1" if getattr(user, "is_premium", False) else "0"
    uname = (getattr(user, "username", None) or "").strip().lower()
    raw = f"{lang}|{is_prem}|{uname[:2]}"
    return "dev_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def reset_webhook_cleanly():
    try:
        bot.delete_webhook(drop_pending_updates=False)
    except Exception:
        try:
            bot.remove_webhook()
        except Exception:
            pass


# ==========================================
# বাটন ও দ্রুত মেসেজ ফাংশন
# ==========================================
def get_main_reply_keyboard():
    return {
        "keyboard": [
            [
                {"text": "🤝✨ রেফার ও আয়", "style": "success"},
                {"text": "💼💎 আমার ওয়ালেট", "style": "primary"},
            ],
            [
                {"text": "🎁🔥 দৈনিক বোনাস", "style": "success"},
                {"text": "💸🚀 উত্তোলন", "style": "danger"},
            ],
            [
                {"text": "🎧💬 সাপোর্ট", "style": "primary"},
            ],
        ],
        "resize_keyboard": True,
    }


def _strip_button_styles(markup_dict):
    if not isinstance(markup_dict, dict):
        return markup_dict
    cleaned = dict(markup_dict)
    for row_key in ("keyboard", "inline_keyboard"):
        if row_key in cleaned and isinstance(cleaned[row_key], list):
            cleaned[row_key] = [
                [{k: v for k, v in btn.items() if k != "style"} for btn in row]
                for row in cleaned[row_key]
            ]
    return cleaned


def send_styled_message(
    chat_id,
    text,
    reply_markup=None,
    parse_mode="HTML",
    reply_to_message_id=None,
):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    rm = reply_markup.to_dict() if hasattr(reply_markup, "to_dict") else reply_markup
    payload = {"chat_id": chat_id, "text": text}
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if reply_to_message_id:
        payload["reply_to_message_id"] = int(reply_to_message_id)
    if rm is not None:
        payload["reply_markup"] = rm

    try:
        resp = HTTP_SESSION.post(url, json=payload, timeout=6)
        data = resp.json() if resp.content else {}
        if data.get("ok"):
            return True
        if isinstance(payload.get("reply_markup"), dict):
            payload["reply_markup"] = _strip_button_styles(payload["reply_markup"])
            resp2 = HTTP_SESSION.post(url, json=payload, timeout=6)
            if (resp2.json() if resp2.content else {}).get("ok"):
                return True
        if parse_mode:
            plain = (
                text.replace("<b>", "")
                .replace("</b>", "")
                .replace("<i>", "")
                .replace("</i>", "")
                .replace("<code>", "")
                .replace("</code>", "")
            )
            payload["text"] = plain
            payload.pop("parse_mode", None)
            resp3 = HTTP_SESSION.post(url, json=payload, timeout=6)
            return bool((resp3.json() if resp3.content else {}).get("ok"))
    except Exception as e:
        logging.warning(f"send_styled_message error for {chat_id}: {e}")
    return False


def send_refer_banner_card(chat_id, uid, reply_to_message_id=None):
    link = build_refer_link(uid)
    share_link = build_share_preview_link(uid)
    with state_lock:
        refs = user_refer_count.get(uid, 0)
        banner_url = REFER_BANNER_URL.strip()

    caption = (
        "<b>🤝🔥 রেফার ও আয় (ব্যানার কার্ড)</b>\n\n"
        f"• <b>প্রতি রেফার বোনাস:</b> <code>{esc(fmt_taka(REFER_REWARD_TAKA))}</code>\n\n"
        f"• <b>মোট রেফার:</b> <code>{refs}</code>\n\n"
        "• <b>সেলফ-রেফার নিয়ম:</b> <b>একই ফোনে ২য় অ্যাকাউন্ট হলে অটো ব্যান</b>\n\n"
        f"• <b>সরাসরি রেফার লিংক:</b> <code>{esc(link)}</code>\n\n"
        f"• <b>ওয়ালপেপার শেয়ার লিংক:</b> <code>{esc(share_link)}</code>"
    )
    markup = {
        "inline_keyboard": [
            [{"text": "🚀✨ বট লঞ্চ করুন", "url": link, "style": "success"}],
            [{"text": "📢✨ চ্যানেল", "url": FORCE_CHANNEL_URL, "style": "primary"}],
        ]
    }

    if banner_url:
        try:
            resp = HTTP_SESSION.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                json={
                    "chat_id": chat_id,
                    "photo": banner_url,
                    "caption": caption,
                    "parse_mode": "HTML",
                    "reply_markup": markup,
                    **({"reply_to_message_id": int(reply_to_message_id)} if reply_to_message_id else {}),
                },
                timeout=10,
            )
            if (resp.json() if resp.content else {}).get("ok"):
                return True
        except Exception as e:
            logging.warning(f"send_refer_banner_card photo error: {e}")

    return send_styled_message(
        chat_id,
        caption,
        reply_markup=markup,
        reply_to_message_id=reply_to_message_id,
    )


def edit_styled_message(chat_id, message_id, text, reply_markup=None, parse_mode="HTML"):
    if not chat_id or not message_id:
        return send_styled_message(chat_id, text, reply_markup=reply_markup, parse_mode=parse_mode)
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText"
    rm = reply_markup.to_dict() if hasattr(reply_markup, "to_dict") else reply_markup
    payload = {"chat_id": chat_id, "message_id": int(message_id), "text": text}
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if rm is not None:
        payload["reply_markup"] = rm
    try:
        resp = HTTP_SESSION.post(url, json=payload, timeout=6)
        data = resp.json() if resp.content else {}
        if data.get("ok") or "message is not modified" in str(data.get("description") or "").lower():
            return True
        if isinstance(payload.get("reply_markup"), dict):
            payload["reply_markup"] = _strip_button_styles(payload["reply_markup"])
            resp2 = HTTP_SESSION.post(url, json=payload, timeout=6)
            data2 = resp2.json() if resp2.content else {}
            if data2.get("ok") or "message is not modified" in str(data2.get("description") or "").lower():
                return True
    except Exception:
        pass
    return send_styled_message(chat_id, text, reply_markup=reply_markup, parse_mode=parse_mode)


def with_back_button(markup_dict, back_callback="adm_panel", back_text="⬅️✨ পেছনে যান"):
    base = dict(markup_dict) if isinstance(markup_dict, dict) else {}
    rows = [list(r) for r in base.get("inline_keyboard", [])]
    rows.append([{"text": back_text, "callback_data": back_callback, "style": "danger"}])
    base["inline_keyboard"] = rows
    return base


# ==========================================
# ২৪/৭ ওয়েব সার্ভার ও কিপ-অ্যালাইভ
# ==========================================
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"NX DARK Taka Refer & Earn Bot 24/7 Online.")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        pass


def start_web_server():
    port = int(os.environ.get("PORT", 10000))
    try:
        server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
        logging.info(f"24/7 Health-check server listening on port {port}")
        server.serve_forever()
    except Exception as e:
        logging.error(f"Web server error: {e}")


def start_self_keepalive():
    port = int(os.environ.get("PORT", 10000))
    external_url = (os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    target_url = f"{external_url}/" if external_url else f"http://127.0.0.1:{port}/"
    time.sleep(10)
    while True:
        try:
            HTTP_SESSION.get(target_url, timeout=8)
        except Exception:
            pass
        time.sleep(120)


# ==========================================
# SQLITE স্থায়ী স্টোরেজ (WAL + তাৎক্ষণিক সেভ)
# ==========================================
state_lock = threading.Lock()
db_conn = None

all_known_users = set()
verified_users = set()
join_requested_users = set()
banned_users = {}

for aid in ADMIN_IDS:
    all_known_users.add(int(aid))
    verified_users.add(int(aid))

user_display_names = {}
user_usernames = {}
user_balance_taka = {}
user_refer_count = {}
user_earned_taka = {}
user_daily_claim_date = {}
user_device_map = {}
device_accounts = {}

pending_referrer_of = {}
rewarded_referrals = set()

withdraw_sessions = {}
pending_withdraws = {}
withdraw_counter = 0
admin_input_sessions = {}


def init_db():
    global db_conn
    parent = os.path.dirname(DB_FILE)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(DB_FILE, check_same_thread=False, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            k TEXT PRIMARY KEY,
            v TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS users (
            uid INTEGER PRIMARY KEY,
            display_name TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            balance_taka REAL NOT NULL DEFAULT 0.0,
            earned_taka REAL NOT NULL DEFAULT 0.0,
            refer_count INTEGER NOT NULL DEFAULT 0,
            daily_claim_date TEXT NOT NULL DEFAULT '',
            device_id TEXT NOT NULL DEFAULT '',
            verified INTEGER NOT NULL DEFAULT 0,
            join_requested INTEGER NOT NULL DEFAULT 0,
            banned_reason TEXT NOT NULL DEFAULT '',
            banned_at TEXT NOT NULL DEFAULT '',
            pending_referrer INTEGER DEFAULT NULL,
            rewarded_refer INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS device_accounts (
            device_id TEXT NOT NULL,
            uid INTEGER NOT NULL,
            PRIMARY KEY (device_id, uid)
        );
        CREATE TABLE IF NOT EXISTS withdraws (
            wid TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            user_name TEXT NOT NULL,
            method TEXT NOT NULL,
            number TEXT NOT NULL,
            taka REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
        );
        """
    )
    conn.commit()
    db_conn = conn


def _set_meta(conn, k, v):
    conn.execute(
        "INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
        (str(k), json.dumps(v, ensure_ascii=False)),
    )


def persist_user_row(uid):
    uid = int(uid)
    if db_conn is None:
        return
    with state_lock:
        b = banned_users.get(uid) or {}
        row = (
            uid,
            user_display_names.get(uid, f"ব্যবহারকারী {uid}"),
            user_usernames.get(uid, ""),
            float(user_balance_taka.get(uid, 0.0)),
            float(user_earned_taka.get(uid, 0.0)),
            int(user_refer_count.get(uid, 0)),
            str(user_daily_claim_date.get(uid, "")),
            str(user_device_map.get(uid, "")),
            1 if uid in verified_users else 0,
            1 if uid in join_requested_users else 0,
            str(b.get("reason", "")),
            str(b.get("banned_at", "")),
            int(pending_referrer_of[uid]) if uid in pending_referrer_of else None,
            1 if uid in rewarded_referrals else 0,
        )
        dev_id = user_device_map.get(uid, "")
        try:
            db_conn.execute(
                """
                INSERT INTO users(
                    uid, display_name, username, balance_taka, earned_taka,
                    refer_count, daily_claim_date, device_id, verified,
                    join_requested, banned_reason, banned_at, pending_referrer, rewarded_refer
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(uid) DO UPDATE SET
                    display_name=excluded.display_name,
                    username=excluded.username,
                    balance_taka=excluded.balance_taka,
                    earned_taka=excluded.earned_taka,
                    refer_count=excluded.refer_count,
                    daily_claim_date=excluded.daily_claim_date,
                    device_id=excluded.device_id,
                    verified=excluded.verified,
                    join_requested=excluded.join_requested,
                    banned_reason=excluded.banned_reason,
                    banned_at=excluded.banned_at,
                    pending_referrer=excluded.pending_referrer,
                    rewarded_refer=excluded.rewarded_refer
                """,
                row,
            )
            if dev_id:
                db_conn.execute(
                    "INSERT OR IGNORE INTO device_accounts(device_id, uid) VALUES(?, ?)",
                    (dev_id, uid),
                )
            db_conn.commit()
        except Exception as e:
            logging.warning(f"persist_user_row error for {uid}: {e}")


def persist_withdraw_row(wid, w_data=None, status="pending"):
    if db_conn is None:
        return
    with state_lock:
        try:
            if w_data is None:
                db_conn.execute("DELETE FROM withdraws WHERE wid=?", (wid,))
            else:
                db_conn.execute(
                    """
                    INSERT INTO withdraws(wid, user_id, user_name, method, number, taka, status)
                    VALUES(?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(wid) DO UPDATE SET status=excluded.status
                    """,
                    (
                        wid,
                        int(w_data["user_id"]),
                        str(w_data["user_name"]),
                        str(w_data["method"]),
                        str(w_data["number"]),
                        float(w_data["taka"]),
                        status,
                    ),
                )
            _set_meta(db_conn, "withdraw_counter", int(withdraw_counter))
            db_conn.commit()
        except Exception as e:
            logging.warning(f"persist_withdraw_row error for {wid}: {e}")


def save_state(make_backup=False):
    if db_conn is None:
        return
    with state_lock:
        try:
            settings_obj = {
                "support_username": SUPPORT_USERNAME,
                "refer_banner_url": REFER_BANNER_URL,
                "share_landing_url": SHARE_LANDING_URL,
                "refer_reward_taka": REFER_REWARD_TAKA,
                "welcome_bonus_taka": WELCOME_BONUS_TAKA,
                "daily_bonus_taka": DAILY_BONUS_TAKA,
                "min_withdraw_taka": MIN_WITHDRAW_TAKA,
                "same_device_self_refer_ban": SAME_DEVICE_SELF_REFER_BAN,
                "max_accounts_per_device_for_refer": MAX_ACCOUNTS_PER_DEVICE_FOR_REFER,
                "force_channel_url": FORCE_CHANNEL_URL,
                "force_channel_id": FORCE_CHANNEL_ID,
                "enable_channel_lock": ENABLE_CHANNEL_LOCK,
                "private_channel_mode": PRIVATE_CHANNEL_MODE,
            }
            _set_meta(db_conn, "settings", settings_obj)
            _set_meta(db_conn, "withdraw_counter", int(withdraw_counter))
            for uid in all_known_users:
                b = banned_users.get(uid) or {}
                db_conn.execute(
                    """
                    INSERT INTO users(
                        uid, display_name, username, balance_taka, earned_taka,
                        refer_count, daily_claim_date, device_id, verified,
                        join_requested, banned_reason, banned_at, pending_referrer, rewarded_refer
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(uid) DO UPDATE SET
                        display_name=excluded.display_name,
                        username=excluded.username,
                        balance_taka=excluded.balance_taka,
                        earned_taka=excluded.earned_taka,
                        refer_count=excluded.refer_count,
                        daily_claim_date=excluded.daily_claim_date,
                        device_id=excluded.device_id,
                        verified=excluded.verified,
                        join_requested=excluded.join_requested,
                        banned_reason=excluded.banned_reason,
                        banned_at=excluded.banned_at,
                        pending_referrer=excluded.pending_referrer,
                        rewarded_refer=excluded.rewarded_refer
                    """,
                    (
                        int(uid),
                        user_display_names.get(uid, f"ব্যবহারকারী {uid}"),
                        user_usernames.get(uid, ""),
                        float(user_balance_taka.get(uid, 0.0)),
                        float(user_earned_taka.get(uid, 0.0)),
                        int(user_refer_count.get(uid, 0)),
                        str(user_daily_claim_date.get(uid, "")),
                        str(user_device_map.get(uid, "")),
                        1 if uid in verified_users else 0,
                        1 if uid in join_requested_users else 0,
                        str(b.get("reason", "")),
                        str(b.get("banned_at", "")),
                        int(pending_referrer_of[uid]) if uid in pending_referrer_of else None,
                        1 if uid in rewarded_referrals else 0,
                    ),
                )
            for dev_id, uids in device_accounts.items():
                for u in uids:
                    db_conn.execute(
                        "INSERT OR IGNORE INTO device_accounts(device_id, uid) VALUES(?, ?)",
                        (str(dev_id), int(u)),
                    )
            db_conn.commit()
            if make_backup:
                bak_path = f"{DB_FILE}.bak"
                bak_conn = sqlite3.connect(bak_path)
                db_conn.backup(bak_conn)
                bak_conn.close()
        except Exception as e:
            logging.warning(f"save_state error: {e}")


def _import_legacy_json_if_empty():
    if db_conn is None:
        return
    cnt = db_conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if cnt > 0:
        return
    data = None
    for path in (LEGACY_STATE_FILE, f"{LEGACY_STATE_FILE}.bak"):
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    data = loaded
                    break
            except Exception:
                pass
    if not data:
        return
    try:
        with state_lock:
            for u in data.get("all_known_users", []):
                all_known_users.add(int(u))
            for u in data.get("verified_users", []):
                verified_users.add(int(u))
            for u in data.get("join_requested_users", []):
                join_requested_users.add(int(u))
            for k, v in data.get("banned_users", {}).items():
                banned_users[int(k)] = v
            for k, v in data.get("user_display_names", {}).items():
                user_display_names[int(k)] = v
            for k, v in data.get("user_usernames", {}).items():
                user_usernames[int(k)] = v
            for k, v in data.get("user_balance_taka", {}).items():
                user_balance_taka[int(k)] = float(v)
            for k, v in data.get("user_refer_count", {}).items():
                user_refer_count[int(k)] = int(v)
            for k, v in data.get("user_earned_taka", {}).items():
                user_earned_taka[int(k)] = float(v)
            for k, v in data.get("user_daily_claim_date", {}).items():
                user_daily_claim_date[int(k)] = str(v)
            for k, v in data.get("user_device_map", {}).items():
                user_device_map[int(k)] = str(v)
            for k, v in data.get("pending_referrer_of", {}).items():
                pending_referrer_of[int(k)] = int(v)
            for u in data.get("rewarded_referrals", []):
                rewarded_referrals.add(int(u))
            pending_withdraws.update(data.get("pending_withdraws", {}))
        save_state(make_backup=True)
    except Exception as e:
        logging.warning(f"legacy import error: {e}")


def load_state():
    global SUPPORT_USERNAME, REFER_BANNER_URL, SHARE_LANDING_URL
    global REFER_REWARD_TAKA, WELCOME_BONUS_TAKA, DAILY_BONUS_TAKA, MIN_WITHDRAW_TAKA
    global SAME_DEVICE_SELF_REFER_BAN, MAX_ACCOUNTS_PER_DEVICE_FOR_REFER
    global FORCE_CHANNEL_URL, FORCE_CHANNEL_ID, ENABLE_CHANNEL_LOCK, PRIVATE_CHANNEL_MODE
    global withdraw_counter

    init_db()
    _import_legacy_json_if_empty()

    if db_conn is None:
        return
    try:
        with state_lock:
            row = db_conn.execute("SELECT v FROM meta WHERE k='settings'").fetchone()
            if row:
                sett = json.loads(row[0])
                if sett.get("support_username"):
                    su = str(sett["support_username"]).strip()
                    SUPPORT_USERNAME = su if su.startswith("@") else f"@{su}"
                if sett.get("refer_banner_url"):
                    REFER_BANNER_URL = str(sett["refer_banner_url"]).strip()
                if "share_landing_url" in sett:
                    SHARE_LANDING_URL = str(sett["share_landing_url"] or "").strip()
                if sett.get("refer_reward_taka") is not None:
                    REFER_REWARD_TAKA = float(sett["refer_reward_taka"])
                if sett.get("welcome_bonus_taka") is not None:
                    WELCOME_BONUS_TAKA = float(sett["welcome_bonus_taka"])
                if sett.get("daily_bonus_taka") is not None:
                    DAILY_BONUS_TAKA = float(sett["daily_bonus_taka"])
                if sett.get("min_withdraw_taka") is not None:
                    MIN_WITHDRAW_TAKA = float(sett["min_withdraw_taka"])
                if "same_device_self_refer_ban" in sett:
                    SAME_DEVICE_SELF_REFER_BAN = bool(sett["same_device_self_refer_ban"])
                if sett.get("max_accounts_per_device_for_refer") is not None:
                    MAX_ACCOUNTS_PER_DEVICE_FOR_REFER = int(sett["max_accounts_per_device_for_refer"])
                if sett.get("force_channel_url"):
                    FORCE_CHANNEL_URL = str(sett["force_channel_url"]).strip()
                if "force_channel_id" in sett:
                    FORCE_CHANNEL_ID = str(sett["force_channel_id"] or "").strip()
                if "enable_channel_lock" in sett:
                    ENABLE_CHANNEL_LOCK = bool(sett["enable_channel_lock"])
                if "private_channel_mode" in sett:
                    PRIVATE_CHANNEL_MODE = bool(sett["private_channel_mode"])

            wc_row = db_conn.execute("SELECT v FROM meta WHERE k='withdraw_counter'").fetchone()
            if wc_row:
                withdraw_counter = int(json.loads(wc_row[0]))

            cur = db_conn.execute(
                """
                SELECT uid, display_name, username, balance_taka, earned_taka,
                       refer_count, daily_claim_date, device_id, verified,
                       join_requested, banned_reason, banned_at, pending_referrer, rewarded_refer
                FROM users
                """
            )
            for r in cur.fetchall():
                uid = int(r[0])
                all_known_users.add(uid)
                user_display_names[uid] = r[1]
                if r[2]:
                    user_usernames[uid] = r[2]
                user_balance_taka[uid] = float(r[3])
                user_earned_taka[uid] = float(r[4])
                user_refer_count[uid] = int(r[5])
                if r[6]:
                    user_daily_claim_date[uid] = r[6]
                if r[7]:
                    user_device_map[uid] = r[7]
                if r[8]:
                    verified_users.add(uid)
                if r[9]:
                    join_requested_users.add(uid)
                if r[10]:
                    banned_users[uid] = {"reason": r[10], "banned_at": r[11]}
                if r[12] is not None:
                    pending_referrer_of[uid] = int(r[12])
                if r[13]:
                    rewarded_referrals.add(uid)

            for dev_id, uid in db_conn.execute("SELECT device_id, uid FROM device_accounts").fetchall():
                lst = device_accounts.setdefault(str(dev_id), [])
                if int(uid) not in lst:
                    lst.append(int(uid))

            for wid, uid, uname, method, num, taka in db_conn.execute(
                "SELECT wid, user_id, user_name, method, number, taka FROM withdraws WHERE status='pending'"
            ).fetchall():
                pending_withdraws[str(wid)] = {
                    "wid": str(wid),
                    "user_id": int(uid),
                    "user_name": str(uname),
                    "method": str(method),
                    "number": str(num),
                    "taka": float(taka),
                }
    except Exception as e:
        logging.warning(f"load_state error: {e}")


load_state()
save_state(make_backup=True)


# ==========================================
# ইউজার, ব্যান ও চ্যানেল ভেরিফিকেশন
# ==========================================
def ensure_user(uid):
    uid = int(uid)
    changed = False
    with state_lock:
        if uid not in all_known_users:
            all_known_users.add(uid)
            changed = True
        user_balance_taka.setdefault(uid, 0.0)
        user_refer_count.setdefault(uid, 0)
        user_earned_taka.setdefault(uid, 0.0)
        user_display_names.setdefault(uid, f"ব্যবহারকারী {uid}")
    if changed:
        persist_user_row(uid)


def register_user(user):
    if not user or not getattr(user, "id", None):
        return False
    uid = int(user.id)
    disp = format_user_display_name(user)
    uname = (getattr(user, "username", None) or "").strip().lstrip("@")
    dev_id = build_device_fingerprint(user)
    is_new = False

    with state_lock:
        if uid not in all_known_users:
            is_new = True
            all_known_users.add(uid)
            user_balance_taka[uid] = float(WELCOME_BONUS_TAKA)
            user_earned_taka[uid] = float(WELCOME_BONUS_TAKA)
        else:
            user_balance_taka.setdefault(uid, 0.0)
            user_earned_taka.setdefault(uid, 0.0)
        user_refer_count.setdefault(uid, 0)
        user_display_names[uid] = disp
        user_device_map[uid] = dev_id
        acc_list = device_accounts.setdefault(dev_id, [])
        if uid not in acc_list:
            acc_list.append(uid)
        if uname:
            user_usernames[uid] = uname
        if is_admin_user(user):
            verified_users.add(uid)

    persist_user_row(uid)
    return is_new


def get_user_name(uid):
    with state_lock:
        return user_display_names.get(int(uid), f"ব্যবহারকারী {int(uid)}")


def get_ban_info(user):
    if not user or not getattr(user, "id", None) or is_admin_user(user):
        return None
    with state_lock:
        info = banned_users.get(int(user.id))
        return dict(info) if info else None


def ban_user_internal(target_uid, reason):
    target_uid = int(target_uid)
    with state_lock:
        banned_users[target_uid] = {
            "reason": reason,
            "banned_at": datetime.now(DHAKA_TZ).strftime("%Y-%m-%d %H:%M"),
        }
    persist_user_row(target_uid)
    send_styled_message(
        target_uid,
        "<b>🚫⚠️ আপনার অ্যাকাউন্ট ব্যান করা হয়েছে</b>\n\n"
        f"• <b>কারণ:</b> <code>{esc(reason)}</code>\n\n"
        f"• <b>সাপোর্ট:</b> {esc(SUPPORT_USERNAME)}",
    )


def guard_not_banned(msg_or_call, is_callback=False):
    user = getattr(msg_or_call, "from_user", None)
    info = get_ban_info(user)
    if not info:
        return True
    reason = info.get("reason") or "নিয়ম লঙ্ঘন"
    txt = (
        "<b>🚫⚠️ আপনার অ্যাকাউন্ট স্থগিত করা হয়েছে</b>\n\n"
        f"• <b>কারণ:</b> <code>{esc(reason)}</code>\n\n"
        f"• <b>সাপোর্ট:</b> {esc(SUPPORT_USERNAME)}"
    )
    if is_callback:
        try:
            bot.answer_callback_query(msg_or_call.id, f"🚫 ব্যান: {reason}", show_alert=True)
        except Exception:
            pass
        if msg_or_call.message:
            edit_styled_message(msg_or_call.message.chat.id, msg_or_call.message.message_id, txt)
    else:
        send_styled_message(msg_or_call.chat.id, txt, reply_to_message_id=msg_or_call.message_id)
    return False


def is_bot_channel_admin():
    with state_lock:
        ch_id = FORCE_CHANNEL_ID.strip()
    if not ch_id:
        return False, "no_channel_id"
    try:
        me = bot.get_me()
        member = bot.get_chat_member(ch_id, int(me.id))
        status = getattr(member, "status", "")
        if status in ("administrator", "creator"):
            return True, "ok"
        return False, "not_admin"
    except Exception as e:
        logging.warning(f"Bot channel admin check failed: {e}")
        return False, "check_failed"


def check_channel_membership_status(user_obj_or_id):
    if hasattr(user_obj_or_id, "id") or hasattr(user_obj_or_id, "username"):
        if is_admin_user(user_obj_or_id):
            return "verified"
        uid = int(user_obj_or_id.id)
    else:
        uid = int(user_obj_or_id)
        if uid in ADMIN_IDS or uid == int(ADMIN_ID):
            return "verified"

    with state_lock:
        lock_on = bool(ENABLE_CHANNEL_LOCK)
        priv_mode = bool(PRIVATE_CHANNEL_MODE)
        ch_id = FORCE_CHANNEL_ID.strip()
        requested = uid in join_requested_users

    if not lock_on:
        return "verified"

    bot_is_admin, _ = is_bot_channel_admin()
    if not bot_is_admin:
        return "bot_not_admin"

    try:
        member = bot.get_chat_member(ch_id, uid)
        status = getattr(member, "status", "")
        if status in ("creator", "administrator", "member") or (
            status == "restricted" and getattr(member, "is_member", False)
        ):
            with state_lock:
                verified_users.add(uid)
                join_requested_users.discard(uid)
            persist_user_row(uid)
            return "verified"
        if priv_mode and requested:
            return "pending_review"
        return "not_joined"
    except Exception:
        if priv_mode and requested:
            return "pending_review"
        return "not_joined"


def get_lock_markup():
    return {
        "inline_keyboard": [
            [{"text": "📢✨ চ্যানেলে জয়েন / রিকোয়েস্ট দিন", "url": FORCE_CHANNEL_URL, "style": "primary"}],
            [{"text": "✅🔥 মেম্বারশিপ যাচাই করুন", "callback_data": "verify_join", "style": "success"}],
        ]
    }


def check_access(msg_or_call, is_callback=False):
    if not guard_not_banned(msg_or_call, is_callback=is_callback):
        return False
    user = getattr(msg_or_call, "from_user", None)
    register_user(user)

    if is_callback:
        chat = msg_or_call.message.chat if msg_or_call.message else None
        if chat and chat.type != "private":
            return True
        st = check_channel_membership_status(user)
        if st == "verified":
            return True
        if st == "bot_not_admin":
            try:
                bot.answer_callback_query(msg_or_call.id, "⚠️ চ্যানেলে বট অ্যাডমিন নেই!", show_alert=True)
            except Exception:
                pass
            if msg_or_call.message:
                edit_styled_message(
                    chat.id,
                    msg_or_call.message.message_id,
                    "<b>⚠️🔒 চ্যানেল যাচাইকরণ বন্ধ আছে</b>\n\n"
                    "<b>যে চ্যানেলে রিকোয়েস্ট পাঠানো হয়েছে, সেই চ্যানেলে বটকে অবশ্যই অ্যাডমিন হিসেবে যুক্ত থাকতে হবে।</b>",
                    reply_markup=get_lock_markup(),
                )
            return False
        if st == "pending_review":
            try:
                bot.answer_callback_query(msg_or_call.id, "⏳ প্রাইভেট চ্যানেল রিকোয়েস্ট রিভিউ হচ্ছে!", show_alert=True)
            except Exception:
                pass
            if msg_or_call.message:
                edit_styled_message(
                    chat.id,
                    msg_or_call.message.message_id,
                    "<b>⏳🔒 প্রাইভেট চ্যানেল রিকোয়েস্ট রিভিউ হচ্ছে</b>\n\n"
                    f"👋✨ <b>{esc(format_user_display_name(user))}</b>\n\n"
                    "<b>আপনার রিকোয়েস্ট পাওয়া গেছে এবং যাচাই/রিভিউ চলছে। অনুমোদনের পর নিচের বাটনে চাপুন।</b>",
                    reply_markup=get_lock_markup(),
                )
            return False
        try:
            bot.answer_callback_query(msg_or_call.id, "❌ আগে চ্যানেলে জয়েন করুন!", show_alert=True)
        except Exception:
            pass
        if msg_or_call.message:
            edit_styled_message(
                chat.id,
                msg_or_call.message.message_id,
                "<b>🔒📢 চ্যানেল ভেরিফিকেশন প্রয়োজন</b>\n\n"
                f"👋✨ <b>{esc(format_user_display_name(user))}</b>\n\n"
                "<b>আপনি এখনো চ্যানেলে যুক্ত হননি। আগে চ্যানেলে জয়েন করুন, তারপর যাচাই করুন।</b>\n\n"
                f"🔗 <code>{esc(FORCE_CHANNEL_URL)}</code>",
                reply_markup=get_lock_markup(),
            )
        return False
    else:
        if msg_or_call.chat and msg_or_call.chat.type != "private":
            return True
        st = check_channel_membership_status(user)
        if st == "verified":
            return True
        if st == "bot_not_admin":
            send_styled_message(
                msg_or_call.chat.id,
                "<b>⚠️🔒 চ্যানেল যাচাইকরণ বন্ধ আছে</b>\n\n"
                "<b>যে চ্যানেলে রিকোয়েস্ট পাঠানো হয়েছে, সেই চ্যানেলে বটকে অবশ্যই অ্যাডমিন হিসেবে যুক্ত থাকতে হবে।</b>",
                reply_markup=get_lock_markup(),
                reply_to_message_id=msg_or_call.message_id,
            )
            return False
        if st == "pending_review":
            send_styled_message(
                msg_or_call.chat.id,
                "<b>⏳🔒 প্রাইভেট চ্যানেল রিকোয়েস্ট রিভিউ হচ্ছে</b>\n\n"
                f"👋✨ <b>{esc(format_user_display_name(user))}</b>\n\n"
                "<b>আপনার প্রাইভেট চ্যানেল রিকোয়েস্ট রিভিউতে আছে। প্রসেস শেষ হলে যাচাই করুন।</b>",
                reply_markup=get_lock_markup(),
                reply_to_message_id=msg_or_call.message_id,
            )
            return False
        send_styled_message(
            msg_or_call.chat.id,
            "<b>🔒📢 চ্যানেল ভেরিফিকেশন প্রয়োজন</b>\n\n"
            f"👋✨ <b>{esc(format_user_display_name(user))}</b>\n\n"
            "<b>আপনি এখনো চ্যানেলে জয়েন করেননি। চ্যানেলে যুক্ত হয়ে যাচাই করুন।</b>\n\n"
            f"🔗 <code>{esc(FORCE_CHANNEL_URL)}</code>",
            reply_markup=get_lock_markup(),
            reply_to_message_id=msg_or_call.message_id,
        )
        return False


def credit_referral_if_eligible(referred_uid, user_obj=None):
    ref_uid = int(referred_uid)
    dev_id = build_device_fingerprint(user_obj) if user_obj else None
    should_ban_uid = None
    referrer_id = None
    reward = REFER_REWARD_TAKA
    new_bal = 0.0
    status = "none"

    with state_lock:
        reward = float(REFER_REWARD_TAKA)
        if not dev_id:
            dev_id = user_device_map.get(ref_uid, f"uid_{ref_uid}")
        user_device_map[ref_uid] = dev_id
        acc_list = device_accounts.setdefault(dev_id, [])
        if ref_uid not in acc_list:
            acc_list.append(ref_uid)

        if ref_uid in rewarded_referrals:
            return "already"

        referrer_id = pending_referrer_of.get(ref_uid)
        if not referrer_id or int(referrer_id) == ref_uid or int(referrer_id) in banned_users:
            return "none"

        rid = int(referrer_id)
        ref_dev = user_device_map.get(rid)

        if SAME_DEVICE_SELF_REFER_BAN and ref_dev and ref_dev == dev_id:
            should_ban_uid = ref_uid
            status = "self_refer_banned"
        elif SAME_DEVICE_SELF_REFER_BAN and len(acc_list) > int(MAX_ACCOUNTS_PER_DEVICE_FOR_REFER):
            should_ban_uid = ref_uid
            status = "device_multi_banned"
        else:
            rewarded_referrals.add(ref_uid)
            user_balance_taka[rid] = round(user_balance_taka.get(rid, 0.0) + reward, 2)
            user_earned_taka[rid] = round(user_earned_taka.get(rid, 0.0) + reward, 2)
            user_refer_count[rid] = user_refer_count.get(rid, 0) + 1
            new_bal = user_balance_taka[rid]
            status = "credited"

    if should_ban_uid is not None:
        ban_user_internal(should_ban_uid, "একই ডিভাইসে ২য় অ্যাকাউন্ট দিয়ে সেলফ-রেফার")
        for aid in ADMIN_IDS:
            send_styled_message(
                aid,
                "<b>🚨🚫 অটো-ব্যান: একই ডিভাইসে সেলফ-রেফার</b>\n\n"
                f"• <b>ব্যানকৃত ইউজার:</b> <code>{should_ban_uid}</code>\n\n"
                f"• <b>রেফারকারী:</b> <code>{referrer_id}</code>\n\n"
                f"• <b>ডিভাইস:</b> <code>{esc(dev_id)}</code>",
            )
        return status

    if status == "credited" and referrer_id:
        persist_user_row(ref_uid)
        persist_user_row(int(referrer_id))
        send_styled_message(
            int(referrer_id),
            "🎊🔥 <b>নতুন রেফার বোনাস যুক্ত হয়েছে</b>\n\n"
            f"• <b>বন্ধু:</b> <code>{esc(get_user_name(ref_uid))}</code>\n\n"
            f"• <b>বোনাস:</b> <code>+{esc(fmt_taka(reward))}</code>\n\n"
            f"• <b>বর্তমান ওয়ালেট:</b> <code>{esc(fmt_taka(new_bal))}</code>",
            reply_markup=get_main_reply_keyboard(),
        )
    return status


def claim_daily_bonus(uid):
    uid = int(uid)
    ensure_user(uid)
    today = get_dhaka_date_str()
    with state_lock:
        if user_daily_claim_date.get(uid) == today:
            return False, "⏳✨ <b>আজকের দৈনিক বোনাস ইতিমধ্যে নিয়েছেন</b>\n\n<b>আগামীকাল আবার চেষ্টা করুন।</b>"
        bonus = float(DAILY_BONUS_TAKA)
        user_daily_claim_date[uid] = today
        user_balance_taka[uid] = round(user_balance_taka.get(uid, 0.0) + bonus, 2)
        user_earned_taka[uid] = round(user_earned_taka.get(uid, 0.0) + bonus, 2)
        new_bal = user_balance_taka[uid]
    persist_user_row(uid)
    return True, (
        "🎁🔥 <b>দৈনিক বোনাস সফলভাবে যুক্ত হয়েছে</b>\n\n"
        f"• <b>বোনাস:</b> <code>+{esc(fmt_taka(bonus))}</code>\n\n"
        f"• <b>আমার ওয়ালেট:</b> <code>{esc(fmt_taka(new_bal))}</code>"
    )


# ==========================================
# বাংলা বোল্ড টেক্সট বিল্ডার
# ==========================================
def build_welcome_text(uid, extra_note=""):
    ensure_user(uid)
    with state_lock:
        bal = user_balance_taka.get(uid, 0.0)
        refs = user_refer_count.get(uid, 0)
        ref_t = REFER_REWARD_TAKA
        wel_t = WELCOME_BONUS_TAKA
        min_w = MIN_WITHDRAW_TAKA
    link = build_refer_link(uid)
    share_link = build_share_preview_link(uid)
    return (
        "<b>🤝⚡ এনএক্স ডার্ক™ রেফার ও আয় বট</b>\n\n"
        f"👋✨ <b>{esc(get_user_name(uid))}</b>{extra_note}\n\n"
        f"• <b>আমার ওয়ালেট:</b> <code>{esc(fmt_taka(bal))}</code>\n\n"
        f"• <b>মোট রেফার:</b> <code>{refs}</code>\n\n"
        f"• <b>প্রতি রেফার:</b> <code>{esc(fmt_taka(ref_t))}</code>  |  <b>ওয়েলকাম বোনাস:</b> <code>{esc(fmt_taka(wel_t))}</code>\n\n"
        f"• <b>মিনিমাম উইথড্র উত্তোলন:</b> <code>{esc(fmt_taka(min_w))}</code>\n\n"
        "• <b>সেলফ-রেফার নিয়ম:</b> <b>একই ফোনে ২য় অ্যাকাউন্ট হলে অটো ব্যান</b>\n\n"
        f"• <b>আপনার রেফার লিংক:</b> <code>{esc(link)}</code>\n\n"
        f"• <b>ওয়ালপেপার শেয়ার লিংক:</b> <code>{esc(share_link)}</code>\n\n"
        f"• <b>চ্যানেল:</b> <code>{esc(FORCE_CHANNEL_URL)}</code>\n\n"
        f"• <b>সাপোর্ট:</b> <b>{esc(SUPPORT_USERNAME)}</b>"
    )


def build_wallet_text(uid):
    ensure_user(uid)
    with state_lock:
        bal = user_balance_taka.get(uid, 0.0)
        refs = user_refer_count.get(uid, 0)
        earned = user_earned_taka.get(uid, 0.0)
    return (
        "<b>💼💎 আমার ওয়ালেট</b>\n\n"
        f"👤 <b>{esc(get_user_name(uid))}</b> (<code>{uid}</code>)\n\n"
        f"• <b>বর্তমান ব্যালেন্স:</b> <code>{esc(fmt_taka(bal))}</code>\n\n"
        f"• <b>মোট আয়:</b> <code>{esc(fmt_taka(earned))}</code>\n\n"
        f"• <b>মোট রেফার:</b> <code>{refs}</code>\n\n"
        f"• <b>মিনিমাম উইথড্র উত্তোলন:</b> <code>{esc(fmt_taka(MIN_WITHDRAW_TAKA))}</code>"
    )


def build_admin_panel_text(uid):
    with state_lock:
        tot_u = len(all_known_users)
        ban_u = len(banned_users)
        tot_refs = sum(user_refer_count.values())
        pend_w = len(pending_withdraws)
        pend_j = len(join_requested_users)
        ch_id_disp = FORCE_CHANNEL_ID or "সেট করা হয়নি"
        banner_disp = REFER_BANNER_URL or "নেই"
        share_disp = SHARE_LANDING_URL or "নেই"
    bot_admin_ok, _ = is_bot_channel_admin()
    return (
        "<b>🛡️👑 অ্যাডমিন কন্ট্রোল প্যানেল</b>\n\n"
        f"• <b>ভার্সন:</b> <code>{esc(CODE_VERSION)}</code>\n\n"
        f"• <b>মোট ইউজার:</b> <code>{tot_u}</code>  |  <b>ব্যান:</b> <code>{ban_u}</code>  |  <b>রেফার:</b> <code>{tot_refs}</code>\n\n"
        f"• <b>রেফার:</b> <code>{esc(fmt_taka(REFER_REWARD_TAKA))}</code>  |  <b>ওয়েলকাম:</b> <code>{esc(fmt_taka(WELCOME_BONUS_TAKA))}</code>\n\n"
        f"• <b>দৈনিক:</b> <code>{esc(fmt_taka(DAILY_BONUS_TAKA))}</code>  |  <b>মিনিমাম উত্তোলন:</b> <code>{esc(fmt_taka(MIN_WITHDRAW_TAKA))}</code>\n\n"
        f"• <b>চ্যানেল লক:</b> <b><code>{'চালু' if ENABLE_CHANNEL_LOCK else 'বন্ধ'}</code></b>  |  <b>বট অ্যাডমিন:</b> <b><code>{'হ্যাঁ' if bot_admin_ok else 'না'}</code></b>\n\n"
        f"• <b>সেলফ-রেফার ব্যান:</b> <b><code>{'চালু' if SAME_DEVICE_SELF_REFER_BAN else 'বন্ধ'}</code></b>  |  <b>চ্যানেল আইডি:</b> <code>{esc(ch_id_disp)}</code>\n\n"
        f"• <b>ব্যানার URL:</b> <code>{esc(banner_disp)}</code>\n\n"
        f"• <b>শেয়ার পেজ URL:</b> <code>{esc(share_disp)}</code>\n\n"
        f"• <b>পেন্ডিং উত্তোলন:</b> <code>{pend_w}</code>  |  <b>পেন্ডিং জয়েন রিকোয়েস্ট:</b> <code>{pend_j}</code>"
    )


def get_admin_markup():
    return {
        "inline_keyboard": [
            [
                {"text": "💸🔥 পেন্ডিং উত্তোলন", "callback_data": "adm_withdraws", "style": "danger"},
                {"text": "👥✨ ইউজার তালিকা", "callback_data": "adm_users", "style": "primary"},
            ],
            [
                {"text": "💼💎 টাকা পরিবর্তন", "callback_data": "adm_adj_taka", "style": "success"},
                {"text": "📢⚡ ব্রডকাস্ট", "callback_data": "adm_broadcast", "style": "primary"},
            ],
            [
                {"text": "💰⚙️ রেট সেট করুন", "callback_data": "adm_set_rates", "style": "success"},
                {"text": "📢🔧 চ্যানেল আইডি", "callback_data": "adm_set_ch_id", "style": "primary"},
            ],
            [
                {"text": "🖼️ ব্যানার URL", "callback_data": "adm_set_banner", "style": "success"},
                {"text": "🌐 শেয়ার পেজ URL", "callback_data": "adm_set_share", "style": "primary"},
            ],
            [
                {"text": "🔒 লক চালু/বন্ধ", "callback_data": "adm_toggle_lock", "style": "primary"},
                {"text": "🛡️ সেলফ-ব্যান চালু/বন্ধ", "callback_data": "adm_toggle_ban", "style": "danger"},
            ],
            [
                {"text": "🚫 ব্যান করুন", "callback_data": "adm_ban", "style": "danger"},
                {"text": "✅ আনব্যান করুন", "callback_data": "adm_unban", "style": "success"},
            ],
            [
                {"text": "⏳ জয়েন রিভিউ", "callback_data": "adm_joins", "style": "primary"},
                {"text": "💾✅ ব্যাকআপ", "callback_data": "adm_backup", "style": "success"},
            ],
        ]
    }


def get_user_inline_markup(uid):
    return {
        "inline_keyboard": [
            [
                {"text": "🤝✨ রেফার ও ব্যানার কার্ড", "callback_data": "usr_refer", "style": "success"},
                {"text": "🎁🔥 দৈনিক বোনাস", "callback_data": "usr_daily", "style": "primary"},
            ],
            [
                {"text": "💸🚀 উত্তোলন", "callback_data": "usr_withdraw", "style": "danger"},
                {"text": "📢✨ চ্যানেল", "url": FORCE_CHANNEL_URL, "style": "primary"},
            ],
        ]
    }


# ==========================================
# চ্যানেল জয়েন রিকোয়েস্ট ও অ্যাডমিন ইভেন্ট
# ==========================================
@bot.chat_join_request_handler()
def handle_join_request(join_req):
    try:
        chat = getattr(join_req, "chat", None)
        user = getattr(join_req, "from_user", None)
        if not user or not getattr(user, "id", None):
            return
        uid = int(user.id)
        register_user(user)

        bot_admin_ok, _ = is_bot_channel_admin()
        if not bot_admin_ok:
            send_styled_message(
                uid,
                "<b>⚠️🔒 চ্যানেল যাচাইকরণ সম্ভব নয়</b>\n\n"
                "<b>যে চ্যানেলে রিকোয়েস্ট পাঠানো হয়েছে, সেই চ্যানেলে বট অ্যাডমিন হিসেবে যুক্ত নেই।</b>",
            )
            return

        with state_lock:
            join_requested_users.add(uid)
        persist_user_row(uid)

        ch_title = getattr(chat, "title", None) or "প্রাইভেট চ্যানেল"
        send_styled_message(
            uid,
            "<b>⏳🔒 প্রাইভেট চ্যানেল রিকোয়েস্ট গৃহীত হয়েছে</b>\n\n"
            f"• <b>চ্যানেল:</b> <b>{esc(ch_title)}</b>\n\n"
            "<b>আপনার রিকোয়েস্ট যাচাই/রিভিউ চলছে। অনুমোদনের পর নিচের বাটনে চাপুন।</b>",
            reply_markup=get_lock_markup(),
        )
        for aid in ADMIN_IDS:
            send_styled_message(
                aid,
                "<b>📥🔒 নতুন প্রাইভেট চ্যানেল জয়েন রিকোয়েস্ট</b>\n\n"
                f"• <b>সদস্য:</b> <b>{esc(format_user_display_name(user))}</b> (<code>{uid}</code>)\n\n"
                f"• <b>চ্যানেল:</b> <b>{esc(ch_title)}</b>",
                reply_markup={
                    "inline_keyboard": [[
                        {"text": "✅ অনুমোদন দিন", "callback_data": f"jr_app_{uid}", "style": "success"},
                        {"text": "❌ বাতিল করুন", "callback_data": f"jr_rej_{uid}", "style": "danger"},
                    ]]
                },
            )
    except Exception as e:
        logging.debug(f"chat_join_request_handler note: {e}")


@bot.my_chat_member_handler()
def handle_my_chat_member(update):
    global FORCE_CHANNEL_ID
    try:
        chat = getattr(update, "chat", None)
        new_st = getattr(update.new_chat_member, "status", "")
        if chat and getattr(chat, "type", "") == "channel" and new_st == "administrator":
            with state_lock:
                if not FORCE_CHANNEL_ID:
                    FORCE_CHANNEL_ID = str(chat.id)
            save_state()
    except Exception:
        pass


# ==========================================
# কমান্ড ও টেক্সট হ্যান্ডলার
# ==========================================
def _parse_ref_id(text):
    if not text:
        return None
    parts = text.strip().split(maxsplit=1)
    if len(parts) < 2:
        return None
    payload = parts[1].strip()
    if payload.startswith("ref_") and payload[4:].isdigit():
        return int(payload[4:])
    return None


@bot.message_handler(func=lambda m: bool(m.text) and m.text.strip().lower().startswith("/admn"))
def handle_admin_entry(message):
    if not is_admin_user(message.from_user):
        return
    register_user(message.from_user)
    cmd = (message.text or "").strip().split()[0].lower()
    if cmd != SECRET_ADMIN_COMMAND.lower():
        return
    uid = int(message.from_user.id)
    with state_lock:
        admin_input_sessions.pop(uid, None)
    send_styled_message(
        message.chat.id,
        build_admin_panel_text(uid),
        reply_markup=get_admin_markup(),
        reply_to_message_id=message.message_id,
    )


@bot.message_handler(commands=["start", "help"])
def handle_start(message):
    if not guard_not_banned(message, is_callback=False):
        return
    user = message.from_user
    uid = int(user.id) if user else int(message.chat.id)
    is_new = register_user(user)

    if message.chat and message.chat.type != "private":
        send_styled_message(
            message.chat.id,
            "🤝⚡ <b>এনএক্স ডার্ক™ রেফার ও আয় বট</b>\n\n<b>প্রাইভেট চ্যাটে /start দিন।</b>",
            reply_to_message_id=message.message_id,
        )
        return

    ref_from = _parse_ref_id(message.text or "")
    if ref_from and ref_from != uid:
        ensure_user(ref_from)
        with state_lock:
            if uid not in rewarded_referrals and uid not in pending_referrer_of:
                pending_referrer_of[uid] = ref_from
        persist_user_row(uid)

    if not check_access(message, is_callback=False):
        return

    ref_status = credit_referral_if_eligible(uid, user_obj=user)
    if ref_status in ("self_refer_banned", "device_multi_banned"):
        return

    notes = []
    if is_new and WELCOME_BONUS_TAKA > 0:
        notes.append(f"ওয়েলকাম +{fmt_taka(WELCOME_BONUS_TAKA)}")
    if ref_status == "credited":
        notes.append(f"রেফার +{fmt_taka(REFER_REWARD_TAKA)} যুক্ত হয়েছে")
    note_str = f"\n\n• <b>বোনাস:</b> <code>{esc(' | '.join(notes))}</code>" if notes else ""

    send_styled_message(
        message.chat.id,
        build_welcome_text(uid, extra_note=note_str),
        reply_markup=get_main_reply_keyboard(),
        reply_to_message_id=message.message_id,
    )
    send_styled_message(
        message.chat.id,
        "<b>🎛️✨ দ্রুত মেনু</b>",
        reply_markup=get_user_inline_markup(uid),
    )


@bot.message_handler(func=lambda m: bool(m.text), content_types=["text"])
def handle_text(message):
    global withdraw_counter
    global REFER_REWARD_TAKA, WELCOME_BONUS_TAKA, DAILY_BONUS_TAKA, MIN_WITHDRAW_TAKA
    global FORCE_CHANNEL_ID, REFER_BANNER_URL, SHARE_LANDING_URL

    if message.chat and message.chat.type != "private":
        return
    if not guard_not_banned(message, is_callback=False):
        return

    user = message.from_user
    uid = int(user.id)
    register_user(user)
    txt = (message.text or "").strip()

    if is_admin_user(user):
        with state_lock:
            sess = admin_input_sessions.get(uid)
        if sess:
            act = sess.get("action")
            panel_mid = sess.get("panel_msg_id")

            def _done(note):
                if panel_mid:
                    edit_styled_message(
                        message.chat.id,
                        panel_mid,
                        f"<b>{esc(note)}</b>\n\n" + build_admin_panel_text(uid),
                        reply_markup=get_admin_markup(),
                    )
                else:
                    send_styled_message(
                        message.chat.id,
                        f"<b>{esc(note)}</b>\n\n" + build_admin_panel_text(uid),
                        reply_markup=get_admin_markup(),
                        reply_to_message_id=message.message_id,
                    )

            if act == "ADJ_UID":
                if not txt.isdigit():
                    send_styled_message(message.chat.id, "😅 <b>সঠিক ইউজার আইডি লিখুন।</b>", reply_to_message_id=message.message_id)
                    return
                target_uid = int(txt)
                ensure_user(target_uid)
                with state_lock:
                    admin_input_sessions[uid] = {"action": "ADJ_AMT", "target_uid": target_uid, "panel_msg_id": panel_mid}
                send_styled_message(message.chat.id, f"💼 <code>{target_uid}</code> — <b>টাকার পরিমাণ লিখুন (যেমন: +10 বা -5)।</b>", reply_to_message_id=message.message_id)
                return

            if act == "ADJ_AMT":
                try:
                    delta = float(txt.replace(",", ""))
                except ValueError:
                    send_styled_message(message.chat.id, "😅 <b>সঠিক সংখ্যা লিখুন।</b>", reply_to_message_id=message.message_id)
                    return
                target_uid = int(sess["target_uid"])
                ensure_user(target_uid)
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    new_bal = round(max(0.0, user_balance_taka.get(target_uid, 0.0) + delta), 2)
                    user_balance_taka[target_uid] = new_bal
                persist_user_row(target_uid)
                _done(f"✅ {target_uid} → {fmt_taka(new_bal)}")
                send_styled_message(target_uid, f"💼✨ <b>আপনার ওয়ালেট আপডেট হয়েছে:</b> <code>{esc(fmt_taka(new_bal))}</code>")
                return

            if act == "SET_RATES":
                parts = txt.split()
                if len(parts) != 4:
                    send_styled_message(message.chat.id, "😅 <b>ফরম্যাট: রেফার ওয়েলকাম দৈনিক মিনিমাম_উত্তোলন (যেমন: 2 2 1 20)</b>", reply_to_message_id=message.message_id)
                    return
                try:
                    r_v, w_v, d_v, m_v = [float(x) for x in parts]
                except ValueError:
                    send_styled_message(message.chat.id, "😅 <b>সঠিক সংখ্যা লিখুন।</b>", reply_to_message_id=message.message_id)
                    return
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    REFER_REWARD_TAKA = r_v
                    WELCOME_BONUS_TAKA = w_v
                    DAILY_BONUS_TAKA = d_v
                    MIN_WITHDRAW_TAKA = m_v
                save_state()
                _done("✅ রেট আপডেট হয়েছে।")
                return

            if act == "SET_CH_ID":
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    FORCE_CHANNEL_ID = txt.strip()
                save_state()
                _done(f"✅ চ্যানেল আইডি সেট হয়েছে: {txt.strip()}")
                return

            if act == "SET_BANNER":
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    REFER_BANNER_URL = "" if txt.lower() in ("none", "off", "clear") else txt.strip()
                save_state()
                _done("✅ ব্যানার URL আপডেট হয়েছে।")
                return

            if act == "SET_SHARE":
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    SHARE_LANDING_URL = "" if txt.lower() in ("none", "off", "clear") else txt.strip()
                save_state()
                _done("✅ শেয়ার পেজ URL আপডেট হয়েছে।")
                return

            if act == "BROADCAST":
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    targets = [u for u in all_known_users if u not in banned_users]
                ok_cnt = 0
                for t_uid in targets:
                    if send_styled_message(t_uid, f"<b>📢⚡ ঘোষণা</b>\n\n<b>{esc(txt)}</b>"):
                        ok_cnt += 1
                _done(f"📢 {ok_cnt} জন ইউজারকে পাঠানো হয়েছে।")
                return

            if act == "BAN_UID":
                if not txt.isdigit():
                    send_styled_message(message.chat.id, "😅 <b>সঠিক ইউজার আইডি লিখুন।</b>", reply_to_message_id=message.message_id)
                    return
                ban_user_internal(int(txt), "অ্যাডমিন কর্তৃক ব্যান")
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                _done(f"🚫 {txt} ব্যান করা হয়েছে।")
                return

            if act == "UNBAN_UID":
                if not txt.isdigit():
                    send_styled_message(message.chat.id, "😅 <b>সঠিক ইউজার আইডি লিখুন।</b>", reply_to_message_id=message.message_id)
                    return
                t_uid = int(txt)
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    banned_users.pop(t_uid, None)
                persist_user_row(t_uid)
                _done(f"✅ {txt} আনব্যান করা হয়েছে।")
                return

            if act == "WD_REJECT_REASON":
                wid = sess["wid"]
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    w_data = pending_withdraws.pop(wid, None)
                if w_data:
                    t_uid = int(w_data["user_id"])
                    amt = float(w_data["taka"])
                    ensure_user(t_uid)
                    with state_lock:
                        user_balance_taka[t_uid] = round(user_balance_taka.get(t_uid, 0.0) + amt, 2)
                    persist_user_row(t_uid)
                    persist_withdraw_row(wid, w_data=w_data, status="rejected")
                    send_styled_message(t_uid, f"❌⚠️ <b>উত্তোলন {esc(wid)} বাতিল হয়েছে ({esc(txt)})।</b>\n\n<b>{esc(fmt_taka(amt))} ফেরত দেওয়া হয়েছে।</b>")
                _done(f"❌ {wid} বাতিল ও টাকা ফেরত দেওয়া হয়েছে।")
                return

    with state_lock:
        ws = withdraw_sessions.get(uid)
    if ws:
        step = ws.get("step")
        if step == "METHOD":
            method = txt.upper()
            if method not in ("BKASH", "NAGAD"):
                send_styled_message(message.chat.id, "😅 <b>BKASH অথবা NAGAD লিখুন।</b>", reply_to_message_id=message.message_id)
                return
            with state_lock:
                ws["method"] = method
                ws["step"] = "NUMBER"
            send_styled_message(message.chat.id, f"📱✨ <b>আপনার {method} নাম্বার লিখুন।</b>", reply_to_message_id=message.message_id)
            return

        if step == "NUMBER":
            digits = "".join(ch for ch in txt if ch.isdigit())
            if len(digits) < 6:
                send_styled_message(message.chat.id, "😅 <b>সঠিক ফোন নাম্বার লিখুন।</b>", reply_to_message_id=message.message_id)
                return
            with state_lock:
                ws["number"] = digits
                ws["step"] = "AMOUNT"
                bal = user_balance_taka.get(uid, 0.0)
            send_styled_message(
                message.chat.id,
                f"💰🚀 <b>কত টাকা উত্তোলন করতে চান?</b>\n\n• <b>মিনিমাম উইথড্র উত্তোলন:</b> <code>{esc(fmt_taka(MIN_WITHDRAW_TAKA))}</code>\n\n• <b>আমার ওয়ালেট:</b> <code>{esc(fmt_taka(bal))}</code>",
                reply_to_message_id=message.message_id,
            )
            return

        if step == "AMOUNT":
            try:
                amt = float(txt)
            except ValueError:
                send_styled_message(message.chat.id, "😅 <b>সংখ্যায় টাকা লিখুন।</b>", reply_to_message_id=message.message_id)
                return
            with state_lock:
                bal = user_balance_taka.get(uid, 0.0)
                if amt < float(MIN_WITHDRAW_TAKA):
                    send_styled_message(message.chat.id, f"⚠️ <b>মিনিমাম উইথড্র উত্তোলন {esc(fmt_taka(MIN_WITHDRAW_TAKA))}।</b>", reply_to_message_id=message.message_id)
                    return
                if amt > bal:
                    send_styled_message(message.chat.id, f"❌ <b>ব্যালেন্স কম (<code>{esc(fmt_taka(bal))}</code>)।</b>", reply_to_message_id=message.message_id)
                    return
                user_balance_taka[uid] = round(bal - amt, 2)
                withdraw_counter += 1
                wid = f"WD{withdraw_counter}"
                w_data = {
                    "wid": wid,
                    "user_id": uid,
                    "user_name": get_user_name(uid),
                    "method": ws["method"],
                    "number": ws["number"],
                    "taka": round(amt, 2),
                }
                pending_withdraws[wid] = w_data
                withdraw_sessions.pop(uid, None)
            persist_user_row(uid)
            persist_withdraw_row(wid, w_data=w_data, status="pending")
            send_styled_message(
                message.chat.id,
                "✅🚀 <b>উত্তোলন রিকোয়েস্ট জমা হয়েছে</b>\n\n"
                f"• <b>আইডি:</b> <code>{wid}</code>\n\n"
                f"• <b>পরিমাণ:</b> <code>{esc(fmt_taka(amt))}</code>",
                reply_markup=get_main_reply_keyboard(),
                reply_to_message_id=message.message_id,
            )
            for aid in ADMIN_IDS:
                send_styled_message(
                    aid,
                    "<b>💸🔥 নতুন উত্তোলন রিকোয়েস্ট</b>\n\n"
                    f"• <b>আইডি:</b> <code>{wid}</code>\n\n"
                    f"• <b>সদস্য:</b> <b>{esc(w_data['user_name'])}</b> (<code>{uid}</code>)\n\n"
                    f"• <b>মাধ্যম:</b> <code>{w_data['method']}</code> — <code>{w_data['number']}</code>\n\n"
                    f"• <b>পরিমাণ:</b> <code>{esc(fmt_taka(amt))}</code>",
                    reply_markup={
                        "inline_keyboard": [[
                            {"text": "✅ অনুমোদন দিন", "callback_data": f"wd_app_{wid}", "style": "success"},
                            {"text": "❌ বাতিল করুন", "callback_data": f"wd_rej_{wid}", "style": "danger"},
                        ]]
                    },
                )
            return

    if not check_access(message, is_callback=False):
        return

    if txt == "🤝✨ রেফার ও আয়":
        send_refer_banner_card(message.chat.id, uid, reply_to_message_id=message.message_id)
    elif txt == "💼💎 আমার ওয়ালেট":
        send_styled_message(message.chat.id, build_wallet_text(uid), reply_markup=get_user_inline_markup(uid), reply_to_message_id=message.message_id)
    elif txt == "🎁🔥 দৈনিক বোনাস":
        _, res = claim_daily_bonus(uid)
        send_styled_message(message.chat.id, res, reply_markup=get_main_reply_keyboard(), reply_to_message_id=message.message_id)
    elif txt == "💸🚀 উত্তোলন":
        with state_lock:
            bal = user_balance_taka.get(uid, 0.0)
            if bal < float(MIN_WITHDRAW_TAKA):
                send_styled_message(message.chat.id, f"⚠️ <b>মিনিমাম উইথড্র উত্তোলন {esc(fmt_taka(MIN_WITHDRAW_TAKA))}।</b>\n\n<b>আপনার ওয়ালেট:</b> <code>{esc(fmt_taka(bal))}</code>", reply_to_message_id=message.message_id)
                return
            withdraw_sessions[uid] = {"step": "METHOD"}
        send_styled_message(message.chat.id, "💸 <b>উত্তোলন মাধ্যম লিখুন: BKASH অথবা NAGAD।</b>", reply_to_message_id=message.message_id)
    elif txt == "🎧💬 সাপোর্ট":
        send_styled_message(
            message.chat.id,
            f"<b>🎧💬 সাপোর্ট ডেস্ক</b>\n\n• <b>সাপোর্ট:</b> <b>{esc(SUPPORT_USERNAME)}</b>\n\n• <b>চ্যানেল:</b> <code>{esc(FORCE_CHANNEL_URL)}</code>",
            reply_markup={"inline_keyboard": [[{"text": f"💬 {SUPPORT_USERNAME} এ মেসেজ দিন", "url": f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}", "style": "primary"}]]},
            reply_to_message_id=message.message_id,
        )
    else:
        send_styled_message(message.chat.id, build_welcome_text(uid), reply_markup=get_main_reply_keyboard(), reply_to_message_id=message.message_id)


@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    global ENABLE_CHANNEL_LOCK, SAME_DEVICE_SELF_REFER_BAN

    if not guard_not_banned(call, is_callback=True):
        return
    user = call.from_user
    uid = int(user.id)
    register_user(user)
    chat_id = call.message.chat.id if call.message else uid
    msg_id = call.message.message_id if call.message else None
    data = call.data or ""

    if data == "verify_join":
        st = check_channel_membership_status(user)
        if st == "verified":
            ref_status = credit_referral_if_eligible(uid, user_obj=user)
            if ref_status in ("self_refer_banned", "device_multi_banned"):
                return
            bot.answer_callback_query(call.id, "✅ ভেরিফায়েড!")
            try:
                if call.message:
                    bot.delete_message(chat_id, msg_id)
            except Exception:
                pass
            note = f"\n\n• <b>রেফার বোনাস:</b> <code>+{esc(fmt_taka(REFER_REWARD_TAKA))}</code> যুক্ত হয়েছে" if ref_status == "credited" else ""
            send_styled_message(chat_id, build_welcome_text(uid, extra_note=note), reply_markup=get_main_reply_keyboard())
        elif st == "bot_not_admin":
            bot.answer_callback_query(call.id, "⚠️ চ্যানেলে বট অ্যাডমিন নেই!", show_alert=True)
        elif st == "pending_review":
            bot.answer_callback_query(call.id, "⏳ প্রাইভেট চ্যানেল রিকোয়েস্ট রিভিউ হচ্ছে!", show_alert=True)
        else:
            bot.answer_callback_query(call.id, "❌ আগে চ্যানেলে জয়েন করুন!", show_alert=True)
        return

    if data.startswith("jr_app_") or data.startswith("jr_rej_"):
        if not is_admin_user(user):
            return
        is_app = data.startswith("jr_app_")
        target_uid = int(data.replace("jr_app_", "", 1) if is_app else data.replace("jr_rej_", "", 1))
        ch_id = FORCE_CHANNEL_ID.strip()
        if is_app:
            if ch_id:
                try:
                    bot.approve_chat_join_request(ch_id, target_uid)
                except Exception:
                    pass
            with state_lock:
                join_requested_users.discard(target_uid)
                verified_users.add(target_uid)
            persist_user_row(target_uid)
            bot.answer_callback_query(call.id, "✅ অনুমোদিত!")
            edit_styled_message(chat_id, msg_id, f"✅ <b>{target_uid} এর জয়েন রিকোয়েস্ট অনুমোদন করা হয়েছে।</b>")
            send_styled_message(target_uid, "🎉✅ <b>আপনার প্রাইভেট চ্যানেল জয়েন রিকোয়েস্ট অনুমোদিত হয়েছে। এখন /start দিন।</b>")
        else:
            if ch_id:
                try:
                    bot.decline_chat_join_request(ch_id, target_uid)
                except Exception:
                    pass
            with state_lock:
                join_requested_users.discard(target_uid)
            persist_user_row(target_uid)
            bot.answer_callback_query(call.id, "❌ বাতিল!")
            edit_styled_message(chat_id, msg_id, f"❌ <b>{target_uid} এর জয়েন রিকোয়েস্ট বাতিল করা হয়েছে।</b>")
        return

    if data.startswith("wd_app_") or data.startswith("wd_rej_"):
        if not is_admin_user(user):
            return
        is_app = data.startswith("wd_app_")
        wid = data.replace("wd_app_", "", 1) if is_app else data.replace("wd_rej_", "", 1)
        if is_app:
            with state_lock:
                w = pending_withdraws.pop(wid, None)
            if not w:
                bot.answer_callback_query(call.id, "⚠️ আগেই প্রসেস হয়েছে।", show_alert=True)
                return
            persist_withdraw_row(wid, w_data=w, status="approved")
            bot.answer_callback_query(call.id, "✅ অনুমোদিত!")
            edit_styled_message(chat_id, msg_id, f"✅ <b>{esc(wid)} অনুমোদিত ({esc(fmt_taka(w['taka']))} → {w['user_id']})।</b>")
            send_styled_message(int(w["user_id"]), f"🎉🚀 <b>আপনার উত্তোলন {esc(wid)} (<code>{esc(fmt_taka(w['taka']))}</code>) অনুমোদিত ও পাঠানো হয়েছে।</b>")
        else:
            with state_lock:
                if wid not in pending_withdraws:
                    bot.answer_callback_query(call.id, "⚠️ আগেই প্রসেস হয়েছে।", show_alert=True)
                    return
                admin_input_sessions[uid] = {"action": "WD_REJECT_REASON", "wid": wid, "panel_msg_id": msg_id}
            bot.answer_callback_query(call.id, "❌ কারণ লিখুন...")
            edit_styled_message(chat_id, msg_id, f"❌ <b>{esc(wid)} বাতিলের কারণ লিখুন।</b>", reply_markup=with_back_button({}))
        return

    if data.startswith("adm_"):
        if not is_admin_user(user):
            return
        if data == "adm_panel":
            with state_lock:
                admin_input_sessions.pop(uid, None)
            edit_styled_message(chat_id, msg_id, build_admin_panel_text(uid), reply_markup=get_admin_markup())
        elif data == "adm_withdraws":
            with state_lock:
                items = list(pending_withdraws.values())
            if not items:
                edit_styled_message(chat_id, msg_id, "📭 <b>কোনো পেন্ডিং উত্তোলন নেই।</b>", reply_markup=with_back_button({}))
                return
            lines = ["<b>💸🔥 পেন্ডিং উত্তোলন তালিকা</b>\n"]
            for w in items:
                lines.append(f"• <code>{w['wid']}</code> — <code>{w['user_id']}</code> | <b>{w['method']}</b> <code>{w['number']}</code> | <code>{esc(fmt_taka(w['taka']))}</code>")
            edit_styled_message(chat_id, msg_id, "\n".join(lines), reply_markup=with_back_button({}))
        elif data == "adm_users":
            with state_lock:
                uids = sorted(all_known_users)[:40]
                lines = [f"<b>👥✨ ইউজার তালিকা ({len(all_known_users)})</b>\n"]
                for i, u in enumerate(uids, 1):
                    lines.append(f"{i}. <code>{u}</code> — <b>{esc(user_display_names.get(u, ''))}</b> | <code>{esc(fmt_taka(user_balance_taka.get(u, 0.0)))}</code> | রেফার:<code>{user_refer_count.get(u, 0)}</code>")
            edit_styled_message(chat_id, msg_id, "\n".join(lines), reply_markup=with_back_button({}))
        elif data == "adm_adj_taka":
            with state_lock:
                admin_input_sessions[uid] = {"action": "ADJ_UID", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "💼 <b>ইউজার আইডি লিখুন।</b>", reply_markup=with_back_button({}))
        elif data == "adm_set_rates":
            with state_lock:
                admin_input_sessions[uid] = {"action": "SET_RATES", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "💰 <b>লিখুন: রেফার ওয়েলকাম দৈনিক মিনিমাম_উত্তোলন (যেমন: 2 2 1 20)</b>", reply_markup=with_back_button({}))
        elif data == "adm_set_ch_id":
            with state_lock:
                admin_input_sessions[uid] = {"action": "SET_CH_ID", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "📢 <b>চ্যানেলের -100... আইডি লিখুন (বটকে অ্যাডমিন রাখতে হবে)।</b>", reply_markup=with_back_button({}))
        elif data == "adm_set_banner":
            with state_lock:
                admin_input_sessions[uid] = {"action": "SET_BANNER", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "🖼️ <b>নতুন ব্যানার ইমেজ URL লিখুন (বা বন্ধ করতে none লিখুন)।</b>", reply_markup=with_back_button({}))
        elif data == "adm_set_share":
            with state_lock:
                admin_input_sessions[uid] = {"action": "SET_SHARE", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "🌐 <b>শেয়ার ল্যান্ডিং পেজ URL লিখুন (বা বন্ধ করতে none লিখুন)।</b>", reply_markup=with_back_button({}))
        elif data == "adm_toggle_lock":
            with state_lock:
                ENABLE_CHANNEL_LOCK = not ENABLE_CHANNEL_LOCK
            save_state()
            edit_styled_message(chat_id, msg_id, build_admin_panel_text(uid), reply_markup=get_admin_markup())
        elif data == "adm_toggle_ban":
            with state_lock:
                SAME_DEVICE_SELF_REFER_BAN = not SAME_DEVICE_SELF_REFER_BAN
            save_state()
            edit_styled_message(chat_id, msg_id, build_admin_panel_text(uid), reply_markup=get_admin_markup())
        elif data == "adm_broadcast":
            with state_lock:
                admin_input_sessions[uid] = {"action": "BROADCAST", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "📢 <b>ব্রডকাস্ট মেসেজ লিখুন।</b>", reply_markup=with_back_button({}))
        elif data == "adm_ban":
            with state_lock:
                admin_input_sessions[uid] = {"action": "BAN_UID", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "🚫 <b>ব্যান করার ইউজার আইডি লিখুন।</b>", reply_markup=with_back_button({}))
        elif data == "adm_unban":
            with state_lock:
                admin_input_sessions[uid] = {"action": "UNBAN_UID", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "✅ <b>আনব্যান করার ইউজার আইডি লিখুন।</b>", reply_markup=with_back_button({}))
        elif data == "adm_joins":
            with state_lock:
                reqs = sorted(join_requested_users)
            if not reqs:
                edit_styled_message(chat_id, msg_id, "📭 <b>কোনো পেন্ডিং জয়েন রিকোয়েস্ট নেই।</b>", reply_markup=with_back_button({}))
                return
            lines = ["<b>⏳🔒 পেন্ডিং জয়েন রিকোয়েস্ট</b>\n"] + [f"• <code>{u}</code> — <b>{esc(get_user_name(u))}</b>" for u in reqs[:30]]
            edit_styled_message(chat_id, msg_id, "\n".join(lines), reply_markup=with_back_button({}))
        elif data == "adm_backup":
            save_state(make_backup=True)
            bot.answer_callback_query(call.id, "💾 ব্যাকআপ সংরক্ষিত হয়েছে!")
            edit_styled_message(chat_id, msg_id, "<b>💾 ব্যাকআপ সংরক্ষিত হয়েছে।</b>\n\n" + build_admin_panel_text(uid), reply_markup=get_admin_markup())
        return

    if not check_access(call, is_callback=True):
        return

    if data == "usr_refer":
        bot.answer_callback_query(call.id, "🤝 ব্যানার কার্ড")
        send_refer_banner_card(chat_id, uid)
    elif data == "usr_daily":
        _, res = claim_daily_bonus(uid)
        bot.answer_callback_query(call.id, "🎁 দৈনিক বোনাস")
        edit_styled_message(chat_id, msg_id, res, reply_markup=get_user_inline_markup(uid))
    elif data == "usr_withdraw":
        with state_lock:
            bal = user_balance_taka.get(uid, 0.0)
            if bal < float(MIN_WITHDRAW_TAKA):
                bot.answer_callback_query(call.id, f"⚠️ মিনিমাম উইথড্র উত্তোলন {fmt_taka(MIN_WITHDRAW_TAKA)}!", show_alert=True)
                return
            withdraw_sessions[uid] = {"step": "METHOD"}
        bot.answer_callback_query(call.id, "💸 উত্তোলন")
        edit_styled_message(chat_id, msg_id, "💸 <b>উত্তোলন মাধ্যম লিখুন: BKASH অথবা NAGAD।</b>")


# ==========================================
# ২৪/৭ পোলিং লুপ
# ==========================================
def register_commands():
    try:
        bot.set_my_commands([
            types.BotCommand("start", "রেফার ও আয় ড্যাশবোর্ড"),
            types.BotCommand("help", "সাহায্য"),
        ])
    except Exception:
        pass


def start_polling():
    wait = 2
    while True:
        try:
            reset_webhook_cleanly()
            bot.polling(
                none_stop=True,
                interval=0,
                timeout=25,
                long_polling_timeout=20,
                skip_pending=False,
                allowed_updates=[
                    "message",
                    "callback_query",
                    "chat_join_request",
                    "my_chat_member",
                ],
            )
            wait = 2
        except ApiTelegramException as e:
            if "409" in str(e).lower() or "conflict" in str(e).lower():
                time.sleep(wait)
                reset_webhook_cleanly()
                wait = min(15, wait + 3)
            else:
                logging.error(f"Polling error: {e}")
                time.sleep(1.5)
        except Exception as e:
            logging.error(f"Unexpected polling error: {e}")
            time.sleep(1.5)


if __name__ == "__main__":
    reset_webhook_cleanly()
    threading.Thread(target=start_web_server, daemon=True).start()
    threading.Thread(target=start_self_keepalive, daemon=True).start()
    threading.Thread(target=register_commands, daemon=True).start()
    start_polling()
