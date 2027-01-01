#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست دودی محلی pharaoh-multi-bot — بدون شبکهٔ واقعی، با سرور جعلی."""

import http.server
import importlib.util
import json
import logging
import os
import sys
import threading

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # پوشهٔ پروژه
STATE = {"sent": [], "answered": [], "fail_timeout_once": True}


class Fake(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        method = self.path.rsplit("/", 1)[-1]

        if method == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "T",
                      "username": "pharaoh_test_bot"}
        elif method == "sendMessage":
            STATE["sent"].append(body)
            result = {"message_id": len(STATE["sent"])}
        elif method == "answerCallbackQuery":
            STATE["answered"].append(body)
            result = True
        elif method == "getUpdates":
            if "timeout" in body and STATE["fail_timeout_once"]:
                STATE["fail_timeout_once"] = False
                payload = json.dumps({"ok": False,
                                      "description": "Bad Request: parameter [timeout] is not supported"}).encode()
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            result = []
        else:
            result = {}

        payload = json.dumps({"ok": True, "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def load_bot_module():
    spec = importlib.util.spec_from_file_location("bot", os.path.join(BASE, "bot.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    logging.basicConfig(level=logging.ERROR)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fake_base = "http://127.0.0.1:%d/bot{token}/{method}" % port
    os.environ["PHARAOH_API_BASE_SOROUSH"] = fake_base
    os.environ["PHARAOH_API_BASE_BALE"] = fake_base

    bot = load_bot_module()
    checks = 0

    # ۱) getMe
    soroush = bot.BotAPI("soroush", "123:fake")
    me = soroush.get_me()
    assert me["username"] == "pharaoh_test_bot", me
    checks += 1
    print("ok  getMe")

    # ۲) /start روی سروش‌پلاس — بدون دکمهٔ شیشه‌ای
    STATE["sent"].clear()
    msg = {"message_id": 10, "chat": {"id": 555},
           "from": {"id": 42, "first_name": "آریا"}, "text": "/start"}
    bot.handle_update(soroush, {"update_id": 1, "message": msg})
    assert STATE["sent"], "پیام خوش‌آمد ارسال نشد"
    assert "به معبد خوش آمدی آریا" in STATE["sent"][0]["text"], STATE["sent"][0]
    assert "reply_markup" not in STATE["sent"][0], STATE["sent"][0]
    checks += 1
    print("ok  /start (soroush, بدون کیبورد)")

    # ۳) /start روی بله — با دکمهٔ شیشه‌ای
    bale = bot.BotAPI("bale", "456:fake")
    STATE["sent"].clear()
    bot.handle_update(bale, {"update_id": 2, "message": msg})
    assert "reply_markup" in STATE["sent"][0], STATE["sent"][0]
    assert STATE["sent"][0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "support"
    checks += 1
    print("ok  /start (bale, با کیبورد)")

    # ۴) /support با ادمین تنظیم‌شده
    os.environ["PHARAOH_ADMIN_CHAT_ID_SOROUSH"] = "999"
    STATE["sent"].clear()
    bot.handle_update(soroush, {"update_id": 3, "message": {
        "message_id": 11, "chat": {"id": 555},
        "from": {"id": 42, "first_name": "آریa"}, "text": "/support سلام، مشکل دارم"}})
    admin_msgs = [m for m in STATE["sent"] if m["chat_id"] == "999"]
    assert admin_msgs and "سلام، مشکل دارم" in admin_msgs[0]["text"], STATE["sent"]
    user_ok = [m for m in STATE["sent"] if m["chat_id"] == 555 and "رسید" in m["text"]]
    assert user_ok, STATE["sent"]
    checks += 1
    print("ok  /support (ارسال به ادمین + تأیید به کاربر)")

    # ۵) دستور ناشناخته
    STATE["sent"].clear()
    bot.handle_update(soroush, {"update_id": 4, "message": {
        "message_id": 12, "chat": {"id": 555}, "from": {"id": 42}, "text": "/xyz"}})
    assert STATE["sent"] and "نمی‌شناسم" in STATE["sent"][0]["text"], STATE["sent"]
    checks += 1
    print("ok  دستور ناشناخته")

    # ۶) callback روی بله
    STATE["sent"].clear(); STATE["answered"].clear()
    cb = {"update_id": 5, "callback_query": {
        "id": "cb1", "data": "help",
        "message": {"message_id": 7, "chat": {"id": 555},
                    "from": {"id": 42, "first_name": "A"}},
        "from": {"id": 77, "first_name": "B"}}}
    bot.handle_update(bale, cb)
    assert STATE["answered"] and STATE["answered"][0]["callback_query_id"] == "cb1", STATE["answered"]
    assert any("راهنمای فرعون" in m["text"] for m in STATE["sent"]), STATE["sent"]
    checks += 1
    print("ok  callback (help)")

    # ۷) fallback حذف پارامتر timeout در getUpdates
    fresh = bot.BotAPI("soroush", "123:fake")
    STATE["fail_timeout_once"] = True
    result = fresh.get_updates(0, timeout=50)
    assert result == [] and fresh._no_timeout_param, (result, fresh._no_timeout_param)
    checks += 1
    print("ok  getUpdates بدون پارامتر timeout")

    server.shutdown()
    print("ALL TESTS PASSED (%d)" % checks)


if __name__ == "__main__":
    main()
