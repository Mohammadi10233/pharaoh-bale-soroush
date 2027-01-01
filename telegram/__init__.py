# -*- coding: utf-8 -*-
"""Shim سازگار با python-telegram-bot 22 برای پلتفرم‌های Telegram-like (سروش‌پلاس، بله).

فقط زیرمجموعه‌ای که بازی «امپراطوری فرعون» استفاده می‌کند پیاده شده است:
Update/Message/User/Chat/CallbackQuery، کیبوردها، Bot (send_message, edit_message_text,
send_photo, send_sticker, ...) با fallback خودکار (اگر پلتفرم parse_mode یا reply_markup
را نشناسد، بدون آن‌ها دوباره می‌فرستد تا پیام گم نشود).

پلتفرم با PHARAOH_PLATFORM انتخاب می‌شود (پیش‌فرض soroush) و آدرس API با
PHARAOH_API_BASE_<PLATFORM> قابل override است.
"""
import logging
import os
import re

import httpx

from .error import (BadRequest, ChatMigrated, Conflict, Forbidden, InvalidToken,
                    NetworkError, RetryAfter, TelegramError, TimedOut)
from .request import HTTPXRequest  # noqa: F401  (برای سازگاری با import‌های بازی)

LOG = logging.getLogger("telegram.shim")

DEFAULTS = {
    "soroush": "https://api.splus.ir/bot{token}/{method}",
    "bale": "https://api.bale.ai/bot{token}/{method}",
}


def _platform():
    return (os.getenv("PHARAOH_PLATFORM") or "soroush").strip().lower()


def _map_error(desc):
    low = (desc or "").lower()
    if "unauthorized" in low or "invalid token" in low or "token" in low:
        return InvalidToken(desc)
    if "forbidden" in low or "bot was blocked" in low or "kicked" in low:
        return Forbidden(desc)
    if "too many requests" in low or "flood" in low or "retry after" in low:
        return RetryAfter(desc)
    if "migrate" in low:
        return ChatMigrated(desc)
    if "conflict" in low or "terminated by other" in low:
        return Conflict(desc)
    return BadRequest(desc)


class ChatAction:
    TYPING = "typing"
    UPLOAD_PHOTO = "upload_photo"
    UPLOAD_DOCUMENT = "upload_document"
    CHOOSE_STICKER = "choose_sticker"
    FIND_LOCATION = "find_location"
    RECORD_VIDEO = "record_video"
    RECORD_VIDEO_NOTE = "record_video_note"
    RECORD_VOICE = "record_voice"


class ParseMode:
    HTML = "HTML"
    MARKDOWN = "Markdown"
    MARKDOWN_V2 = "MarkdownV2"


class TelegramObject:
    def __init__(self, **kwargs):
        self._bot = None
        self._raw = {}
        for k, v in kwargs.items():
            setattr(self, k, v)

    @classmethod
    def de_json(cls, data, bot):
        if data is None:
            return None
        obj = cls()
        obj._bot = bot
        obj._raw = data if isinstance(data, dict) else {}
        if isinstance(data, dict):
            for k, v in data.items():
                setattr(obj, k, v)
        obj._finalize(bot)
        return obj

    def _finalize(self, bot):
        pass

    def to_dict(self):
        return {k: v for k, v in self.__dict__.items() if not k.startswith("_")}


class User(TelegramObject):
    @property
    def full_name(self):
        first = getattr(self, "first_name", None) or ""
        last = getattr(self, "last_name", None) or ""
        return (first + " " + last).strip() or None


class Chat(TelegramObject):
    def _finalize(self, bot):
        self.type = getattr(self, "type", None) or "private"


class ChatMember(TelegramObject):
    def _finalize(self, bot):
        if isinstance(self._raw.get("user"), dict):
            self.user = User.de_json(self._raw["user"], bot)
        self.status = getattr(self, "status", None) or "member"


