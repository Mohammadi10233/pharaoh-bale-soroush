# فرعون روی بله و سروش‌پلاس (Pharaoh Multi-Bot)

یک کدبیس برای اجرای ربات «فرعون» روی پیام‌رسان‌های ایرانی **بله** و **سروش‌پلاس**.
هر دو پلتفرم API سازگار با تلگرام ارائه می‌دهند؛ این پروژه بدون کتابخانهٔ تلگرام و فقط با `requests` مستقیم به آن‌ها وصل می‌شود — پس اگر روزی دسترسی به تلگرام سخت شد، معبد همچنان روشن است.

## وضعیت بررسی (زنده)

| پلتفرم | getMe | getUpdates | دکمهٔ شیشه‌ای (callback) |
|---|---|---|---|
| سروش‌پلاس (`api.splus.ir`) | تأییدشده — ربات @Pharaohbot | تأییدشده | نامشخص — پیش‌فرض خاموش (با `PHARAOH_CALLBACKS_SOROUSH=1` روشن می‌شود) |
| بله (`api.bale.ai`) | از محیط بیرون از ایران و از سرورهای گیت‌هاب ۵۰۳ می‌دهد؛ با سرور ایرانی تست کنید | طبق مستندات رسمی پشتیبانی می‌شود | طبق مستندات رسمی پشتیبانی می‌شود — پیش‌فرض روشن |

## امکانات نسخهٔ ۱

- خوش‌آمدگویی با متن رسمی: «به معبد خوش آمدی [اسم کاربر]»
- `/help`، `/support` (ارسال واقعی پیام به ادمین)، `/id`، `/ping`
- polling مقاوم: تلاش مجدد خودکار، تأیید آفست هنگام خروج (پیام‌ها تکرار نمی‌شوند)، خروج تمیز با SIGTERM
- دو روش روشنِ دائمی: systemd روی سرور، یا GitHub Actions (رایگان)

## اجرای محلی (تست)

```bash
cd pharaoh-multi-bot
cp .env.example .env        # توکن‌ها را در .env بگذارید
python3 -m pip install -r requirements.txt
python3 bot.py --platform soroush
```

## روش ۱ — سرور با systemd (پایدارترین)

```bash
# ۱) پروژه را روی سرور بریزید
scp -r pharaoh-multi-bot user@server:/opt/

# ۲) روی سرور
sudo useradd -r -s /usr/sbin/nologin pharaoh || true
sudo chown -R pharaoh:pharaoh /opt/pharaoh-multi-bot
sudo apt update && sudo apt install -y python3-requests

# ۳) توکن‌ها
sudo cp /opt/pharaoh-multi-bot/.env.example /opt/pharaoh-multi-bot/.env
sudo nano /opt/pharaoh-multi-bot/.env     # دو توکن + شناسهٔ چت ادمین

# ۴) سرویس‌ها
sudo cp /opt/pharaoh-multi-bot/deploy/pharaoh-soroush.service /etc/systemd/system/
sudo cp /opt/pharaoh-multi-bot/deploy/pharaoh-bale.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pharaoh-soroush pharaoh-bale

# وضعیت و لاگ
sudo systemctl status pharaoh-soroush
journalctl -u pharaoh-soroush -f
```

## روش ۲ — GitHub Actions (رایگان، بدون سرور)

1. توکن‌ها را در Secrets مخزن بگذارید: `PHARAOH_TOKEN_SOROUSH` و `PHARAOH_TOKEN_BALE`
2. مخزن باید **Public** باشد تا دقیقه‌های Actions رایگان بماند (مثل مخزن Xma)
3. ورک‌فلوی `.github/workflows/pharaoh-ir-bots.yml` هر ۵ دقیقه یک اجرای ۵٫۷ ساعته را زنجیر می‌کند؛ یعنی بات عملاً همیشه روشن است
4. برای اجرای فوری: Actions ← Pharaoh IR Bots ← Run workflow

نکته: API بله از سرورهای گیت‌هاب هم ۵۰۳ می‌دهد (تست‌شده)؛ پس بله را حتماً با روش systemd روی سرور ایرانی بالا بیاورید. سروش‌پلاس روی Actions بدون مشکل اجرا می‌شود (تست زنده).

## امنیت

- توکن‌ها فقط در Secrets یا `.env` محلی — هرگز داخل کد یا گیت
- `.env` در `.gitignore` است
- اگر توکنی در جایی لو رفت، از پنل همان پلتفرم توکن جدید بگیرید و جایگزین کنید

## نقشهٔ راه انتقال بازی

فایل [PORTING_FA.md](PORTING_FA.md) فازبندی کامل انتقال امپراطوری فرعون (پروفایل، اقتصاد، منوها، مینی‌اپ) را توضیح می‌دهد.

## عیب‌یابی

| خطا | معنی |
|---|---|
| 401 / Unauthorized | توکن اشتباه است |
| 503 از بله | API بله از IP خارجی ایران جواب نمی‌دهد؛ با سرور ایرانی تست کنید |
| 409 Conflict | نمونهٔ دیگری از همین بات در حال polling است؛ آن را خاموش کنید |
| exit در اولین اتصال | توکن تنظیم نشده یا اینترنت سرور قطع است |
