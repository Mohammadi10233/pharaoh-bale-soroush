# -*- coding: utf-8 -*-
"""telegram.ext — شیمِ python-telegram-bot 22 (زیرمجموعهٔ موردنیاز بازی فرعون).

شامل: Application (builder/add_handler/job_queue/process_update)، Updater با
polling مقاوم، JobQueue (run_repeating/run_once/run_daily/get_jobs_by_name)，
CommandHandler/CallbackQueryHandler/MessageHandler/TypeHandler، filters،
CallbackContext و ApplicationHandlerStop.
"""
import asyncio
import logging
import os
import re
import signal
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.error import (Conflict, InvalidToken, NetworkError, RetryAfter,
                            TelegramError)

LOG = logging.getLogger("telegram.shim.ext")


class ApplicationHandlerStop(Exception):
    pass


class CallbackContext:
    def __init__(self, application, update=None, job=None):
        self.application = application
        self.bot = application.bot
        self.update = update
        self.job = job
        self.args = []
        self.matches = []
        self.match = None
        self.error = None
        self.bot_data = application.bot_data

    @property
    def user_data(self):
        user = self.update.effective_user if self.update else None
        return self.application.user_data.setdefault(user.id, {}) if user else {}

    @property
    def chat_data(self):
        chat = self.update.effective_chat if self.update else None
        return self.application.chat_data.setdefault(chat.id, {}) if chat else {}


class ContextTypes:
    DEFAULT_TYPE = CallbackContext


# ═══════════════ فیلترها ═══════════════
class _Filter:
    def __and__(self, other):
        return _And(self, other)

    def __or__(self, other):
        return _Or(self, other)

    def __invert__(self):
        return _Not(self)

    def check(self, update):
        raise NotImplementedError


class _And(_Filter):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def check(self, update):
        return self.a.check(update) and self.b.check(update)


class _Or(_Filter):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def check(self, update):
        return self.a.check(update) or self.b.check(update)


class _Not(_Filter):
    def __init__(self, a):
        self.a = a

    def check(self, update):
        return not self.a.check(update)


class _All(_Filter):
    def check(self, update):
        return True


class _Text(_Filter):
    def check(self, update):
        msg = update.effective_message
        return bool(msg and msg.text)


class _Command(_Filter):
    def check(self, update):
        msg = update.effective_message
        return bool(msg and msg.text and msg.text.startswith("/"))


class _NewChatMembers(_Filter):
    def check(self, update):
        msg = update.effective_message
        return bool(msg and getattr(msg, "new_chat_members", None))


class filters:
    ALL = _All()
    TEXT = _Text()
    COMMAND = _Command()

    class StatusUpdate:
        NEW_CHAT_MEMBERS = _NewChatMembers()


# ═══════════════ هندلرها ═══════════════
class BaseHandler:
    def __init__(self, callback):
        self.callback = callback

    def check_update(self, update):
        raise NotImplementedError

    def collect_context(self, context, update):
        pass


class CommandHandler(BaseHandler):
    def __init__(self, command, callback, filters=None, block=True):
        super().__init__(callback)
        self.commands = [command] if isinstance(command, str) else list(command)
        self.filters = filters

    def check_update(self, update):
        msg = update.message
        if not msg or not msg.text or not msg.text.startswith("/"):
            return False
        cmd = msg.text.split()[0][1:].split("@", 1)[0]
        if cmd not in self.commands:
            return False
        if self.filters is not None:
            try:
                return bool(self.filters.check(update))
            except Exception:
                return False
        return True

    def collect_context(self, context, update):
        parts = (update.message.text or "").split(maxsplit=1)
        context.args = parts[1].split() if len(parts) > 1 else []


class CallbackQueryHandler(BaseHandler):
    def __init__(self, callback, pattern=None, block=True):
        super().__init__(callback)
        self.pattern = re.compile(pattern) if isinstance(pattern, str) else pattern

    def _match(self, update):
        cq = update.callback_query
        if not cq:
            return None
        if self.pattern is None:
            return True
        return self.pattern.match(cq.data or "")

    def check_update(self, update):
        return bool(self._match(update))

    def collect_context(self, context, update):
        matched = self._match(update)
        if hasattr(matched, "group"):
            context.match = matched
            context.matches = [matched]
        else:
            context.match = None
            context.matches = []


class MessageHandler(BaseHandler):
    def __init__(self, filters, callback, block=True):
        super().__init__(callback)
        self.filters = filters

    def check_update(self, update):
        if update.callback_query or not update.effective_message:
            return False
        try:
            return bool(self.filters.check(update))
        except Exception:
            return False