class Message(TelegramObject):
    def _finalize(self, bot):
        d = self._raw
        if isinstance(d.get("from"), dict):
            self.from_user = User.de_json(d["from"], bot)
        else:
            self.from_user = None
        if isinstance(d.get("chat"), dict):
            self.chat = Chat.de_json(d["chat"], bot)
        else:
            self.chat = None
        self.text = getattr(self, "text", None)
        self.caption = getattr(self, "caption", None)
        if isinstance(d.get("reply_to_message"), dict):
            self.reply_to_message = Message.de_json(d["reply_to_message"], bot)
        else:
            self.reply_to_message = None
        if isinstance(d.get("new_chat_members"), list):
            self.new_chat_members = [User.de_json(x, bot) for x in d["new_chat_members"] if isinstance(x, dict)]
        else:
            self.new_chat_members = []
        self.message_id = getattr(self, "message_id", None)
        self.date = getattr(self, "date", None)

    @property
    def effective_attachment(self):
        return None

    async def reply_text(self, text=None, **kwargs):
        if self._bot is None:
            raise TelegramError("message has no bot reference")
        kwargs.setdefault("reply_to_message_id", self.message_id)
        return await self._bot.send_message(self.chat.id, text, **kwargs)

    reply_message = reply_text


class CallbackQuery(TelegramObject):
    def _finalize(self, bot):
        d = self._raw
        if isinstance(d.get("message"), dict):
            self.message = Message.de_json(d["message"], bot)
        else:
            self.message = None
        if isinstance(d.get("from"), dict):
            self.from_user = User.de_json(d["from"], bot)
        else:
            self.from_user = None
        self.data = getattr(self, "data", None)
        self.inline_message_id = getattr(self, "inline_message_id", None)

    async def answer(self, text=None, show_alert=None, cache_time=None, url=None, **kwargs):
        if self._bot is None:
            raise TelegramError("callback has no bot reference")
        return await self._bot.answer_callback_query(
            getattr(self, "id", None), text=text, show_alert=show_alert,
            cache_time=cache_time, url=url)

    async def edit_message_text(self, text=None, **kwargs):
        if self._bot is None:
            raise TelegramError("callback has no bot reference")
        msg = self.message
        kwargs.setdefault("chat_id", msg.chat.id if msg and msg.chat else None)
        kwargs.setdefault("message_id", msg.message_id if msg else None)
        kwargs.setdefault("inline_message_id", self.inline_message_id)
        return await self._bot.edit_message_text(text, **kwargs)

    async def edit_message_reply_markup(self, reply_markup=None, **kwargs):
        if self._bot is None:
            raise TelegramError("callback has no bot reference")
        msg = self.message
        kwargs.setdefault("chat_id", msg.chat.id if msg and msg.chat else None)
        kwargs.setdefault("message_id", msg.message_id if msg else None)
        return await self._bot.edit_message_reply_markup(reply_markup, **kwargs)


class Update(TelegramObject):
    def _finalize(self, bot):
        d = self._raw
        self.message = Message.de_json(d.get("message"), bot) if isinstance(d.get("message"), dict) else None
        self.edited_message = Message.de_json(d.get("edited_message"), bot) if isinstance(d.get("edited_message"), dict) else None
        self.channel_post = Message.de_json(d.get("channel_post"), bot) if isinstance(d.get("channel_post"), dict) else None
        self.callback_query = CallbackQuery.de_json(d.get("callback_query"), bot) if isinstance(d.get("callback_query"), dict) else None
        self.update_id = getattr(self, "update_id", 0)

    @property
    def effective_message(self):
        return (self.message or self.edited_message or self.channel_post
                or (self.callback_query.message if self.callback_query else None))

    @property
    def effective_user(self):
        if self.callback_query:
            return self.callback_query.from_user
        msg = self.effective_message
        return msg.from_user if msg else None

    @property
    def effective_chat(self):
        msg = self.effective_message
        return msg.chat if msg else None


