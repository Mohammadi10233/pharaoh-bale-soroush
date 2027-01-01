#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pharaoh Multi-Bot — «فرعون» روی بله و سروش‌پلاس با یک کد.

هر دو پلتفرم API سازگار با تلگرام دارند؛ این فایل بدون کتابخانهٔ تلگرام،
مستقیم با HTTP کار می‌کند و روی هر دو اجرا می‌شود.

اجرا:
    python3 bot.py --platform soroush
    python3 bot.py --platform bale

توکن‌ها (به ترتیب اولویت):
    1) PHARAOH_TOKEN_<PLATFORM>   مثال: PHARAOH_TOKEN_SOROUSH
    2) PHARAOH_TOKEN
    3) فایل .env کنار همین اسکریپت
"""

import argparse
import logging
import os
import signal
import sys
import time
from typing import Optional

import requests

LOG = logging.getLogger("pharaoh")

PLATFORMS = {
    "soroush": {
        # تأییدشده به‌صورت زنده (getMe و getUpdates)
        "api": "https://api.splus.ir/bot{token}/{method}",
        "callbacks": False,  # تا پشتیبانی callback در پنل سروش‌پلاس تأیید شود، پیش‌فرض خاموش
    },
    "bale": {
        # طبق مستندات رسمی بله
        "api": "https://api.bale.ai/bot{token}/{method}",
        "callbacks": True,
    },
}

WELCOME = (
    "به معبد خوش آمدی {name}\n\n"
    "من فرعون هستم؛ دستیار معبد روی همین پیام‌رسان.\n"
    "بازی کامل امپراطوری به‌تدریج به اینجا منتقل می‌شود؛ تا آن موقع در خدمتم.\n\n"
    "دستورها:\n"
    "/help — راهنما\n"
    "/support <متن> — ارسال پیام به پشتیبانی\n"
    "/id — شناسهٔ شما\n"
    "/ping — تست زنده بودن"
)

HELP = (
    "راهنمای فرعون\n\n"
    "/start — خوش‌آمد و منوی اصلی\n"
    "/help — همین راهنما\n"
    "/support <متن> — پیام شما به پشتیبانی می‌رسد\n"
    "/id — شناسهٔ چت و کاربر شما\n"
    "/ping — پاسخ سریع برای اطمینان از آنلاین بودن\n\n"
    "بقیهٔ بخش‌های بازی (پروفایل، منابع، فروشگاه و...) در حال انتقال به این پیام‌رسان است."
)

SUPPORT_OK = "پیامت به پشتیبانی رسید؛ به‌زودی جواب می‌گیری."
SUPPORT_NO_ADMIN = (
    "پشتیبانی هنوز تنظیم نشده است.\n"
    "مدیر باید شناسهٔ چت خودش را در PHARAOH_ADMIN_CHAT_ID_{platform} بگذارد."
)
SUPPORT_NO_TEXT = "بعد از /support متن پیامت را بنویس.\nمثال: /support سلام، مشکل دارم"
UNKNOWN_CMD = "این دستور را نمی‌شناسم. /help را ببین."


def load_dotenv(path: str) -> None:
    """خواندن فایل .env ساده (KEY=VALUE) بدون کتابخانهٔ اضافه."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    except FileNotFoundError:
        pass


class BotAPIError(RuntimeError):
    pass


