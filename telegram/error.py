# -*- coding: utf-8 -*-
"""خطاهای سازگار با telegram.error (python-telegram-bot)."""


class TelegramError(Exception):
    pass


class BadRequest(TelegramError):
    pass


class Forbidden(TelegramError):
    pass


class NetworkError(TelegramError):
    pass


class InvalidToken(NetworkError):
    pass


class RetryAfter(TelegramError):
    pass


class TimedOut(NetworkError):
    pass


class ChatMigrated(BadRequest):
    pass


class Conflict(TelegramError):
    pass
