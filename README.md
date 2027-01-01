# فرعون روی بله و سروش‌پلاس (Pharaoh Multi-Bot)

**کل بازی «امپراطوری مصر فرعونیان» روی پیام‌رسان‌های ایرانی** — با یک لایهٔ سازگاری (شیم) که کد اصلی بازی را بدون بازنویسی روی API سازگار با تلگرام در سروش‌پلاس و بله اجرا می‌کند.

## معماری

```
telegram/          شیمِ python-telegram-bot 22 — فقط زیرمجموعه‌ای که بازی استفاده می‌کند
game/              کد اصلی بازی (بدون تغییر در منطق) + requirements سبک‌شده
bot.py             باتِ سبکِ پشتیبان (۵ دستور) — اگر روزی خواستی بدون بازی اجرا کنی
deploy/            سرویس‌های systemd برای هر پلتفرم
.github/workflows/ اجرای دائمی روی GitHub Actions
```

شیم (`telegram/`) همان شیءهای `Update/Message/User/Chat/CallbackQuery`، کیبوردها، `Application`، `Updater`، `JobQueue`، هندلرها و فیلترهای PTB را پیاده می‌کند؛ اما به‌جای api.telegram.org با `api.splus.ir` (سروش‌پلاس) یا `api.bale.ai` (بله) حرف می‌زند. اگر پلتفرمی `parse_mode` یا `reply_markup` را نشناسد، پیام به‌صورت خودکار بدون آن‌ها دوباره ارسال می‌شود تا هیچ پیامی گم نشود.

## وضعیت (تست زنده)

| پلتفرم | وضعیت |
|---|---|
| سروش‌پلاس | `getMe` و `getUpdates` تأییدشده (ربات @Pharaohbot)؛ بازی کامل روی GitHub Actions در حال اجراست |
| بله | API بله از بیرون ایران (حتی سرورهای گیت‌هاب) ۵۰۳ می‌دهد؛ برای بله رانرِ self-hosted داخل ایران لازم است — فایل `.github/workflows/pharaoh-game-bale-selfhosted.yml` آماده است |

## اجرای دائمی

### روش ۱ — GitHub Actions (فعال)

ورک‌فلوی `Pharaoh Game (Soroush)` هر ۵ دقیقه یک اجرای ۵٫۶ ساعته را زنجیر می‌کند. سِکرت‌های لازم در Settings ← Secrets:

| Secret | توضیح |
|---|---|
| `PHARAOH_TOKEN_SOROUSH` | توکن بات سروش‌پلاس |
| `PHARAOH_TOKEN_BALE` | توکن بات بله |
| `DB_PASS` | رمز اسنپ‌شات دیتابیس — **عوضش نکن** وگرنه اسنپ‌شات‌های قبلی ناخوانا می‌شوند |

دیتابیس بازی با `deploy/db_sync.py` (داخل `game/`) رمزنگاری شده (AES-256) و در Releaseای با تگ `runtime-db` نگه داشته می‌شود؛ هر اجرا اول restore و آخر snapshot می‌زند. برای اجرای فوری: Actions ← Pharaoh Game (Soroush) ← Run workflow.

### روش ۲ — بله با رانرِ self-hosted داخل ایران

1. یک ماشین داخل ایران (سرور یا حتی PC شخصی) آماده کن
2. در گیت‌هاب: Settings ← Actions ← Runners ← New self-hosted runner ← سیستم‌عامل را انتخاب کن و سه دستور نشان‌داده‌شده را روی ماشین اجرا کن (دانلود، config با توکن، اجرای `run.sh`)
3. هنگام config، لیبل `iran` را اضافه کن (دستور: `./config.sh --url https://github.com/Mohammadi10233/pharaoh-bale-soroush --token XXX --labels iran`)
4. همین! ورک‌فلوی `Pharaoh Game (Bale)` خودش روی آن ماشین اجرا می‌شود

### روش ۳ — سرور اختصاصی با systemd

```bash
sudo useradd -r -s /usr/sbin/nologin pharaoh || true
sudo mkdir -p /opt && sudo cp -r pharaoh-multi-bot /opt/
sudo chown -R pharaoh:pharaoh /opt/pharaoh-multi-bot
sudo apt update && sudo apt install -y python3-pip && sudo -u pharaoh python3 -m pip install -r /opt/pharaoh-multi-bot/game/requirements.txt
sudo -u pharaoh sh -c 'cd /opt/pharaoh-multi-bot/game && python deploy/db_sync.py restore'   # نیاز به GITHUB_TOKEN/DB_PASS
# سرویس‌ها با ExecStartِ زیر (فایل‌های deploy/ را ویرایش کن):
#   cd /opt/pharaoh-multi-bot/game && PYTHONPATH=/opt/pharaoh-multi-bot BOT_TOKEN=... PHARAOH_PLATFORM=soroush python bot.py
sudo systemctl daemon-reload && sudo systemctl enable --now pharaoh-soroush
```

## محدودیت‌های پلتفرم (مهم)

- دکمه‌های «مینی‌اپ تلگرام» (web_app) روی این پلتفرم‌ها کار نمی‌کنند و به دکمهٔ متنی تبدیل می‌شوند؛ مینی‌اپ بعداً با برنامک سروش‌پلاس جداگانه انتقال می‌یابد.
- جایزهٔ عضویت در کانال تلگرام و لینک‌های دعوت `t.me` مخصوص تلگرام‌اند و روی سروش/بله بی‌اثرند.
- `getChatHistory` پشتیبانی نمی‌شود؛ استیکرها در صورت خطا بی‌صدا رد می‌شوند.
- شناسهٔ ادمین روی هر پلتفرم متفاوت است: با `ADMIN_ID` (متغیر محیطی) و شناسهٔ خودت در همان پیام‌رسان تنظیم شود.

## امنیت

- توکن‌ها فقط در Secrets یا `.env` محلی — هرگز داخل کد یا گیت
- اسنپ‌شات دیتابیس روی گیت‌هاب رمزنگاری‌شده است (با `DB_PASS`)
- `.env` و فایل‌های دیتابیس در `.gitignore` هستند

## تست

```bash
python3 tests/smoke_test.py     # باتِ سبک — ۷ تست
python3 tests/game_smoke.py     # شیم + کل بازی — ۱۳ تست (ایمپورت ۶۲ ماژول، مسیریابی، JobQueue، cmd_start واقعی، fallback)
```

## عیب‌یابی

| خطا | معنی |
|---|---|
| 401 | توکن اشتباه |
| 503 از بله | از IP خارجی ایران؛ رانر داخل ایران لازم است |
| 409 Conflict | نمونهٔ دیگری از همین بات در حال polling است |
| `INVALID TOKEN` در لاق Actions | سِکرِت `PHARAOH_TOKEN_SOROUSH` را چک کن |
| دیتابیس خالی بعد از اجرا | `DB_PASS` عوض شده؛ اسنپ‌شات قبلی با رمز قبلی است |