class BotAPI:
    def __init__(self, platform: str, token: str):
        if platform not in PLATFORMS:
            raise ValueError("پلتفرم ناشناخته: %s" % platform)
        self.platform = platform
        self.token = token
        self.cfg = PLATFORMS[platform]
        base = os.getenv("PHARAOH_API_BASE_%s" % platform.upper())
        self.api = base or self.cfg["api"]
        self.parse_mode = os.getenv("PHARAOH_PARSE_MODE_%s" % platform.upper()) or None
        cb_env = os.getenv("PHARAOH_CALLBACKS_%s" % platform.upper())
        if cb_env is not None:
            self.callbacks = cb_env.strip().lower() in ("1", "true", "yes", "on")
        else:
            self.callbacks = bool(self.cfg.get("callbacks"))
        self.http = requests.Session()
        self._no_timeout_param = False

    def call(self, method: str, payload: Optional[dict] = None):
        url = self.api.format(token=self.token, method=method)
        payload = dict(payload or {})
        if method.startswith("send") and self.parse_mode:
            payload.setdefault("parse_mode", self.parse_mode)
        last = None
        for attempt in range(1, 6):
            try:
                resp = self.http.post(url, json=payload, timeout=65)
                data = resp.json()
            except (requests.RequestException, ValueError) as exc:
                last = "%s: %s" % (type(exc).__name__, exc)
            else:
                if isinstance(data, dict) and data.get("ok"):
                    return data.get("result")
                last = "%s -> HTTP %s %s" % (method, resp.status_code, data)
                if 400 <= resp.status_code < 500 and resp.status_code != 429:
                    # توکن اشتباه یا درخواست نامعتبر: تکرار فایده ندارد
                    raise BotAPIError(last)
            wait = min(2 ** attempt, 30)
            LOG.warning("%s ناموفق (%s)؛ تلاش %d/5 تا %s ثانیه دیگر", method, last, attempt, wait)
            time.sleep(wait)
        raise BotAPIError("%s بعد از ۵ تلاش ناموفق: %s" % (method, last))

    # ---------- متدهای API ----------
    def get_me(self):
        return self.call("getMe")

    def send_message(self, chat_id, text: str, reply_markup=None, reply_to=None):
        payload = {"chat_id": chat_id, "text": text}
        if reply_to:
            payload["reply_to_message_id"] = reply_to
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.call("sendMessage", payload)

    def edit_message_text(self, chat_id, message_id, text: str, reply_markup=None):
        payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.call("editMessageText", payload)

    def answer_callback(self, callback_id, text: Optional[str] = None):
        payload = {"callback_query_id": callback_id}
        if text:
            payload["text"] = text
        return self.call("answerCallbackQuery", payload)

    def get_updates(self, offset: int = 0, timeout: int = 50):
        payload = {"offset": offset}
        if timeout and not self._no_timeout_param:
            payload["timeout"] = timeout
        try:
            return self.call("getUpdates", payload)
        except BotAPIError as exc:
            # بعضی پلتفرم‌ها پارامتر timeout را نمی‌شناسند؛ یک‌بار بدون آن تلاش می‌کنیم
            if "timeout" in str(exc) and not self._no_timeout_param:
                self._no_timeout_param = True
                return self.call("getUpdates", {"offset": offset})
            raise


def main_menu_keyboard():
    return {
        "inline_keyboard": [
            [
                {"text": "پشتیبانی", "callback_data": "support"},
                {"text": "راهنما", "callback_data": "help"},
            ],
            [
                {"text": "شناسهٔ من", "callback_data": "id"},
                {"text": "زنده‌بودن", "callback_data": "ping"},
            ],
        ]
    }


# ---------- هندلرها ----------
def _chat_id(msg):
    return (msg.get("chat") or {}).get("id")


def _name(msg):
    return (msg.get("from") or {}).get("first_name") or "رفیق"


def cmd_start(bot: BotAPI, msg: dict, reply_to=None):
    cid = _chat_id(msg)
    if not cid:
        return
    text = WELCOME.format(name=_name(msg))
    kb = main_menu_keyboard() if bot.callbacks else None
    bot.send_message(cid, text, reply_markup=kb, reply_to=reply_to)


def cmd_help(bot: BotAPI, msg: dict, reply_to=None):
    cid = _chat_id(msg)
    if cid:
        bot.send_message(cid, HELP, reply_to=reply_to)


def cmd_ping(bot: BotAPI, msg: dict, reply_to=None):
    cid = _chat_id(msg)
    if cid:
        bot.send_message(cid, "زنده‌ام و در خدمتم.", reply_to=reply_to)


def cmd_id(bot: BotAPI, msg: dict, reply_to=None):
    cid = _chat_id(msg)
    if not cid:
        return
    user = msg.get("from") or {}
    text = "شناسهٔ چت: %s\nشناسهٔ کاربر: %s" % (cid, user.get("id"))
    bot.send_message(cid, text, reply_to=reply_to)


def cmd_support(bot: BotAPI, msg: dict, reply_to=None):
    cid = _chat_id(msg)
    if not cid:
        return
    parts = (msg.get("text") or "").split(maxsplit=1)
    body = parts[1].strip() if len(parts) > 1 else ""
    admin = (os.getenv("PHARAOH_ADMIN_CHAT_ID_%s" % bot.platform.upper())
             or os.getenv("PHARAOH_ADMIN_CHAT_ID"))
    if not admin:
        bot.send_message(cid, SUPPORT_NO_ADMIN.format(platform=bot.platform.upper()), reply_to=reply_to)
        return
    if not body:
        bot.send_message(cid, SUPPORT_NO_TEXT, reply_to=reply_to)
        return
    report = "پشتیبانی (%s) — از %s (chat %s):\n%s" % (bot.platform, _name(msg), cid, body)
    try:
        bot.send_message(admin, report)
    except BotAPIError:
        LOG.exception("ارسال پیام پشتیبانی به ادمین ناموفق بود")
        bot.send_message(cid, "ارسال فعلاً با خطا روبه‌رو شد؛ کمی بعد دوباره تلاش کن.", reply_to=reply_to)
        return
    bot.send_message(cid, SUPPORT_OK, reply_to=reply_to)