class TypeHandler(BaseHandler):
    def __init__(self, type, callback, index=None, block=True):
        super().__init__(callback)
        self.type = type

    def check_update(self, update):
        return isinstance(update, self.type)


# ═══════════════ JobQueue ═══════════════
def _running_loop():
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.get_event_loop()


class Job:
    def __init__(self, callback, job_queue, data=None, name=None):
        self.callback = callback
        self.job_queue = job_queue
        self.data = data or {}
        self.name = name
        self._task = None
        self._removed = False

    @property
    def job(self):
        return self

    def schedule_removal(self):
        self._removed = True
        if self._task:
            self._task.cancel()

    def _start(self):
        self._task = _running_loop().create_task(self._loop())

    async def _execute(self):
        context = CallbackContext(self.job_queue.app, job=self)
        try:
            await self.callback(context)
        except Exception:
            LOG.exception("job %s crashed", self.name or getattr(self.callback, "__name__", "?"))


class _RepeatJob(Job):
    def __init__(self, callback, job_queue, interval, first, data=None, name=None):
        super().__init__(callback, job_queue, data, name)
        self.interval = interval
        self.first = first

    async def _loop(self):
        try:
            delay = self.interval if self.first is None else self.first
            await asyncio.sleep(max(0, delay))
            while not self._removed:
                await self._execute()
                await asyncio.sleep(self.interval)
        except asyncio.CancelledError:
            pass


class _OnceJob(Job):
    def __init__(self, callback, job_queue, delay, data=None, name=None):
        super().__init__(callback, job_queue, data, name)
        self.delay = delay

    async def _loop(self):
        try:
            await asyncio.sleep(max(0, self.delay))
            if not self._removed:
                await self._execute()
        except asyncio.CancelledError:
            pass


class _DailyJob(Job):
    def __init__(self, callback, job_queue, time_of_day, days=None, data=None, name=None):
        super().__init__(callback, job_queue, data, name)
        self.time_of_day = time_of_day
        self.days = days

    @staticmethod
    def _next(time_of_day):
        now = datetime.now(timezone.utc)
        naive = now.replace(hour=time_of_day.hour, minute=time_of_day.minute,
                            second=0, microsecond=0)
        if naive <= now:
            naive += timedelta(days=1)
        return (naive - now).total_seconds()

    async def _loop(self):
        try:
            while not self._removed:
                await asyncio.sleep(self._next(self.time_of_day))
                if not self._removed:
                    await self._execute()
        except asyncio.CancelledError:
            pass


class JobQueue:
    def __init__(self, application):
        self.app = application
        self._jobs = []
        self._started = False

    async def start(self):
        self._started = True
        for job in self._jobs:
            if not job._task and not job._removed:
                job._start()

    async def stop(self):
        self._started = False
        for job in self._jobs:
            job.schedule_removal()

    def _register(self, job):
        self._jobs.append(job)
        if self._started:
            job._start()
        return job

    def run_repeating(self, callback, interval, first=None, data=None, name=None, **kwargs):
        return self._register(_RepeatJob(callback, self, interval, first, data, name))

    def run_once(self, callback, when, data=None, name=None, **kwargs):
        if isinstance(when, (int, float)):
            delay = float(when)
        elif isinstance(when, timedelta):
            delay = when.total_seconds()
        elif isinstance(when, datetime):
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            delay = (when - datetime.now(timezone.utc)).total_seconds()
        else:
            delay = 0.0
        return self._register(_OnceJob(callback, self, delay, data, name))

    def run_daily(self, callback, time, days=None, data=None, name=None, **kwargs):
        return self._register(_DailyJob(callback, self, time, days, data, name))

    def get_jobs_by_name(self, name):
        return [job for job in self._jobs if job.name == name and not job._removed]


# ═══════════════ Application / Updater ═══════════════
class _Builder:
    def __init__(self):
        self._token = None

    def token(self, token):
        self._token = token
        return self

    # متدهای تنظیماتِ PTB که بازی صدا می‌زند — در شیم فقط پذیرفته می‌شوند
    def request(self, request):
        return self

    def get_updates_request(self, request):
        return self

    def concurrent_updates(self, value):
        return self

    def proxy(self, proxy):
        return self

    def get_updates_proxy(self, proxy):
        return self

    def proxies(self, proxies):
        return self

    def read_timeout(self, value):
        return self

    def write_timeout(self, value):
        return self

    def connect_timeout(self, value):
        return self

    def pool_timeout(self, value):
        return self

    def media_write_timeout(self, value):
        return self

    def get_updates_read_timeout(self, value):
        return self

    def get_updates_write_timeout(self, value):
        return self

    def job_queue(self, job_queue):
        return self

    def persistence(self, persistence):
        return self

    def build(self):
        return Application(self._token)


