# 📚 Exam Bot — ربات تلگرام تولید فایل امتحان

ربات تلگرام برای تبدیل متن سوالات به فایل DOCX فرمت‌بندی‌شده.

## فیچرها
- پشتیبانی از چند AI Provider (Gemini, OpenAI, Groq, Anthropic, ...)
- سربرگ ثابت برای هر کاربر
- تنظیمات فونت، سایز، سطح، حاشیه
- دسترسی محدود به کاربران مجاز

---

## راه‌اندازی لوکال

```bash
# ۱. کلون یا دانلود پروژه
git clone <repo_url>
cd exam_bot

# ۲. نصب dependencies
pip install -r requirements.txt

# ۳. تنظیم متغیرها
cp .env.example .env
# فایل .env رو ویرایش کن و BOT_TOKEN رو بذار

# ۴. تنظیم whitelist
# config.py رو باز کن و ALLOWED_USERS رو پر کن

# ۵. اجرا
python bot.py
```

---

## دیپلوی روی Railway

### گام ۱ — ساخت پروژه
1. به [railway.app](https://railway.app) برو
2. New Project → Deploy from GitHub repo
3. ریپو رو انتخاب کن

### گام ۲ — متغیرهای محیطی
در تب Variables اضافه کن:
```
BOT_TOKEN = توکن_ربات_تلگرام
DATA_DIR  = /data
```

### گام ۳ — Volume برای ذخیره فایل‌ها
1. در Railway: Add Volume
2. Mount path: `/data`
3. این volume تنظیمات کاربران و سربرگ‌ها رو نگه می‌داره

### گام ۴ — Deploy
Railway خودکار دیپلوی می‌کنه.

---

## استفاده

| دستور | کار |
|-------|-----|
| `/start` | شروع و راهنما |
| `/key` | تنظیم API Key + مدل + Provider |
| `/settings` | تنظیم فونت، سایز، سطح، حاشیه |
| `/header` | آپلود سربرگ (.docx) |
| `/me` | نمایش تنظیمات فعلی |
| `/cancel` | لغو عملیات جاری |
| متن سوالات | تولید فایل DOCX |

---

## Providers پشتیبانی‌شده

| Provider | مدل پیشنهادی | رایگان؟ |
|----------|--------------|---------|
| Google Gemini | gemini-2.0-flash | ✅ |
| Groq | llama-3.3-70b-versatile | ✅ |
| OpenRouter | google/gemini-flash-1.5 | ✅ (محدود) |
| OpenAI | gpt-4o-mini | 💰 |
| Anthropic | claude-haiku-4-5 | 💰 |

---

## ساختار فایل‌ها

```
exam_bot/
├── bot.py           # main — همه handler های تلگرام
├── ai_client.py     # ارتباط با AI API
├── docx_runner.py   # اجرای کد python-docx
├── storage.py       # ذخیره تنظیمات کاربر
├── config.py        # whitelist و تنظیمات اصلی
├── requirements.txt
├── Procfile
├── railway.toml
└── user_data/       # داده‌های کاربران (auto-created)
    └── {user_id}/
        ├── settings.json
        └── header.docx
```