class WebAppInfo(TelegramObject):
    def __init__(self, url="", **kwargs):
        super().__init__(url=url, **kwargs)


class InlineKeyboardButton:
    def __init__(self, text, callback_data=None, url=None, web_app=None, **kwargs):
        self.text = text
        self.callback_data = callback_data
        self.url = url
        self.web_app = web_app
        self._extra = kwargs

    def to_dict(self):
        d = {"text": self.text}
        if self.callback_data is not None:
            d["callback_data"] = str(self.callback_data)[:64]
        if self.url:
            d["url"] = self.url
        # دکمهٔ web_app (مینی‌اپ تلگرام) روی این پلتفرم‌ها کار نمی‌کند → به دکمهٔ متنی تبدیل می‌شود
        return d


class InlineKeyboardMarkup:
    def __init__(self, inline_keyboard, **kwargs):
        self.inline_keyboard = inline_keyboard or []

    def to_dict(self):
        rows = []
        for row in self.inline_keyboard:
            if not row:
                continue
            rows.append([b.to_dict() if hasattr(b, "to_dict") else dict(b) for b in row])
        return {"inline_keyboard": rows}


class KeyboardButton:
    def __init__(self, text, request_contact=None, request_location=None,
                 request_poll=None, web_app=None, **kwargs):
        self.text = text
        self.request_contact = request_contact
        self.request_location = request_location
        self.request_poll = request_poll
        self.web_app = web_app

    def to_dict(self):
        d = {"text": self.text}
        if self.request_contact:
            d["request_contact"] = True
        if self.request_location:
            d["request_location"] = True
        if self.request_poll:
            d["request_poll"] = self.request_poll
        return d


class ReplyKeyboardMarkup:
    def __init__(self, keyboard, resize_keyboard=False, one_time_keyboard=False,
                 selective=None, is_persistent=None, input_field_placeholder=None, **kwargs):
        self.keyboard = keyboard or []
        self.resize_keyboard = resize_keyboard
        self.one_time_keyboard = one_time_keyboard
        self.is_persistent = is_persistent
        self.input_field_placeholder = input_field_placeholder

    def to_dict(self):
        rows = []
        for row in self.keyboard:
            if not row:
                continue
            rows.append([b.to_dict() if hasattr(b, "to_dict") else dict(b) for b in row])
        d = {"keyboard": rows, "resize_keyboard": bool(self.resize_keyboard)}
        if self.one_time_keyboard:
            d["one_time_keyboard"] = True
        if self.is_persistent is not None:
            d["is_persistent"] = bool(self.is_persistent)
        if self.input_field_placeholder:
            d["input_field_placeholder"] = self.input_field_placeholder
        return d


class ReplyKeyboardRemove:
    def __init__(self, selective=None, **kwargs):
        self.selective = selective

    def to_dict(self):
        return {"remove_keyboard": True}


class ForceReply:
    def __init__(self, selective=None, input_field_placeholder=None, **kwargs):
        self.selective = selective
        self.input_field_placeholder = input_field_placeholder

    def to_dict(self):
        d = {"force_reply": True}
        if self.input_field_placeholder:
            d["input_field_placeholder"] = self.input_field_placeholder
        return d


class InputFile:
    def __init__(self, obj, filename=None, attach=False):
        self.obj = obj
        name = filename or getattr(obj, "name", None)
        if name and not isinstance(name, str):
            name = None
        self.filename = os.path.basename(name) if name else "file"


def serialize_markup(markup):
    if markup is None:
        return None
    if hasattr(markup, "to_dict"):
        return markup.to_dict()
    return markup


_STRIP_TAGS = re.compile(r"<[^>]+>")


def strip_markup_text(text):
    return _STRIP_TAGS.sub("", text or "")