COMMANDS = {
    "/start": cmd_start,
    "/help": cmd_help,
    "/ping": cmd_ping,
    "/id": cmd_id,
    "/support": cmd_support,
}


def handle_update(bot: BotAPI, update: dict):
    cb = update.get("callback_query")
    if cb:
        if not bot.callbacks:
            return
        msg = cb.get("message") or {}
        cid = _chat_id(msg)
        if not cid:
            return
        try:
            bot.answer_callback(cb.get("id"))
        except BotAPIError:
            pass
        data = cb.get("data") or ""
        clicker = dict(cb.get("from") or msg.get("from") or {})
        if data == "help":
            cmd_help(bot, msg)
        elif data == "ping":
            cmd_ping(bot, msg)
        elif data == "id":
            m = dict(msg)
            m["from"] = clicker
            cmd_id(bot, m)
        elif data == "support":
            bot.send_message(cid, SUPPORT_NO_TEXT)
        return

    msg = update.get("message")
    if not msg:
        return
    text = msg.get("text") or ""
    if not text.startswith("/"):
        return
    command = text.split()[0].split("@")[0]
    handler = COMMANDS.get(command)
    if handler:
        handler(bot, msg, reply_to=msg.get("message_id"))
    else:
        cid = _chat_id(msg)
        if cid:
            bot.send_message(cid, UNKNOWN_CMD, reply_to=msg.get("message_id"))


_STOP = False


def _on_term(signum, frame):
    global _STOP
    _STOP = True


def poll(bot: BotAPI, max_hours: Optional[float] = None):
    global _STOP
    offset = 0
    started = time.time()
    LOG.info("polling روی %s آغاز شد", bot.platform)
    while not _STOP:
        if max_hours and time.time() - started > max_hours * 3600:
            LOG.info("به سقف %.1f ساعت رسیدیم؛ خروج تمیز", max_hours)
            break
        try:
            updates = bot.get_updates(offset=offset, timeout=50)
        except BotAPIError as exc:
            LOG.error("getUpdates ناموفق: %s", exc)
            time.sleep(5)
            continue
        for update in updates or []:
            offset = max(offset, int(update.get("update_id", 0)) + 1)
            try:
                handle_update(bot, update)
            except BotAPIError as exc:
                LOG.error("خطا در هندلر: %s", exc)
            except Exception:
                LOG.exception("خطای غیرمنتظره در هندلر")
        if not updates:
            time.sleep(1)
    # تأیید نهایی آفست: پیام‌های پردازش‌شده بعد از ری‌استارت تکرار نمی‌شوند
    try:
        bot.get_updates(offset=offset, timeout=0)
    except BotAPIError:
        pass
    LOG.info("polling روی %s متوقف شد", bot.platform)


def main():
    parser = argparse.ArgumentParser(description="Pharaoh Multi-Bot — فرعون روی بله و سروش‌پلاس")
    parser.add_argument("--platform", required=True, choices=sorted(PLATFORMS))
    parser.add_argument("--max-hours", type=float, default=None,
                        help="پس از این مدت (ساعت) تمیز خارج شو — برای GitHub Actions")
    args = parser.parse_args()

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    token = os.getenv("PHARAOH_TOKEN_%s" % args.platform.upper()) or os.getenv("PHARAOH_TOKEN")
    if not token:
        sys.exit("توکن تنظیم نشده: PHARAOH_TOKEN_%s یا PHARAOH_TOKEN" % args.platform.upper())

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)

    bot = BotAPI(args.platform, token)
    try:
        me = bot.get_me()
    except BotAPIError as exc:
        sys.exit("اتصال اولیه ناموفق (%s): %s" % (args.platform, exc))
    LOG.info("متصل: @%s (id=%s) روی %s", me.get("username"), me.get("id"), args.platform)

    while not _STOP:
        try:
            poll(bot, args.max_hours)
            break
        except Exception:
            LOG.exception("حلقهٔ polling با خطا متوقف شد؛ ۵ ثانیه دیگر از نو")
            time.sleep(5)


if __name__ == "__main__":
    main()
