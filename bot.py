import os
import json
import html
import time
import logging
import threading
from datetime import datetime, timezone, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
import requests
import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException

# ==========================================
# CONFIGURATION (NX DARK™ REFER & EARN BOT)
# ==========================================
BOT_TOKEN = os.environ.get(
    "BOT_TOKEN", "9043280595:AAH47WdlWCCoY-Hzr1flAgd2EajIxE6oyyA"
).strip()

ADMIN_ID = 5451749892
ADMIN_IDS = {5451749892}
ADMIN_USERNAMES = {"nx_drk_onr"}
SUPPORT_USERNAME = "@ONR_DARK_AI"

SECRET_ADMIN_COMMAND = "/admn22110"
CODE_VERSION = os.environ.get("BOT_CODE_VERSION", "v2026.12.29-refer-earn").strip()

# Referral & Reward Settings (Free Refer & Earn Theme)
REFERRAL_REWARD_COINS = 50
DAILY_BONUS_COINS = 20
WELCOME_BONUS_COINS = 25
MIN_WITHDRAW_COINS = 200
COINS_PER_UNIT = 100
BDT_PER_UNIT = 10.0

FORCE_CHANNEL_URL = "https://t.me/+KiTyaxnZGzs5NTNl"
FORCE_CHANNEL_ID = ""
ENABLE_PRIVATE_CHANNEL_LOCK = True

DHAKA_TZ = timezone(timedelta(hours=6))

DEFAULT_STATE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "refer_earn_state.json"
)
STATE_FILE = os.environ.get("STATE_FILE", DEFAULT_STATE_PATH)

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=12)
BOT_USERNAME_CACHE = None


def esc(val):
    return html.escape(str(val if val is not None else ""))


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
        return "Member"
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
    return f"User {getattr(user, 'id', '')}".strip()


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


def reset_webhook_cleanly():
    try:
        bot.delete_webhook(drop_pending_updates=False)
    except Exception:
        try:
            bot.remove_webhook()
        except Exception:
            pass


