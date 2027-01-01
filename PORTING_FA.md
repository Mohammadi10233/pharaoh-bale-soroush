# نقشهٔ راه انتقال «امپراطوری فرعون» به بله و سروش‌پلاس

## چه کاری انجام شد

به‌جای بازنویسی ۶۲ ماژول بازی، یک **شیم سازگار با python-telegram-bot 22** ساخته شد (`telegram/`).
کد اصلی بازی (`game/`) بدون تغییر در منطق، روی API سروش‌پلاس/بله اجرا می‌شود.

چیزهایی که شیم پوشش می‌دهد (بر اساس فهرست کاملِ استفاده‌های بازی):

- شیءها: `Update`, `Message`, `User`, `Chat`, `CallbackQuery`, `ChatMember` + `de_json`
- ارسال: `send_message` (۴۹۸ استفاده از `reply_text` در بازی)، `edit_message_text`, `edit_message_reply_markup`, `send_photo`, `send_sticker`, `send_document`, `send_chat_action`, `delete_message`, `answer_callback_query`
- مدیریت: `delete_webhook`, `set_webhook`, `set_my_description`, `set_my_short_description`, `get_chat`, `get_chat_member`
- فریم‌ورک: `Application.builder()...build()`, `add_handler` با گروه، `add_error_handler`, `process_update`, `ApplicationHandlerStop`
- `Updater.start_polling(drop_pending_updates=True)` / `stop()` / `running` — همان چرخهٔ watchdog خودِ بازی
- `JobQueue`: `run_repeating` (۵۵), `run_once` (۲۴), `run_daily` (۳), `get_jobs_by_name` (۷)
- هندلرها: `CommandHandler`, `CallbackQueryHandler`, `MessageHandler`, `TypeHandler`, فیلترهای `TEXT/COMMAND/ALL/StatusUpdate.NEW_CHAT_MEMBERS` با `& | ~`
- خطاها: `BadRequest`, `Forbidden`, `NetworkError`, `InvalidToken`, `RetryAfter`, `TimedOut`, `ChatMigrated`, `Conflict`
- `HTTPXRequest`, `ContextTypes`, `ChatAction`, `ParseMode`

## fallbackهای خودکار شیم

| حالت | رفتار |
|---|---|
| پلتفرم `parse_mode` را رد کند | پیام بدون تگ‌های HTML دوباره ارسال می‌شود |
| پلتفرم `reply_markup` را رد کند | پیام بدون کیبورد دوباره ارسال می‌شود |
| دکمهٔ `web_app` (مینی‌اپ) | به دکمهٔ متنی تبدیل می‌شود |
| `getUpdates` پارامتر `timeout` را نخواند | بدون `timeout` ادامه می‌دهد |

## فازهای بعدی

1. **مینی‌اپ روی سروش‌پلاس:** سروش‌پلاس «برنامک» دارد؛ مینی‌اپ معبد باید با API آن بازسازی شود (جدای این مخزن).
2. **شناسهٔ ادمین هر پلتفرم:** `ADMIN_ID` را با متغیر محیطی روی شناسهٔ مالک در همان پیام‌رسان تنظیم کن.
3. **بله:** بعد از نصب رانرِ داخل ایران، توکن بله برای اولین‌بار تست زنده می‌شود.
4. **بهینه‌سازی تجربه:** منوهای مخصوص هر پلتفرم (مثلاً کیبورد متن به‌جای شیشه‌ای در سروش‌پلاس اگر لازم شد).

## چک‌لیست تست بعد از هر تغییر در شیم

1. `python3 tests/game_smoke.py` — ایمپورت همهٔ ماژول‌ها + مسیریابی + JobQueue + `cmd_start` واقعی
2. اجرای نمونه روی Actions و بررسی لاگِ «polling شروع شد»
3. تست دستی: `/start`، یک منوی شاخه‌ای، یک callback، `/support`-مانند