class Application:
    def __init__(self, token):
        self.bot = None  # در initialize ساخته می‌شود تا توکن از محیط بیاید
        self._token = token
        self.job_queue = None
        self.updater = None
        self.bot_data = {}
        self.user_data = {}
        self.chat_data = {}
        self._handlers = []
        self._error_handlers = []
        self._deadline_task = None

    @staticmethod
    def builder():
        return _Builder()

    def _ensure(self):
        from telegram import Bot
        if self.bot is None:
            self.bot = Bot(self._token or "")
            self.job_queue = JobQueue(self)
            self.updater = Updater(self)

    def add_handler(self, handler, group=0):
        self._handlers.append((group, handler))
        self._handlers.sort(key=lambda pair: pair[0])

    def remove_handler(self, handler, group=0):
        self._handlers = [pair for pair in self._handlers if pair != (group, handler)]

    def add_error_handler(self, callback):
        self._error_handlers.append(callback)

    async def initialize(self):
        self._ensure()
        await self.bot.initialize()

    async def start(self):
        self._ensure()
        await self.job_queue.start()
        hours = os.getenv("PHARAOH_MAX_HOURS")
        if hours:
            self._deadline_task = _running_loop().create_task(self._deadline(float(hours)))

    async def _deadline(self, hours):
        try:
            await asyncio.sleep(hours * 3600)
            LOG.info("PHARAOH_MAX_HOURS (%.2fh) رسید — SIGTERM برای خروجِ تمیز", hours)
            os.kill(os.getpid(), signal.SIGTERM)
        except asyncio.CancelledError:
            pass

    async def stop(self):
        try:
            if self.updater is not None:
                await self.updater.stop()
        finally:
            if self.job_queue is not None:
                await self.job_queue.stop()

    async def shutdown(self):
        if self.bot is not None:
            await self.bot.close()

    async def process_update(self, update):
        self._ensure()
        context = CallbackContext(self, update=update)
        for _group, handler in list(self._handlers):
            try:
                matched = handler.check_update(update)
            except Exception:
                LOG.exception("check_update خطا داد: %r", handler)
                continue
            if not matched:
                continue
            try:
                handler.collect_context(context, update)
                await handler.callback(update, context)
            except ApplicationHandlerStop:
                break
            except Exception as exc:
                context.error = exc
                for error_handler in self._error_handlers:
                    try:
                        await error_handler(update, context)
                    except Exception:
                        LOG.exception("error handler خطا داد")
                    else:
                        break
        return None


class Updater:
    def __init__(self, application):
        self.app = application
        self._task = None
        self._running = False
        self._offset = 0
        self._stop = None

    @property
    def bot(self):
        return self.app.bot

    @property
    def running(self):
        return self._running

    async def start_polling(self, drop_pending_updates=False, poll_interval=0.0,
                            timeout=10, **kwargs):
        if self._running:
            return
        self._stop = asyncio.Event()
        if drop_pending_updates:
            try:
                pending = await self.bot.get_updates(offset=-1, timeout=0)
                if pending:
                    self._offset = max(int(u.get("update_id", 0)) for u in pending) + 1
            except TelegramError as exc:
                LOG.warning("drop_pending_updates ناموفق: %s", exc)
        self._task = _running_loop().create_task(self._poll_loop())
        self._running = True
        LOG.info("polling شروع شد (offset=%s)", self._offset)

    async def _poll_loop(self):
        while not self._stop.is_set():
            try:
                updates = await self.bot.get_updates(offset=self._offset, timeout=50)
            except (Conflict, InvalidToken) as exc:
                LOG.error("polling خطای مهلک: %s — ۵ ثانیه دیگر", exc)
                await asyncio.sleep(5)
                continue
            except TelegramError as exc:
                LOG.warning("getUpdates: %s — ۵ ثانیه دیگر", exc)
                await asyncio.sleep(5)
                continue
            for raw in updates or []:
                self._offset = max(self._offset, int(raw.get("update_id", 0)) + 1)
                update = Update.de_json(raw, self.bot)
                if update is None:
                    continue
                try:
                    await self.app.process_update(update)
                except Exception:
                    LOG.exception("process_update خطا خورد")
            if not updates:
                await asyncio.sleep(1)
        try:
            await self.bot.get_updates(offset=self._offset, timeout=0)
        except TelegramError:
            pass
        LOG.info("polling متوقف شد")

    async def stop(self):
        if not self._running:
            return
        self._stop.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=70)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._task.cancel()
        self._running = False
