import os
from pathlib import Path

# ── لود کردن متغیرها از فایل .env برای تست لوکال ──────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Bot token ───────────────────────────────────────────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
if not BOT_TOKEN:
    raise RuntimeError("❌ BOT_TOKEN تنظیم نشده!")

# ── کاربران مجاز (پویا - خواندن از متغیر محیطی) ───────────────────────────────
# در Railway بخش Variables، یک متغیر به اسم ALLOWED_USERS بسازید
# و آیدی‌ها را با کاما جدا کنید (مثال: 123456789,987654321)
allowed_raw = os.environ.get("ALLOWED_USERS", "")
ALLOWED_USERS: set[int] = {int(uid.strip()) for uid in allowed_raw.split(",") if uid.strip()}

# ── پوشه ذخیره داده‌ها ────────────────────────────────────────────────────────
DATA_DIR = Path(os.environ.get("DATA_DIR", "user_data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)