# ==========================================
# KEYBOARDS & MESSAGE HELPERS
# ==========================================
def get_main_reply_keyboard():
    return {
        "keyboard": [
            [
                {"text": "🤝 REFER & EARN", "style": "success"},
                {"text": "💼 MY WALLET", "style": "primary"},
            ],
            [
                {"text": "🎁 DAILY BONUS", "style": "success"},
                {"text": "🎟️ GIFT CODE", "style": "primary"},
            ],
            [
                {"text": "💸 WITHDRAW", "style": "danger"},
                {"text": "🏆 TOP REFERRERS", "style": "primary"},
            ],
            [
                {"text": "📖 HOW TO EARN", "style": "primary"},
                {"text": "🎧 SUPPORT", "style": "primary"},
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
        resp = requests.post(url, json=payload, timeout=10)
        data = resp.json() if resp.content else {}
        if data.get("ok"):
            return True
        if isinstance(payload.get("reply_markup"), dict):
            payload["reply_markup"] = _strip_button_styles(payload["reply_markup"])
            resp2 = requests.post(url, json=payload, timeout=10)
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
            resp3 = requests.post(url, json=payload, timeout=10)
            return bool((resp3.json() if resp3.content else {}).get("ok"))
    except Exception as e:
        logging.warning(f"send_styled_message error for {chat_id}: {e}")
    return False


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
        resp = requests.post(url, json=payload, timeout=10)
        data = resp.json() if resp.content else {}
        if data.get("ok") or "message is not modified" in str(data.get("description") or "").lower():
            return True
        if isinstance(payload.get("reply_markup"), dict):
            payload["reply_markup"] = _strip_button_styles(payload["reply_markup"])
            resp2 = requests.post(url, json=payload, timeout=10)
            data2 = resp2.json() if resp2.content else {}
            if data2.get("ok") or "message is not modified" in str(data2.get("description") or "").lower():
                return True
    except Exception:
        pass
    return send_styled_message(chat_id, text, reply_markup=reply_markup, parse_mode=parse_mode)


def with_back_button(markup_dict, back_callback="adm_panel", back_text="⬅️ Back"):
    base = dict(markup_dict) if isinstance(markup_dict, dict) else {}
    rows = [list(r) for r in base.get("inline_keyboard", [])]
    rows.append([{"text": back_text, "callback_data": back_callback, "style": "danger"}])
    base["inline_keyboard"] = rows
    return base


# ==========================================
# WEB SERVER & 24/7 KEEPALIVE
# ==========================================
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"NX DARK Refer & Earn Bot online 24/7.")

    def log_message(self, format, *args):
        pass


def start_web_server():
    port = int(os.environ.get("PORT", 10000))
    try:
        server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
        logging.info(f"Health-check server listening on port {port}")
        server.serve_forever()
    except Exception as e:
        logging.error(f"Web server error: {e}")


def start_self_keepalive():
    port = int(os.environ.get("PORT", 10000))
    external_url = (os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    target_url = f"{external_url}/" if external_url else f"http://127.0.0.1:{port}/"
    time.sleep(25)
    while True:
        try:
            requests.get(target_url, timeout=10)
        except Exception:
            pass
        time.sleep(240)


# ==========================================
# STATE & PERSISTENCE
# ==========================================
state_lock = threading.Lock()

all_known_users = set()
verified_users = set()
banned_users = {}

for aid in ADMIN_IDS:
    all_known_users.add(int(aid))
    verified_users.add(int(aid))

user_display_names = {}
user_usernames = {}
user_coins = {}
user_refer_count = {}
user_earned_total = {}
user_daily_claim_date = {}
pending_referrer_of = {}
rewarded_referrals = set()

gift_codes = {
    "FREE50": {"bonus_coins": 50, "max_claims": 100, "claimed_by": set()},
}
waiting_gift_users = set()
withdraw_sessions = {}
pending_withdraws = {}
withdraw_counter = 0
admin_input_sessions = {}


def save_state(make_backup=False):
    try:
        with state_lock:
            payload = {
                "code_version": CODE_VERSION,
                "settings": {
                    "support_username": SUPPORT_USERNAME,
                    "referral_reward_coins": REFERRAL_REWARD_COINS,
                    "daily_bonus_coins": DAILY_BONUS_COINS,
                    "welcome_bonus_coins": WELCOME_BONUS_COINS,
                    "min_withdraw_coins": MIN_WITHDRAW_COINS,
                    "coins_per_unit": COINS_PER_UNIT,
                    "bdt_per_unit": BDT_PER_UNIT,
                    "force_channel_url": FORCE_CHANNEL_URL,
                    "force_channel_id": FORCE_CHANNEL_ID,
                    "enable_private_channel_lock": ENABLE_PRIVATE_CHANNEL_LOCK,
                },
                "all_known_users": list(all_known_users),
                "verified_users": list(verified_users),
                "banned_users": {str(k): v for k, v in banned_users.items()},
                "user_display_names": {str(k): v for k, v in user_display_names.items()},
                "user_usernames": {str(k): v for k, v in user_usernames.items()},
                "user_coins": {str(k): v for k, v in user_coins.items()},
                "user_refer_count": {str(k): v for k, v in user_refer_count.items()},
                "user_earned_total": {str(k): v for k, v in user_earned_total.items()},
                "user_daily_claim_date": {str(k): v for k, v in user_daily_claim_date.items()},
                "rewarded_referrals": list(rewarded_referrals),
                "gift_codes": {
                    code: {
                        "bonus_coins": info.get("bonus_coins", 0),
                        "max_claims": info.get("max_claims", 1),
                        "claimed_by": list(info.get("claimed_by", set())),
                    }
                    for code, info in gift_codes.items()
                },
                "pending_withdraws": pending_withdraws,
                "withdraw_counter": withdraw_counter,
            }
        parent = os.path.dirname(STATE_FILE)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = f"{STATE_FILE}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, STATE_FILE)
        if make_backup:
            with open(f"{STATE_FILE}.bak", "w", encoding="utf-8") as bf:
                json.dump(payload, bf, ensure_ascii=False, indent=2)
    except Exception as e:
        logging.warning(f"save_state error: {e}")


def load_state():
    global SUPPORT_USERNAME, REFERRAL_REWARD_COINS, DAILY_BONUS_COINS
    global WELCOME_BONUS_COINS, MIN_WITHDRAW_COINS, COINS_PER_UNIT, BDT_PER_UNIT
    global FORCE_CHANNEL_URL, FORCE_CHANNEL_ID, ENABLE_PRIVATE_CHANNEL_LOCK
    global withdraw_counter

    data = None
    for path in (STATE_FILE, f"{STATE_FILE}.bak"):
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
            sett = data.get("settings", {})
            if sett.get("support_username"):
                su = str(sett["support_username"]).strip()
                SUPPORT_USERNAME = su if su.startswith("@") else f"@{su}"
            if sett.get("referral_reward_coins") is not None:
                REFERRAL_REWARD_COINS = int(sett["referral_reward_coins"])
            if sett.get("daily_bonus_coins") is not None:
                DAILY_BONUS_COINS = int(sett["daily_bonus_coins"])
            if sett.get("welcome_bonus_coins") is not None:
                WELCOME_BONUS_COINS = int(sett["welcome_bonus_coins"])
            if sett.get("min_withdraw_coins") is not None:
                MIN_WITHDRAW_COINS = int(sett["min_withdraw_coins"])
            if sett.get("coins_per_unit"):
                COINS_PER_UNIT = int(sett["coins_per_unit"])
            if sett.get("bdt_per_unit") is not None:
                BDT_PER_UNIT = float(sett["bdt_per_unit"])
            if sett.get("force_channel_url"):
                FORCE_CHANNEL_URL = str(sett["force_channel_url"]).strip()
            if "force_channel_id" in sett:
                FORCE_CHANNEL_ID = str(sett["force_channel_id"] or "").strip()
            if "enable_private_channel_lock" in sett:
                ENABLE_PRIVATE_CHANNEL_LOCK = bool(sett["enable_private_channel_lock"])

            for u in data.get("all_known_users", []):
                all_known_users.add(int(u))
            for u in data.get("verified_users", []):
                verified_users.add(int(u))
            for k, v in data.get("banned_users", {}).items():
                banned_users[int(k)] = v
            for k, v in data.get("user_display_names", {}).items():
                user_display_names[int(k)] = v
            for k, v in data.get("user_usernames", {}).items():
                user_usernames[int(k)] = v
            for k, v in data.get("user_coins", {}).items():
                user_coins[int(k)] = int(v)
            for k, v in data.get("user_refer_count", {}).items():
                user_refer_count[int(k)] = int(v)
            for k, v in data.get("user_earned_total", {}).items():
                user_earned_total[int(k)] = int(v)
            for k, v in data.get("user_daily_claim_date", {}).items():
                user_daily_claim_date[int(k)] = str(v)
            for u in data.get("rewarded_referrals", []):
                rewarded_referrals.add(int(u))
            for code, info in data.get("gift_codes", {}).items():
                gift_codes[code] = {
                    "bonus_coins": int(info.get("bonus_coins", 0)),
                    "max_claims": int(info.get("max_claims", 1)),
                    "claimed_by": set(int(x) for x in info.get("claimed_by", [])),
                }
            pending_withdraws.update(data.get("pending_withdraws", {}))
            withdraw_counter = int(data.get("withdraw_counter", 0))
    except Exception as e:
        logging.warning(f"load_state error: {e}")


load_state()
save_state(make_backup=True)


# ==========================================
# WALLET, REFERRAL, BONUS & LOCK HELPERS
# ==========================================
def calculate_bdt(coins):
    with state_lock:
        c_u = max(1, int(COINS_PER_UNIT))
        b_u = float(BDT_PER_UNIT)
    return (float(coins) / float(c_u)) * b_u


def format_balance(coins):
    return f"{int(coins)} Coins (~৳{calculate_bdt(coins):.2f})"


def ensure_user(uid):
    uid = int(uid)
    with state_lock:
        all_known_users.add(uid)
        user_coins.setdefault(uid, 0)
        user_refer_count.setdefault(uid, 0)
        user_earned_total.setdefault(uid, 0)
        user_display_names.setdefault(uid, f"User {uid}")


def register_user(user):
    if not user or not getattr(user, "id", None):
        return False
    uid = int(user.id)
    disp = format_user_display_name(user)
    uname = (getattr(user, "username", None) or "").strip().lstrip("@")
    is_new = False
    with state_lock:
        if uid not in all_known_users:
            is_new = True
            all_known_users.add(uid)
            user_coins[uid] = WELCOME_BONUS_COINS
            user_earned_total[uid] = WELCOME_BONUS_COINS
        else:
            user_coins.setdefault(uid, 0)
            user_earned_total.setdefault(uid, 0)
        user_refer_count.setdefault(uid, 0)
        user_display_names[uid] = disp
        if uname:
            user_usernames[uid] = uname
        if is_admin_user(user):
            verified_users.add(uid)
    if is_new:
        save_state()
    return is_new


def get_user_name(uid):
    with state_lock:
        return user_display_names.get(int(uid), f"User {int(uid)}")


def get_ban_info(user):
    if not user or not getattr(user, "id", None) or is_admin_user(user):
        return None
    with state_lock:
        info = banned_users.get(int(user.id))
        return dict(info) if info else None


def guard_not_banned(msg_or_call, is_callback=False):
    user = getattr(msg_or_call, "from_user", None)
    info = get_ban_info(user)
    if not info:
        return True
    reason = info.get("reason") or "Rule violation"
    txt = (
        "<b>🚫 ACCOUNT SUSPENDED</b>\n\n"
        f"• <b>Reason:</b> <code>{esc(reason)}</code>\n"
        f"• <b>Support:</b> {esc(SUPPORT_USERNAME)}"
    )
    if is_callback:
        try:
            bot.answer_callback_query(msg_or_call.id, f"🚫 Banned: {reason}", show_alert=True)
        except Exception:
            pass
        if msg_or_call.message:
            edit_styled_message(msg_or_call.message.chat.id, msg_or_call.message.message_id, txt)
    else:
        send_styled_message(msg_or_call.chat.id, txt, reply_to_message_id=msg_or_call.message_id)
    return False


def verify_channel_member(user_obj_or_id, fallback=False):
    if hasattr(user_obj_or_id, "id") or hasattr(user_obj_or_id, "username"):
        if is_admin_user(user_obj_or_id):
            return True
        uid = int(user_obj_or_id.id)
    else:
        uid = int(user_obj_or_id)
        if uid in ADMIN_IDS or uid == int(ADMIN_ID):
            return True

    with state_lock:
        lock_on = bool(ENABLE_PRIVATE_CHANNEL_LOCK)
        already = uid in verified_users
        ch_id = FORCE_CHANNEL_ID.strip()
    if not lock_on or already:
        return True

    if ch_id:
        try:
            member = bot.get_chat_member(ch_id, uid)
            status = getattr(member, "status", "")
            if status in ("creator", "administrator", "member") or (
                status == "restricted" and getattr(member, "is_member", False)
            ):
                with state_lock:
                    verified_users.add(uid)
                save_state()
                return True
            return False
        except Exception:
            if fallback:
                with state_lock:
                    verified_users.add(uid)
                save_state()
                return True
            return False

    if fallback:
        with state_lock:
            verified_users.add(uid)
        save_state()
        return True
    return False


def get_lock_markup():
    return {
        "inline_keyboard": [
            [{"text": "📢 Join Official Channel", "url": FORCE_CHANNEL_URL, "style": "primary"}],
            [{"text": "✅ Verify Membership", "callback_data": "verify_join", "style": "success"}],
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
        if verify_channel_member(user, fallback=False):
            return True
        try:
            bot.answer_callback_query(msg_or_call.id, "🔒 আগে চ্যানেলে জয়েন করে Verify করুন!", show_alert=True)
        except Exception:
            pass
        if msg_or_call.message:
            edit_styled_message(
                chat.id,
                msg_or_call.message.message_id,
                f"<b>🔒 CHANNEL VERIFICATION</b>\n\n👋 <b>{esc(format_user_display_name(user))}</b>, চ্যানেলে জয়েন করে <b>Verify Membership</b> চাপুন।",
                reply_markup=get_lock_markup(),
            )
        return False
    else:
        if msg_or_call.chat and msg_or_call.chat.type != "private":
            return True
        if verify_channel_member(user, fallback=False):
            return True
        send_styled_message(
            msg_or_call.chat.id,
            f"<b>🔒 CHANNEL VERIFICATION</b>\n\n👋 <b>{esc(format_user_display_name(user))}</b>, চ্যানেলে জয়েন করে <b>Verify Membership</b> চাপুন।",
            reply_markup=get_lock_markup(),
            reply_to_message_id=msg_or_call.message_id,
        )
        return False


def credit_referral_if_eligible(referred_uid):
    ref_uid = int(referred_uid)
    referrer_id = None
    awarded = False
    reward = REFERRAL_REWARD_COINS
    new_bal = 0

    with state_lock:
        reward = int(REFERRAL_REWARD_COINS)
        if ref_uid in rewarded_referrals:
            return False
        referrer_id = pending_referrer_of.get(ref_uid)
        if referrer_id and int(referrer_id) != ref_uid and int(referrer_id) not in banned_users:
            rid = int(referrer_id)
            rewarded_referrals.add(ref_uid)
            user_coins[rid] = user_coins.get(rid, 0) + reward
            user_earned_total[rid] = user_earned_total.get(rid, 0) + reward
            user_refer_count[rid] = user_refer_count.get(rid, 0) + 1
            new_bal = user_coins[rid]
            awarded = True

    if awarded and referrer_id:
        save_state()
        send_styled_message(
            int(referrer_id),
            "🎊 <b>NEW REFERRAL BONUS!</b>\n\n"
            f"• <b>Friend:</b> <code>{esc(get_user_name(ref_uid))}</code>\n"
            f"• <b>Bonus:</b> <code>+{reward} Coins</code>\n"
            f"• <b>Wallet:</b> <code>{esc(format_balance(new_bal))}</code>",
            reply_markup=get_main_reply_keyboard(),
        )
    return awarded


def claim_daily_bonus(uid):
    uid = int(uid)
    ensure_user(uid)
    today = get_dhaka_date_str()
    with state_lock:
        if user_daily_claim_date.get(uid) == today:
            return False, "⏳ আজকের Daily Bonus ইতিমধ্যে নিয়েছেন! আগামীকাল আবার আসুন।"
        bonus = int(DAILY_BONUS_COINS)
        user_daily_claim_date[uid] = today
        user_coins[uid] = user_coins.get(uid, 0) + bonus
        user_earned_total[uid] = user_earned_total.get(uid, 0) + bonus
        new_bal = user_coins[uid]
    save_state()
    return True, (
        "🎁 <b>DAILY BONUS CLAIMED</b>\n\n"
        f"• <b>Bonus:</b> <code>+{bonus} Coins</code>\n"
        f"• <b>Wallet:</b> <code>{esc(format_balance(new_bal))}</code>"
    )


def redeem_gift_code(uid, raw_code):
    uid = int(uid)
    ensure_user(uid)
    code = (raw_code or "").strip().upper()
    if not code or " " in code:
        return False, "😅 সঠিক Gift Code লিখুন (যেমন: <code>FREE50</code>)।"
    with state_lock:
        info = gift_codes.get(code)
        if not info:
            return False, f"🎟️ <code>{esc(code)}</code> কোডটি পাওয়া যায়নি।"
        claimed = info.setdefault("claimed_by", set())
        if uid in claimed:
            return False, f"🎉 <code>{esc(code)}</code> কোডটি আগেই ব্যবহার করেছেন।"
        if len(claimed) >= int(info.get("max_claims", 1)):
            return False, f"⏳ <code>{esc(code)}</code> কোডটির সীমা শেষ।"
        bonus = int(info.get("bonus_coins", 0))
        claimed.add(uid)
        user_coins[uid] = user_coins.get(uid, 0) + bonus
        user_earned_total[uid] = user_earned_total.get(uid, 0) + bonus
        new_bal = user_coins[uid]
    save_state()
    return True, (
        "🎉 <b>GIFT CODE REDEEMED</b>\n\n"
        f"• <b>Code:</b> <code>{esc(code)}</code>\n"
        f"• <b>Bonus:</b> <code>+{bonus} Coins</code>\n"
        f"• <b>Wallet:</b> <code>{esc(format_balance(new_bal))}</code>"
    )


# ==========================================
# TEXT BUILDERS
# ==========================================
def build_welcome_text(uid, extra_note=""):
    ensure_user(uid)
    with state_lock:
        coins = user_coins.get(uid, 0)
        refs = user_refer_count.get(uid, 0)
        ref_b = REFERRAL_REWARD_COINS
        daily_b = DAILY_BONUS_COINS
        min_w = MIN_WITHDRAW_COINS
    link = build_refer_link(uid)
    return (
        "<b>🤝⚡ NX DARK™ REFER &amp; EARN (FREE)</b>\n\n"
        f"👋 <b>{esc(get_user_name(uid))}</b>{extra_note}\n"
        f"• <b>Balance:</b> <code>{esc(format_balance(coins))}</code>\n"
        f"• <b>Total Refers:</b> <code>{refs}</code>\n"
        f"• <b>Per Refer:</b> <code>+{ref_b} Coins</code>  |  <b>Daily:</b> <code>+{daily_b} Coins</code>\n"
        f"• <b>Min Withdraw:</b> <code>{min_w} Coins</code>\n"
        f"• <b>Your Link:</b> <code>{esc(link)}</code>\n"
        f"• <b>Support:</b> {esc(SUPPORT_USERNAME)}"
    )


def build_wallet_text(uid):
    ensure_user(uid)
    with state_lock:
        coins = user_coins.get(uid, 0)
        refs = user_refer_count.get(uid, 0)
        earned = user_earned_total.get(uid, 0)
    return (
        "<b>💼 MY WALLET</b>\n\n"
        f"👤 <code>{esc(get_user_name(uid))}</code> (<code>{uid}</code>)\n"
        f"• <b>Available:</b> <code>{esc(format_balance(coins))}</code>\n"
        f"• <b>Total Earned:</b> <code>{earned} Coins</code>\n"
        f"• <b>Total Refers:</b> <code>{refs}</code>\n"
        f"• <b>Rate:</b> <code>{COINS_PER_UNIT}c = {BDT_PER_UNIT:g}৳</code>"
    )


def build_leaderboard_text():
    with state_lock:
        ranked = sorted(user_refer_count.items(), key=lambda kv: kv[1], reverse=True)[:10]
        names = dict(user_display_names)
    lines = ["<b>🏆 TOP REFERRERS</b>\n"]
    medals = ["🥇", "🥈", "🥉"]
    idx = 0
    for uid, cnt in ranked:
        if cnt <= 0:
            continue
        badge = medals[idx] if idx < 3 else f"{idx + 1}."
        lines.append(f"{badge} <b>{esc(names.get(uid, f'User {uid}'))}</b> — <code>{cnt}</code> refers")
        idx += 1
    if idx == 0:
        lines.append("📭 এখনো কোনো রেফার রেকর্ড নেই। আপনার লিংক শেয়ার করুন!")
    return "\n".join(lines)


def build_how_to_earn_text():
    return (
        "<b>📖 HOW TO EARN (100% FREE)</b>\n\n"
        f"1. <b>Refer Friends:</b> আপনার লিংক দিয়ে জয়েন করলে <code>+{REFERRAL_REWARD_COINS} Coins</code>।\n"
        f"2. <b>Daily Bonus:</b> প্রতিদিন <code>+{DAILY_BONUS_COINS} Coins</code> ক্লেইম করুন।\n"
        "3. <b>Gift Codes:</b> অ্যাডমিনের দেওয়া গিফট কোড ব্যবহার করুন।\n"
        f"4. <b>Withdraw:</b> কমপক্ষে <code>{MIN_WITHDRAW_COINS} Coins</code> হলে উইথড্র রিকোয়েস্ট দিন।"
    )


def build_admin_panel_text(uid):
    with state_lock:
        tot_u = len(all_known_users)
        ban_u = len(banned_users)
        tot_refs = sum(user_refer_count.values())
        pend_w = len(pending_withdraws)
        gift_cnt = len(gift_codes)
    return (
        "<b>🛡️ REFER &amp; EARN ADMIN PANEL</b>\n\n"
        f"• <b>Version:</b> <code>{esc(CODE_VERSION)}</code>\n"
        f"• <b>Users:</b> <code>{tot_u}</code> (Banned: <code>{ban_u}</code>)\n"
        f"• <b>Total Refers:</b> <code>{tot_refs}</code>\n"
        f"• <b>Pending Withdraws:</b> <code>{pend_w}</code>\n"
        f"• <b>Gift Codes:</b> <code>{gift_cnt}</code>\n"
        f"• <b>Refer Bonus:</b> <code>+{REFERRAL_REWARD_COINS}c</code> | <b>Daily:</b> <code>+{DAILY_BONUS_COINS}c</code>\n"
        f"• <b>Min Withdraw:</b> <code>{MIN_WITHDRAW_COINS}c</code>"
    )


def get_admin_markup():
    return {
        "inline_keyboard": [
            [
                {"text": "💸 Pending Withdraws", "callback_data": "adm_withdraws", "style": "danger"},
                {"text": "👥 Users List", "callback_data": "adm_users", "style": "primary"},
            ],
            [
                {"text": "💼 Adjust Coins", "callback_data": "adm_adj_coins", "style": "success"},
                {"text": "📢 Broadcast", "callback_data": "adm_broadcast", "style": "primary"},
            ],
            [
                {"text": "🎁 Create Gift", "callback_data": "adm_gift_create", "style": "success"},
                {"text": "📋 Gift List", "callback_data": "adm_gift_list", "style": "primary"},
            ],
            [
                {"text": "🚫 Ban User", "callback_data": "adm_ban", "style": "danger"},
                {"text": "✅ Unban User", "callback_data": "adm_unban", "style": "success"},
            ],
            [
                {"text": "⚙️ Set Rewards", "callback_data": "adm_set_rewards", "style": "primary"},
                {"text": "💾 Backup", "callback_data": "adm_backup", "style": "success"},
            ],
        ]
    }


def get_user_inline_markup(uid):
    return {
        "inline_keyboard": [
            [
                {"text": "🤝 Refer Link", "callback_data": "usr_refer", "style": "success"},
                {"text": "🎁 Daily Bonus", "callback_data": "usr_daily", "style": "primary"},
            ],
            [
                {"text": "💸 Withdraw", "callback_data": "usr_withdraw", "style": "danger"},
                {"text": "🏆 Leaderboard", "callback_data": "usr_top", "style": "primary"},
            ],
        ]
    }


# ==========================================
# BOT COMMANDS & HANDLERS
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
            "🤝 <b>NX DARK™ Refer &amp; Earn Bot</b> — প্রাইভেট চ্যাটে <b>/start</b> দিন।",
            reply_to_message_id=message.message_id,
        )
        return

    ref_from = _parse_ref_id(message.text or "")
    if ref_from and ref_from != uid:
        ensure_user(ref_from)
        with state_lock:
            if uid not in rewarded_referrals and uid not in pending_referrer_of:
                pending_referrer_of[uid] = ref_from

    if not check_access(message, is_callback=False):
        return

    got_ref = credit_referral_if_eligible(uid)
    notes = []
    if is_new and WELCOME_BONUS_COINS > 0:
        notes.append(f"Welcome +{WELCOME_BONUS_COINS}c")
    if got_ref:
        notes.append(f"Refer +{REFERRAL_REWARD_COINS}c credited to inviter")
    note_str = f"\n• <b>Bonus:</b> <code>{esc(' | '.join(notes))}</code>" if notes else ""

    send_styled_message(
        message.chat.id,
        build_welcome_text(uid, extra_note=note_str),
        reply_markup=get_main_reply_keyboard(),
        reply_to_message_id=message.message_id,
    )
    send_styled_message(
        message.chat.id,
        "<b>🎛️ QUICK ACTIONS</b>",
        reply_markup=get_user_inline_markup(uid),
    )


@bot.message_handler(func=lambda m: bool(m.text), content_types=["text"])
def handle_text(message):
    global withdraw_counter
    global REFERRAL_REWARD_COINS, DAILY_BONUS_COINS, MIN_WITHDRAW_COINS

    if message.chat and message.chat.type != "private":
        return
    if not guard_not_banned(message, is_callback=False):
        return

    user = message.from_user
    uid = int(user.id)
    register_user(user)
    txt = (message.text or "").strip()

    # Admin input sessions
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
                        f"{note}\n\n" + build_admin_panel_text(uid),
                        reply_markup=get_admin_markup(),
                    )
                else:
                    send_styled_message(
                        message.chat.id,
                        f"{note}\n\n" + build_admin_panel_text(uid),
                        reply_markup=get_admin_markup(),
                        reply_to_message_id=message.message_id,
                    )

            if act == "ADJ_UID":
                if not txt.isdigit():
                    send_styled_message(message.chat.id, "😅 সঠিক User ID লিখুন।", reply_to_message_id=message.message_id)
                    return
                target_uid = int(txt)
                ensure_user(target_uid)
                with state_lock:
                    admin_input_sessions[uid] = {"action": "ADJ_AMT", "target_uid": target_uid, "panel_msg_id": panel_mid}
                send_styled_message(message.chat.id, f"💼 <code>{target_uid}</code> — কয়েন লিখুন (যেমন: <code>+100</code> বা <code>-50</code>)।", reply_to_message_id=message.message_id)
                return

            if act == "ADJ_AMT":
                try:
                    delta = int(txt.replace(",", ""))
                except ValueError:
                    send_styled_message(message.chat.id, "😅 সঠিক সংখ্যা লিখুন।", reply_to_message_id=message.message_id)
                    return
                target_uid = int(sess["target_uid"])
                ensure_user(target_uid)
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    user_coins[target_uid] = max(0, user_coins.get(target_uid, 0) + delta)
                    new_bal = user_coins[target_uid]
                save_state()
                _done(f"✅ <code>{target_uid}</code> → <code>{new_bal} Coins</code>")
                send_styled_message(target_uid, f"💼 আপনার ওয়ালেট আপডেট হয়েছে: <code>{new_bal} Coins</code>")
                return

            if act == "BROADCAST":
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    targets = [u for u in all_known_users if u not in banned_users]
                ok_cnt = 0
                for t_uid in targets:
                    if send_styled_message(t_uid, f"<b>📢 NOTICE</b>\n\n{esc(txt)}"):
                        ok_cnt += 1
                _done(f"📢 Sent to <code>{ok_cnt}</code> users.")
                return

            if act == "GIFT_CODE":
                code = txt.upper().replace(" ", "")
                with state_lock:
                    admin_input_sessions[uid] = {"action": "GIFT_BONUS", "code": code, "panel_msg_id": panel_mid}
                send_styled_message(message.chat.id, f"🎁 <code>{esc(code)}</code> — কত Coins বোনাস?", reply_to_message_id=message.message_id)
                return

            if act == "GIFT_BONUS":
                if not txt.isdigit() or int(txt) <= 0:
                    send_styled_message(message.chat.id, "😅 সঠিক সংখ্যা লিখুন।", reply_to_message_id=message.message_id)
                    return
                code = sess["code"]
                bonus = int(txt)
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    gift_codes[code] = {"bonus_coins": bonus, "max_claims": 100, "claimed_by": set()}
                save_state()
                _done(f"✅ Gift <code>{esc(code)}</code> (+{bonus}c) তৈরি হয়েছে।")
                return

            if act == "BAN_UID":
                if not txt.isdigit():
                    send_styled_message(message.chat.id, "😅 সঠিক User ID লিখুন।", reply_to_message_id=message.message_id)
                    return
                target_uid = int(txt)
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    banned_users[target_uid] = {"reason": "Rule violation"}
                save_state()
                _done(f"🚫 Banned <code>{target_uid}</code>")
                return

            if act == "UNBAN_UID":
                if not txt.isdigit():
                    send_styled_message(message.chat.id, "😅 সঠিক User ID লিখুন।", reply_to_message_id=message.message_id)
                    return
                target_uid = int(txt)
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    banned_users.pop(target_uid, None)
                save_state()
                _done(f"✅ Unbanned <code>{target_uid}</code>")
                return

            if act == "SET_REWARDS":
                parts = txt.split()
                if len(parts) != 3 or not all(p.isdigit() for p in parts):
                    send_styled_message(message.chat.id, "😅 ফরম্যাট: <code>refer daily min_withdraw</code> (যেমন: <code>50 20 200</code>)", reply_to_message_id=message.message_id)
                    return
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    REFERRAL_REWARD_COINS = int(parts[0])
                    DAILY_BONUS_COINS = int(parts[1])
                    MIN_WITHDRAW_COINS = int(parts[2])
                save_state()
                _done("✅ Rewards updated.")
                return

            if act == "WD_REJECT_REASON":
                wid = sess["wid"]
                with state_lock:
                    admin_input_sessions.pop(uid, None)
                    w_data = pending_withdraws.pop(wid, None)
                if w_data:
                    t_uid = int(w_data["user_id"])
                    amt = int(w_data["coins"])
                    ensure_user(t_uid)
                    with state_lock:
                        user_coins[t_uid] = user_coins.get(t_uid, 0) + amt
                    save_state()
                    send_styled_message(t_uid, f"❌ Withdraw <code>{esc(wid)}</code> rejected ({esc(txt)}). <code>{amt} Coins</code> refunded.")
                _done(f"❌ Rejected <code>{esc(wid)}</code> &amp; refunded.")
                return

    # Gift code waiting
    with state_lock:
        waiting_g = uid in waiting_gift_users
    if waiting_g:
        with state_lock:
            waiting_gift_users.discard(uid)
        _, res = redeem_gift_code(uid, txt)
        send_styled_message(message.chat.id, res, reply_markup=get_main_reply_keyboard(), reply_to_message_id=message.message_id)
        return

    # Withdraw flow
    with state_lock:
        ws = withdraw_sessions.get(uid)
    if ws:
        step = ws.get("step")
        if step == "METHOD":
            method = txt.upper()
            if method not in ("BKASH", "NAGAD"):
                send_styled_message(message.chat.id, "😅 <b>BKASH</b> অথবা <b>NAGAD</b> লিখুন।", reply_to_message_id=message.message_id)
                return
            with state_lock:
                ws["method"] = method
                ws["step"] = "NUMBER"
            send_styled_message(message.chat.id, f"📱 আপনার <b>{method}</b> নাম্বার লিখুন।", reply_to_message_id=message.message_id)
            return

        if step == "NUMBER":
            digits = "".join(ch for ch in txt if ch.isdigit())
            if len(digits) < 6:
                send_styled_message(message.chat.id, "😅 সঠিক ফোন নাম্বার লিখুন।", reply_to_message_id=message.message_id)
                return
            with state_lock:
                ws["number"] = digits
                ws["step"] = "AMOUNT"
                bal = user_coins.get(uid, 0)
            send_styled_message(
                message.chat.id,
                f"💰 কত Coins উইথড্র করতে চান? (Min: <code>{MIN_WITHDRAW_COINS}</code>, Balance: <code>{bal}</code>)",
                reply_to_message_id=message.message_id,
            )
            return

        if step == "AMOUNT":
            if not txt.isdigit():
                send_styled_message(message.chat.id, "😅 সংখ্যায় Coins লিখুন।", reply_to_message_id=message.message_id)
                return
            amt = int(txt)
            with state_lock:
                bal = user_coins.get(uid, 0)
                if amt < MIN_WITHDRAW_COINS:
                    send_styled_message(message.chat.id, f"⚠️ মিনিমাম <code>{MIN_WITHDRAW_COINS} Coins</code> লাগবে।", reply_to_message_id=message.message_id)
                    return
                if amt > bal:
                    send_styled_message(message.chat.id, f"❌ ব্যালেন্স কম ({bal} Coins)।", reply_to_message_id=message.message_id)
                    return
                user_coins[uid] = bal - amt
                withdraw_counter += 1
                wid = f"WD{withdraw_counter}"
                w_data = {
                    "wid": wid,
                    "user_id": uid,
                    "user_name": get_user_name(uid),
                    "method": ws["method"],
                    "number": ws["number"],
                    "coins": amt,
                    "bdt": round(calculate_bdt(amt), 2),
                }
                pending_withdraws[wid] = w_data
                withdraw_sessions.pop(uid, None)
            save_state()
            send_styled_message(
                message.chat.id,
                f"✅ <b>Withdraw Submitted</b>\n\n• <b>ID:</b> <code>{wid}</code>\n• <b>Amount:</b> <code>{amt} Coins (~৳{w_data['bdt']:.2f})</code>",
                reply_markup=get_main_reply_keyboard(),
                reply_to_message_id=message.message_id,
            )
            for aid in ADMIN_IDS:
                send_styled_message(
                    aid,
                    f"<b>💸 NEW WITHDRAW REQUEST</b>\n\n"
                    f"• <b>ID:</b> <code>{wid}</code>\n"
                    f"• <b>User:</b> <code>{esc(w_data['user_name'])}</code> (<code>{uid}</code>)\n"
                    f"• <b>Method:</b> <code>{w_data['method']}</code> — <code>{w_data['number']}</code>\n"
                    f"• <b>Amount:</b> <code>{amt} Coins (~৳{w_data['bdt']:.2f})</code>",
                    reply_markup={
                        "inline_keyboard": [[
                            {"text": "✅ Approve", "callback_data": f"wd_app_{wid}", "style": "success"},
                            {"text": "❌ Reject", "callback_data": f"wd_rej_{wid}", "style": "danger"},
                        ]]
                    },
                )
            return

    if not check_access(message, is_callback=False):
        return

    if txt == "🤝 REFER & EARN":
        link = build_refer_link(uid)
        with state_lock:
            refs = user_refer_count.get(uid, 0)
        send_styled_message(
            message.chat.id,
            f"<b>🤝 REFER &amp; EARN</b>\n\n"
            f"• <b>Reward:</b> <code>+{REFERRAL_REWARD_COINS} Coins</code> per valid refer\n"
            f"• <b>Your Refers:</b> <code>{refs}</code>\n"
            f"• <b>Link:</b> <code>{esc(link)}</code>",
            reply_markup=get_main_reply_keyboard(),
            reply_to_message_id=message.message_id,
        )
    elif txt == "💼 MY WALLET":
        send_styled_message(message.chat.id, build_wallet_text(uid), reply_markup=get_user_inline_markup(uid), reply_to_message_id=message.message_id)
    elif txt == "🎁 DAILY BONUS":
        _, res = claim_daily_bonus(uid)
        send_styled_message(message.chat.id, res, reply_markup=get_main_reply_keyboard(), reply_to_message_id=message.message_id)
    elif txt == "🎟️ GIFT CODE":
        with state_lock:
            waiting_gift_users.add(uid)
        send_styled_message(message.chat.id, "🎟️ আপনার <b>Gift Code</b> লিখুন (যেমন: <code>FREE50</code>)।", reply_to_message_id=message.message_id)
    elif txt == "💸 WITHDRAW":
        with state_lock:
            bal = user_coins.get(uid, 0)
            if bal < MIN_WITHDRAW_COINS:
                send_styled_message(message.chat.id, f"⚠️ মিনিমাম <code>{MIN_WITHDRAW_COINS} Coins</code> লাগবে। আপনার ব্যালেন্স: <code>{bal} Coins</code>।", reply_to_message_id=message.message_id)
                return
            withdraw_sessions[uid] = {"step": "METHOD"}
        send_styled_message(message.chat.id, "💸 উইথড্র মেথড লিখুন: <code>BKASH</code> অথবা <code>NAGAD</code>।", reply_to_message_id=message.message_id)
    elif txt == "🏆 TOP REFERRERS":
        send_styled_message(message.chat.id, build_leaderboard_text(), reply_markup=get_main_reply_keyboard(), reply_to_message_id=message.message_id)
    elif txt == "📖 HOW TO EARN":
        send_styled_message(message.chat.id, build_how_to_earn_text(), reply_markup=get_main_reply_keyboard(), reply_to_message_id=message.message_id)
    elif txt == "🎧 SUPPORT":
        send_styled_message(
            message.chat.id,
            f"<b>🎧 SUPPORT DESK</b>\n\n• <b>Contact:</b> {esc(SUPPORT_USERNAME)}",
            reply_markup={"inline_keyboard": [[{"text": f"Chat {SUPPORT_USERNAME}", "url": f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}", "style": "primary"}]]},
            reply_to_message_id=message.message_id,
        )
    else:
        send_styled_message(message.chat.id, build_welcome_text(uid), reply_markup=get_main_reply_keyboard(), reply_to_message_id=message.message_id)


@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    if not guard_not_banned(call, is_callback=True):
        return
    user = call.from_user
    uid = int(user.id)
    register_user(user)
    chat_id = call.message.chat.id if call.message else uid
    msg_id = call.message.message_id if call.message else None
    data = call.data or ""

    if data == "verify_join":
        if verify_channel_member(user, fallback=True):
            got_ref = credit_referral_if_eligible(uid)
            bot.answer_callback_query(call.id, "✅ Verified!")
            try:
                if call.message:
                    bot.delete_message(chat_id, msg_id)
            except Exception:
                pass
            note = f"\n• <b>Refer Bonus:</b> <code>+{REFERRAL_REWARD_COINS}c</code> credited!" if got_ref else ""
            send_styled_message(chat_id, build_welcome_text(uid, extra_note=note), reply_markup=get_main_reply_keyboard())
        else:
            bot.answer_callback_query(call.id, "❌ আগে চ্যানেলে জয়েন করুন!", show_alert=True)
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
            save_state()
            bot.answer_callback_query(call.id, "✅ Approved!")
            edit_styled_message(chat_id, msg_id, f"✅ Approved <code>{esc(wid)}</code> ({w['coins']}c → {w['user_id']}).")
            send_styled_message(int(w["user_id"]), f"🎉 Withdraw <code>{esc(wid)}</code> (<code>{w['coins']} Coins</code>) approved &amp; sent!")
        else:
            with state_lock:
                if wid not in pending_withdraws:
                    bot.answer_callback_query(call.id, "⚠️ আগেই প্রসেস হয়েছে।", show_alert=True)
                    return
                admin_input_sessions[uid] = {"action": "WD_REJECT_REASON", "wid": wid, "panel_msg_id": msg_id}
            bot.answer_callback_query(call.id, "❌ Reason লিখুন...")
            edit_styled_message(chat_id, msg_id, f"❌ Reject <code>{esc(wid)}</code> — কারণ লিখুন।", reply_markup=with_back_button({}))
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
                edit_styled_message(chat_id, msg_id, "📭 কোনো পেন্ডিং উইথড্র নেই।", reply_markup=with_back_button({}))
                return
            lines = ["<b>💸 PENDING WITHDRAWS</b>\n"]
            for w in items:
                lines.append(f"• <code>{w['wid']}</code> — <code>{w['user_id']}</code> | {w['method']} <code>{w['number']}</code> | <code>{w['coins']}c</code>")
            edit_styled_message(chat_id, msg_id, "\n".join(lines), reply_markup=with_back_button({}))
        elif data == "adm_users":
            with state_lock:
                uids = sorted(all_known_users)[:40]
                lines = [f"<b>👥 USERS ({len(all_known_users)})</b>\n"]
                for i, u in enumerate(uids, 1):
                    lines.append(f"{i}. <code>{u}</code> — {esc(user_display_names.get(u, ''))} | <code>{user_coins.get(u, 0)}c</code> | Ref:<code>{user_refer_count.get(u, 0)}</code>")
            edit_styled_message(chat_id, msg_id, "\n".join(lines), reply_markup=with_back_button({}))
        elif data == "adm_adj_coins":
            with state_lock:
                admin_input_sessions[uid] = {"action": "ADJ_UID", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "💼 User ID লিখুন।", reply_markup=with_back_button({}))
        elif data == "adm_broadcast":
            with state_lock:
                admin_input_sessions[uid] = {"action": "BROADCAST", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "📢 ব্রডকাস্ট মেসেজ লিখুন।", reply_markup=with_back_button({}))
        elif data == "adm_gift_create":
            with state_lock:
                admin_input_sessions[uid] = {"action": "GIFT_CODE", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "🎁 নতুন Gift Code লিখুন।", reply_markup=with_back_button({}))
        elif data == "adm_gift_list":
            with state_lock:
                lines = ["<b>🎁 GIFT CODES</b>\n"] + [
                    f"• <code>{esc(k)}</code> → +{v['bonus_coins']}c ({len(v.get('claimed_by', set()))}/{v.get('max_claims', 100)})"
                    for k, v in gift_codes.items()
                ]
            edit_styled_message(chat_id, msg_id, "\n".join(lines), reply_markup=with_back_button({}))
        elif data == "adm_ban":
            with state_lock:
                admin_input_sessions[uid] = {"action": "BAN_UID", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "🚫 Ban করার User ID লিখুন।", reply_markup=with_back_button({}))
        elif data == "adm_unban":
            with state_lock:
                admin_input_sessions[uid] = {"action": "UNBAN_UID", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "✅ Unban করার User ID লিখুন।", reply_markup=with_back_button({}))
        elif data == "adm_set_rewards":
            with state_lock:
                admin_input_sessions[uid] = {"action": "SET_REWARDS", "panel_msg_id": msg_id}
            edit_styled_message(chat_id, msg_id, "⚙️ লিখুন: <code>refer daily min_withdraw</code> (যেমন: <code>50 20 200</code>)", reply_markup=with_back_button({}))
        elif data == "adm_backup":
            save_state(make_backup=True)
            bot.answer_callback_query(call.id, "💾 Backup saved!")
            edit_styled_message(chat_id, msg_id, "💾 Backup saved.\n\n" + build_admin_panel_text(uid), reply_markup=get_admin_markup())
        return

    if not check_access(call, is_callback=True):
        return

    if data == "usr_refer":
        bot.answer_callback_query(call.id, "🤝 Refer Link")
        edit_styled_message(chat_id, msg_id, f"🤝 <b>Your Refer Link:</b>\n<code>{esc(build_refer_link(uid))}</code>", reply_markup=get_user_inline_markup(uid))
    elif data == "usr_daily":
        _, res = claim_daily_bonus(uid)
        bot.answer_callback_query(call.id, "🎁 Bonus")
        edit_styled_message(chat_id, msg_id, res, reply_markup=get_user_inline_markup(uid))
    elif data == "usr_withdraw":
        with state_lock:
            bal = user_coins.get(uid, 0)
            if bal < MIN_WITHDRAW_COINS:
                bot.answer_callback_query(call.id, f"⚠️ Min {MIN_WITHDRAW_COINS} Coins!", show_alert=True)
                return
            withdraw_sessions[uid] = {"step": "METHOD"}
        bot.answer_callback_query(call.id, "💸 Withdraw")
        edit_styled_message(chat_id, msg_id, "💸 উইথড্র মেথড লিখুন: <code>BKASH</code> অথবা <code>NAGAD</code>।")
    elif data == "usr_top":
        bot.answer_callback_query(call.id, "🏆 Leaderboard")
        edit_styled_message(chat_id, msg_id, build_leaderboard_text(), reply_markup=get_user_inline_markup(uid))


# ==========================================
# POLLING LOOP
# ==========================================
def register_commands():
    try:
        bot.set_my_commands([
            types.BotCommand("start", "Start & refer dashboard"),
            types.BotCommand("help", "How to earn"),
        ])
    except Exception:
        pass


def start_polling():
    wait = 5
    while True:
        try:
            reset_webhook_cleanly()
            bot.polling(none_stop=True, timeout=20, long_polling_timeout=15)
            wait = 5
        except ApiTelegramException as e:
            if "409" in str(e).lower() or "conflict" in str(e).lower():
                time.sleep(wait)
                reset_webhook_cleanly()
                wait = min(20, wait + 4)
            else:
                logging.error(f"Polling error: {e}")
                time.sleep(2)
        except Exception as e:
            logging.error(f"Unexpected polling error: {e}")
            time.sleep(2)


if __name__ == "__main__":
    reset_webhook_cleanly()
    threading.Thread(target=start_web_server, daemon=True).start()
    threading.Thread(target=start_self_keepalive, daemon=True).start()
    threading.Thread(target=register_commands, daemon=True).start()
    start_polling()