class Bot:
    def __init__(self, token):
        self.token = token
        self.id = None
        self.username = None
        self.first_name = None
        p = _platform()
        self._base = (os.getenv("PHARAOH_API_BASE_%s" % p.upper())
                      or DEFAULTS.get(p) or DEFAULTS["soroush"])
        self._http = None
        self._no_timeout = False
        self._warned = set()

    # ---------- پایه ----------
    async def initialize(self):
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=httpx.Timeout(65.0, connect=30.0))
        me = await self._call("getMe")
        if isinstance(me, dict):
            self.id = me.get("id")
            self.username = me.get("username")
            self.first_name = me.get("first_name")
        return me

    async def close(self):
        if self._http is not None:
            try:
                await self._http.aclose()
            finally:
                self._http = None

    def _warn(self, key):
        if key not in self._warned:
            self._warned.add(key)
            LOG.warning("fallback %s فعال شد (پلتفرم بعضی قابلیت‌های تلگرام را ندارد)", key)

    async def _raw_post(self, method, data=None, files=None):
        url = self._base.format(token=self.token, method=method)
        try:
            if files:
                resp = await self._http.post(url, data=data or {}, files=files)
            else:
                resp = await self._http.post(url, json=data or {})
        except httpx.HTTPError as exc:
            raise NetworkError("%s: %s" % (method, exc)) from exc
        try:
            return resp.json()
        except ValueError:
            raise NetworkError("%s: پاسخ غیر JSON (HTTP %s)" % (method, resp.status_code))

    async def _call(self, method, data=None, files=None):
        payload = await self._raw_post(method, data, files)
        if isinstance(payload, dict) and payload.get("ok"):
            return payload.get("result")
        desc = payload.get("description") if isinstance(payload, dict) else str(payload)
        raise _map_error(desc or method)

    async def _call_ignore(self, method, data=None):
        try:
            return await self._call(method, data)
        except TelegramError as exc:
            LOG.warning("%s نادیده گرفته شد: %s", method, exc)
            return None

    # ---------- getUpdates ----------
    async def get_updates(self, offset=0, timeout=50, **kwargs):
        data = {"offset": offset}
        if timeout and not self._no_timeout:
            data["timeout"] = timeout
        try:
            return await self._call("getUpdates", data)
        except BadRequest as exc:
            low = str(exc).lower()
            if "timeout" in low and not self._no_timeout:
                self._no_timeout = True
                return await self._call("getUpdates", {"offset": offset})
            raise

    # ---------- پیام‌ها با fallback خودکار ----------
    def _message_payload(self, chat_id, text, parse_mode, reply_markup, reply_to):
        base = {"chat_id": chat_id}
        if text is not None:
            base["text"] = text
        if reply_to is not None:
            base["reply_to_message_id"] = reply_to
        markup = serialize_markup(reply_markup)
        attempts = []

        def add(with_parse, with_markup, override_text=None):
            d = dict(base)
            if override_text is not None:
                d["text"] = override_text
            if with_parse and parse_mode:
                d["parse_mode"] = parse_mode
            if with_markup and markup:
                d["reply_markup"] = markup
            if d not in attempts:
                attempts.append(d)

        add(True, True)
        add(True, False)
        add(False, True, strip_markup_text(text))
        add(False, False, strip_markup_text(text))
        return attempts

    async def _send_with_fallback(self, method, attempts):
        last_exc = None
        for idx, data in enumerate(attempts):
            try:
                res = await self._call(method, data)
                return Message.de_json(res, self) if isinstance(res, dict) else res
            except BadRequest as exc:
                last_exc = exc
                low = str(exc).lower()
                parse_issue = any(w in low for w in ("parse", "entit", "format"))
                markup_issue = any(w in low for w in ("markup", "keyboard", "button", "web_app"))
                can_degrade = idx < len(attempts) - 1
                if can_degrade and parse_issue and "parse_mode" in data:
                    self._warn("parse_mode")
                    continue
                if can_degrade and markup_issue and "reply_markup" in data:
                    self._warn("reply_markup")
                    continue
                if can_degrade and (parse_issue or markup_issue):
                    continue
                raise
        if last_exc:
            raise last_exc
        return None

    async def send_message(self, chat_id, text, parse_mode=None,
                           disable_web_page_preview=None, disable_notification=None,
                           reply_to_message_id=None, reply_markup=None,
                           allow_sending_without_reply=None, **kwargs):
        attempts = self._message_payload(chat_id, text, parse_mode, reply_markup,
                                         reply_to_message_id)
        if disable_web_page_preview:
            for d in attempts:
                d["disable_web_page_preview"] = True
        return await self._send_with_fallback("sendMessage", attempts)

    async def edit_message_text(self, text, chat_id=None, message_id=None,
                                inline_message_id=None, parse_mode=None,
                                reply_markup=None, disable_web_page_preview=None, **kwargs):
        base = {}
        if chat_id is not None:
            base["chat_id"] = chat_id
        if message_id is not None:
            base["message_id"] = message_id
        if inline_message_id is not None:
            base["inline_message_id"] = inline_message_id
        markup = serialize_markup(reply_markup)
        attempts = []
        for with_parse, with_markup in ((True, True), (True, False), (False, True), (False, False)):
            d = dict(base)
            d["text"] = text if with_parse or parse_mode is None else strip_markup_text(text)
            if with_parse and parse_mode:
                d["parse_mode"] = parse_mode
            if with_markup and markup:
                d["reply_markup"] = markup
            if d not in attempts:
                attempts.append(d)
        if disable_web_page_preview:
            for d in attempts:
                d["disable_web_page_preview"] = True
        return await self._send_with_fallback("editMessageText", attempts)

    async def edit_message_reply_markup(self, reply_markup=None, chat_id=None,
                                        message_id=None, inline_message_id=None, **kwargs):
        d = {}
        if chat_id is not None:
            d["chat_id"] = chat_id
        if message_id is not None:
            d["message_id"] = message_id
        if inline_message_id is not None:
            d["inline_message_id"] = inline_message_id
        markup = serialize_markup(reply_markup)
        if markup:
            d["reply_markup"] = markup
        res = await self._call("editMessageReplyMarkup", d)
        return Message.de_json(res, self) if isinstance(res, dict) else res

    async def answer_callback_query(self, callback_query_id, text=None,
                                    show_alert=None, cache_time=None, url=None, **kwargs):
        d = {"callback_query_id": callback_query_id}
        if text is not None:
            d["text"] = str(text)[:200]
        if show_alert:
            d["show_alert"] = True
        return await self._call("answerCallbackQuery", d)

    def _file_tuple(self, value, default_name):
        if isinstance(value, InputFile):
            obj = value.obj
            name = value.filename or default_name
            if isinstance(obj, (bytes, bytearray)):
                return (name, bytes(obj)), None
            return (name, obj), None
        if isinstance(value, (bytes, bytearray)):
            return (default_name, bytes(value)), None
        if hasattr(value, "read"):
            name = os.path.basename(getattr(value, "name", "") or "") or default_name
            return (name, value), None
        return None, value

    async def send_photo(self, chat_id, photo, caption=None, parse_mode=None,
                         reply_markup=None, reply_to_message_id=None, **kwargs):
        files_tuple, photo_ref = self._file_tuple(photo, "photo.jpg")
        data = {"chat_id": chat_id}
        if photo_ref is not None:
            data["photo"] = photo_ref
        if caption is not None:
            data["caption"] = caption
            if parse_mode:
                data["parse_mode"] = parse_mode
        markup = serialize_markup(reply_markup)
        if markup:
            data["reply_markup"] = markup
        if reply_to_message_id is not None:
            data["reply_to_message_id"] = reply_to_message_id
        try:
            res = await self._call("sendPhoto", data,
                                   files={"photo": files_tuple} if files_tuple else None)
        except BadRequest as exc:
            low = str(exc).lower()
            if parse_mode and ("parse" in low or "entit" in low or "format" in low):
                data.pop("parse_mode", None)
                data["caption"] = strip_markup_text(caption or "")
                res = await self._call("sendPhoto", data,
                                       files={"photo": files_tuple} if files_tuple else None)
            elif markup and ("markup" in low or "button" in low or "keyboard" in low):
                data.pop("reply_markup", None)
                res = await self._call("sendPhoto", data,
                                       files={"photo": files_tuple} if files_tuple else None)
            else:
                raise
        return Message.de_json(res, self) if isinstance(res, dict) else res

    async def send_sticker(self, chat_id, sticker, reply_markup=None,
                           reply_to_message_id=None, **kwargs):
        files_tuple, sticker_ref = self._file_tuple(sticker, "sticker.webp")
        data = {"chat_id": chat_id}
        if sticker_ref is not None:
            data["sticker"] = sticker_ref
        markup = serialize_markup(reply_markup)
        if markup:
            data["reply_markup"] = markup
        if reply_to_message_id is not None:
            data["reply_to_message_id"] = reply_to_message_id
        res = await self._call("sendSticker", data,
                               files={"sticker": files_tuple} if files_tuple else None)
        return Message.de_json(res, self) if isinstance(res, dict) else res

    async def send_chat_action(self, chat_id, action, **kwargs):
        try:
            await self._call("sendChatAction", {"chat_id": chat_id, "action": action})
        except TelegramError:
            pass
        return True

    async def delete_message(self, chat_id, message_id, **kwargs):
        res = await self._call("deleteMessage", {"chat_id": chat_id, "message_id": message_id})
        return True if res is None else bool(res)

    async def delete_webhook(self, drop_pending_updates=None, **kwargs):
        data = {}
        if drop_pending_updates is not None:
            data["drop_pending_updates"] = bool(drop_pending_updates)
        await self._call_ignore("deleteWebhook", data)
        return True

    async def set_webhook(self, url=None, **kwargs):
        data = {}
        if url:
            data["url"] = url
        for k, v in kwargs.items():
            if v is not None:
                data[k] = v
        try:
            await self._call("setWebhook", data)
            return True
        except TelegramError as exc:
            LOG.warning("setWebhook rejected: %s", exc)
            return False

    async def set_my_description(self, description, **kwargs):
        await self._call_ignore("setMyDescription", {"description": description or ""})
        return True

    async def set_my_short_description(self, short_description=None, **kwargs):
        await self._call_ignore("setMyShortDescription",
                                {"short_description": short_description or ""})
        return True

    async def set_my_commands(self, commands=None, **kwargs):
        await self._call_ignore("setMyCommands", {})
        return True

    async def get_chat(self, chat_id, **kwargs):
        res = await self._call("getChat", {"chat_id": chat_id})
        return Chat.de_json(res, self)

    async def get_chat_member(self, chat_id, user_id, **kwargs):
        res = await self._call("getChatMember", {"chat_id": chat_id, "user_id": user_id})
        return ChatMember.de_json(res, self)

    async def get_chat_history(self, *args, **kwargs):
        raise BadRequest("getChatHistory is not supported on this platform")

    async def get_me(self, **kwargs):
        if self.id is not None:
            return {"id": self.id, "username": self.username,
                    "first_name": self.first_name, "is_bot": True}
        return await self._call("getMe")

    async def send_document(self, chat_id, document, caption=None, parse_mode=None,
                            reply_markup=None, reply_to_message_id=None, **kwargs):
        files_tuple, doc_ref = self._file_tuple(document, "document.bin")
        data = {"chat_id": chat_id}
        if doc_ref is not None:
            data["document"] = doc_ref
        if caption is not None:
            data["caption"] = caption
        markup = serialize_markup(reply_markup)
        if markup:
            data["reply_markup"] = markup
        res = await self._call("sendDocument", data,
                               files={"document": files_tuple} if files_tuple else None)
        return Message.de_json(res, self) if isinstance(res, dict) else res
