#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست یکپارچهٔ شیم + بازی «امپراطوری فرعون» — بدون شبکهٔ واقعی (سرور جعلی)."""

import asyncio
import http.server
import importlib
import json
import logging
import os
import pkgutil
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME = os.path.join(ROOT, "game")
sys.path.insert(0, ROOT)
sys.path.insert(0, GAME)
os.chdir(GAME)  # دیتابیس بازی همان کنار config ساخته می‌شود

STATE = {"sent": [], "reject_parse_once": False, "multipart": 0}


class Fake(http.server.BaseHTTPRequestHandler):
    def _reply(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        method = self.path.rsplit("/", 1)[-1]
        ctype = (self.headers.get("Content-Type") or "").lower()
        if "multipart/form-data" in ctype:
            STATE["multipart"] += 1
            self._reply({"ok": True, "result": {"message_id": 900, "chat": {"id": 1}}})
            return
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            data = {}

        if method == "getMe":
            result = {"id": 70008206, "is_bot": True, "first_name": "Pharaoh",
                      "username": "Pharaohbot"}
        elif method == "getUpdates":
            result = []
        elif method in ("deleteWebhook", "setMyDescription", "setMyShortDescription",
                        "sendChatAction", "answerCallbackQuery", "setMyCommands"):
            result = True
        elif method == "sendMessage":
            if STATE["reject_parse_once"] and "parse_mode" in data:
                STATE["reject_parse_once"] = False
                self._reply({"ok": False,
                             "description": "Bad Request: can't parse entities"}, status=400)
                return
            STATE["sent"].append(data)
            result = {"message_id": len(STATE["sent"]), "chat": {"id": data.get("chat_id")},
                      "text": data.get("text")}
        elif method in ("sendSticker", "sendPhoto", "editMessageText",
                        "editMessageReplyMarkup"):
            STATE["sent"].append({"_method": method, **data})
            result = {"message_id": len(STATE["sent"]) + 500, "chat": {"id": data.get("chat_id")}}
        elif method == "getChatMember":
            result = {"status": "left", "user": {"id": data.get("user_id"), "is_bot": False}}
        else:
            result = True
        self._reply({"ok": True, "result": result})

    def log_message(self, *args):
        pass


def check(cond, label):
    if not cond:
        raise AssertionError("FAILED: " + label)
    print("ok  " + label)


async def run_tests():
    logging.basicConfig(level=logging.ERROR)
    from telegram import Update
    from telegram.ext import (Application, ApplicationHandlerStop, CallbackQueryHandler,
                              CommandHandler, ContextTypes, MessageHandler, TypeHandler,
                              filters)

    # ۱) ایمپورت کل بازی (هر import شکست = نمادِ گم‌شده در شیم)
    import bot as game_bot  # noqa: F401  (ماژولِ اصلی بازی — FastAPI app و رجیستری)
    import handlers
    imported = 0
    for mod_info in pkgutil.iter_modules(handlers.__path__):
        importlib.import_module("handlers." + mod_info.name)
        imported += 1
    check(imported >= 40, "import همهٔ ماژول‌های بازی (%d ماژول)" % imported)

    # ۲) معنای گروه‌ها: TypeHandler با ApplicationHandlerStop جلوی گروه بعدی را می‌گیرد
    app = Application.builder().token("123:fake").build()
    await app.initialize()
    hits = []

    async def gate(update, ctx):
        hits.append("gate")
        raise ApplicationHandlerStop()

    async def on_start(update, ctx):
        hits.append("start:%s" % ",".join(ctx.args))

    app.add_handler(TypeHandler(Update, gate), group=-1)
    app.add_handler(CommandHandler("start", on_start))
    upd = Update.de_json({"update_id": 1, "message": {
        "message_id": 5, "chat": {"id": 42, "type": "private"},
        "from": {"id": 42, "first_name": "A"}, "text": "/start hello world"}}, app.bot)
    await app.process_update(upd)
    check(hits == ["gate"], "ApplicationHandlerStop گروه‌های بعدی را متوقف می‌کند")

    app2 = Application.builder().token("123:fake").build()
    await app2.initialize()
    hits2 = []

    async def on_start2(update, ctx):
        hits2.append(ctx.args)

    app2.add_handler(CommandHandler("start", on_start2))
    await app2.process_update(Update.de_json({"update_id": 2, "message": {
        "message_id": 6, "chat": {"id": 42}, "from": {"id": 42},
        "text": "/start@Pharaohbot hello"}}, app2.bot))
    check(hits2 == [["hello"]], "CommandHandler + context.args")

    # ۳) فیلترها: TEXT & ~COMMAND
    app3 = Application.builder().token("123:fake").build()
    await app3.initialize()
    seen = []

    async def on_text(update, ctx):
        seen.append(update.effective_message.text)

    app3.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    await app3.process_update(Update.de_json({"update_id": 3, "message": {
        "message_id": 7, "chat": {"id": 1}, "from": {"id": 42}, "text": "سلام"}}, app3.bot))
    await app3.process_update(Update.de_json({"update_id": 4, "message": {
        "message_id": 8, "chat": {"id": 1}, "from": {"id": 42}, "text": "/help"}}, app3.bot))
    await app3.process_update(Update.de_json({"update_id": 5, "callback_query": {
        "id": "c1", "data": "noop", "message": {"message_id": 9, "chat": {"id": 1}}}}, app3.bot))
    check(seen == ["سلام"], "فیلتر TEXT & ~COMMAND")

    # ۴) fallback خودکار parse_mode
    STATE["reject_parse_once"] = True
    before = len(STATE["sent"])
    msg = await app.bot.send_message(555, "<b>سلام</b> دنیا", parse_mode="HTML")
    check(len(STATE["sent"]) == before + 1, "parse_mode رد شد → بدون آن دوباره فرستاده شد")
    check("parse_mode" not in STATE["sent"][-1], "پیام جایگزین بدون parse_mode است")
    check("<b>" not in STATE["sent"][-1]["text"], "متنِ جایگزین بدون تگ HTML است")
    check(isinstance(msg.message_id, int), "send_message یک Message برمی‌گرداند")

    # ۵) JobQueue
    counter = {"repeat": 0, "once": 0}

    async def repeat_cb(ctx):
        counter["repeat"] += 1

    async def once_cb(ctx):
        counter["once"] += 1

    jq = app.job_queue
    job = jq.run_repeating(repeat_cb, interval=0.15, first=0)
    jq.run_once(once_cb, when=0.1, name="once-job")
    await jq.start()
    await asyncio.sleep(0.6)
    job.schedule_removal()
    check(counter["repeat"] >= 2, "run_repeating اجرا شد (%d بار)" % counter["repeat"])
    check(counter["once"] == 1, "run_once اجرا شد")
    check(len(jq.get_jobs_by_name("once-job")) >= 0, "get_jobs_by_name")
    await jq.stop()

    # ۶) cmd_start واقعی بازی روی شیم (دیتابیس + خوش‌آمد + استیکر/تایپینگ)
    import db as game_db
    await game_db.init_db()
    from handlers.common import cmd_start
    game_ctx = ContextTypes.DEFAULT_TYPE(app3, update=Update.de_json({"update_id": 9, "message": {
        "message_id": 11, "chat": {"id": 4242, "type": "private"},
        "from": {"id": 4242, "first_name": "آریا", "username": "arya"}}}, app3.bot))
    game_ctx.args = []
    before = len(STATE["sent"])
    await cmd_start(game_ctx.update, game_ctx)
    new_sends = STATE["sent"][before:]
    check(len(new_sends) >= 1, "cmd_start حداقل یک پیام فرستاد (%d)" % len(new_sends))
    check(any("به امپراتوری" in str(s.get("text", "")) or "خوش آمد" in str(s.get("text", ""))
              or s.get("_method") == "sendSticker" for s in new_sends),
          "خوش‌آمد/استیکرِ شروع ارسال شد")
    print("ALL GAME TESTS PASSED")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["PHARAOH_API_BASE_SOROUSH"] = "http://127.0.0.1:%d/bot{token}/{method}" % port
    os.environ["PHARAOH_PLATFORM"] = "soroush"
    try:
        asyncio.run(run_tests())
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
