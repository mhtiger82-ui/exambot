"""
Exam Bot — Telegram bot that turns raw exam questions into formatted DOCX files.
Powered by any OpenAI-compatible or Gemini AI provider.
"""

import os, json, logging, tempfile, traceback
from pathlib import Path
from telegram import Update, Document
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    ConversationHandler, ContextTypes, filters
)
from config import ALLOWED_USERS, BOT_TOKEN, DATA_DIR
from storage import UserStorage
from ai_client import AIClient, OCRClient
from docx_runner import run_ai_code

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)

# ── Conversation states ──────────────────────────────────────────────────────
AWAIT_KEY, AWAIT_MODEL, AWAIT_PROVIDER = range(3)
AWAIT_FONT, AWAIT_SIZE, AWAIT_LEVEL, AWAIT_MARGINS = range(3, 7)
AWAIT_HEADER_FILE = 7


# ── Auth decorator ───────────────────────────────────────────────────────────
def restricted(func):
    async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid = update.effective_user.id
        if uid not in ALLOWED_USERS:
            await update.message.reply_text("⛔ شما دسترسی ندارید.")
            log.warning("Unauthorized access attempt: user_id=%s", uid)
            return
        return await func(update, ctx)
    wrapper.__name__ = func.__name__
    return wrapper


# ── /start ───────────────────────────────────────────────────────────────────
@restricted
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 سلام! ربات تولید فایل امتحان\n\n"
        "دستورات:\n"
        "/key — تنظیم API Key و مدل\n"
        "/settings — تنظیمات فونت، سایز، سطح\n"
        "/header — آپلود سربرگ (فایل .docx)\n"
        "/me — نمایش تنظیمات فعلی\n"
        "/reset — پاک کردن همه تنظیمات\n\n"
        "متن سوالات رو بفرست یا عکس بفرست 📸"
    )


# ── /key ─────────────────────────────────────────────────────────────────────
@restricted
async def cmd_key(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🔑 API Key خودت رو بفرست:\n"
        "(مثال: AIzaSy... یا sk-...)"
    )
    return AWAIT_KEY

async def recv_key(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["pending_key"] = update.message.text.strip()
    await update.message.reply_text(
        "🤖 اسم مدل رو بفرست:\n\n"
        "نمونه‌ها:\n"
        "• gemini-2.0-flash  (Google)\n"
        "• gpt-4o-mini  (OpenAI)\n"
        "• llama-3.3-70b-versatile  (Groq)\n"
        "• claude-sonnet-4-6  (Anthropic)"
    )
    return AWAIT_MODEL

async def recv_model(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["pending_model"] = update.message.text.strip()
    await update.message.reply_text(
        "🌐 Provider رو انتخاب کن:\n\n"
        "1️⃣ Gemini (Google AI Studio)\n"
        "2️⃣ OpenAI\n"
        "3️⃣ Groq\n"
        "4️⃣ OpenRouter\n"
        "5️⃣ Anthropic\n"
        "6️⃣ دیگه (OpenAI-compatible) — Base URL بفرست"
    )
    return AWAIT_PROVIDER

async def recv_provider(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    providers = {
        "1": ("gemini",    "https://generativelanguage.googleapis.com/v1beta"),
        "2": ("openai",    "https://api.openai.com/v1"),
        "3": ("groq",      "https://api.groq.com/openai/v1"),
        "4": ("openrouter","https://openrouter.ai/api/v1"),
        "5": ("anthropic", "https://api.anthropic.com"),
    }
    uid = update.effective_user.id
    storage = UserStorage(uid)

    if text in providers:
        provider_id, base_url = providers[text]
    else:
        provider_id = "custom"
        base_url = text if text.startswith("http") else "https://" + text

    storage.save({
        "api_key": ctx.user_data.pop("pending_key"),
        "model":   ctx.user_data.pop("pending_model"),
        "provider": provider_id,
        "base_url": base_url,
    })
    await update.message.reply_text(
        f"✅ تنظیمات ذخیره شد!\n"
        f"Provider: {provider_id}\n"
        f"Model: {storage.get('model')}"
    )
    return ConversationHandler.END


# ── /settings ────────────────────────────────────────────────────────────────
@restricted
async def cmd_settings(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    s = UserStorage(uid)
    await update.message.reply_text(
        f"⚙️ تنظیمات فعلی:\n"
        f"• فونت: {s.get('font', 'Calibri')}\n"
        f"• سایز: {s.get('font_size', 12)}pt\n"
        f"• سطح: {s.get('level', '—')}\n"
        f"• حاشیه: {s.get('margins', 1.8)}cm\n\n"
        "فونت جدید رو بفرست (مثلاً: Calibri یا Arial):"
    )
    return AWAIT_FONT

async def recv_font(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["pending_font"] = update.message.text.strip()
    await update.message.reply_text("سایز فونت (عدد، مثلاً 12):")
    return AWAIT_SIZE

async def recv_size(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        size = int(update.message.text.strip())
        ctx.user_data["pending_size"] = size
    except ValueError:
        await update.message.reply_text("❌ عدد بفرست (مثلاً 12):")
        return AWAIT_SIZE
    await update.message.reply_text("نام سطح (مثلاً FF6A یا FF5B):")
    return AWAIT_LEVEL

async def recv_level(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["pending_level"] = update.message.text.strip()
    await update.message.reply_text("حاشیه صفحه (سانتیمتر، مثلاً 1.8):")
    return AWAIT_MARGINS

async def recv_margins(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        margins = float(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("❌ عدد بفرست (مثلاً 1.8):")
        return AWAIT_MARGINS

    uid = update.effective_user.id
    storage = UserStorage(uid)
    storage.save({
        "font": ctx.user_data.pop("pending_font"),
        "font_size": ctx.user_data.pop("pending_size"),
        "level": ctx.user_data.pop("pending_level"),
        "margins": margins,
    })
    await update.message.reply_text("✅ تنظیمات ذخیره شد!")
    return ConversationHandler.END


# ── /header ──────────────────────────────────────────────────────────────────
@restricted
async def cmd_header(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📄 فایل سربرگ (.docx) رو آپلود کن:\n"
        "(همون فایلی که لوگو و اطلاعات موسسه توشه)"
    )
    return AWAIT_HEADER_FILE

async def recv_header_file(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    doc: Document = update.message.document

    if not doc.file_name.endswith(".docx"):
        await update.message.reply_text("❌ فقط فایل .docx قبول میشه.")
        return AWAIT_HEADER_FILE

    storage = UserStorage(uid)
    header_path = storage.header_path()
    file = await doc.get_file()
    await file.download_to_drive(header_path)

    await update.message.reply_text("✅ سربرگ ذخیره شد! از این به بعد تو همه فایل‌ها استفاده میشه.")
    return ConversationHandler.END


# ── /me ──────────────────────────────────────────────────────────────────────
@restricted
async def cmd_me(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    s = UserStorage(uid)
    has_header = Path(s.header_path()).exists()
    has_key = bool(s.get("api_key"))
    await update.message.reply_text(
        f"👤 تنظیمات شما:\n\n"
        f"🔑 API Key: {'✅ تنظیم شده' if has_key else '❌ تنظیم نشده'}\n"
        f"🤖 Model: {s.get('model', '—')}\n"
        f"🌐 Provider: {s.get('provider', '—')}\n\n"
        f"🖊 فونت: {s.get('font', 'Calibri')}\n"
        f"📏 سایز: {s.get('font_size', 12)}pt\n"
        f"📚 سطح: {s.get('level', '—')}\n"
        f"📐 حاشیه: {s.get('margins', 1.8)}cm\n"
        f"📄 سربرگ: {'✅ آپلود شده' if has_header else '❌ آپلود نشده'}"
    )


# ── Main message handler (exam generation) ───────────────────────────────────
@restricted
async def handle_exam_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    storage = UserStorage(uid)

    # Check required settings
    if not storage.get("api_key"):
        await update.message.reply_text(
            "❌ اول API Key رو با /key تنظیم کن."
        )
        return

    questions_text = update.message.text.strip()
    if len(questions_text) < 20:
        await update.message.reply_text("❌ متن سوالات خیلی کوتاهه.")
        return

    status_msg = await update.message.reply_text("⏳ در حال پردازش...")

    try:
        # Build AI prompt
        settings = {
            "font":      storage.get("font", "Calibri"),
            "font_size": storage.get("font_size", 12),
            "level":     storage.get("level", ""),
            "margins":   storage.get("margins", 1.8),
        }
        header_path = storage.header_path()
        has_header = Path(header_path).exists()

        ai = AIClient(
            api_key=storage.get("api_key"),
            model=storage.get("model"),
            provider=storage.get("provider", "gemini"),
            base_url=storage.get("base_url", ""),
        )

        await status_msg.edit_text("🤖 در حال تولید کد...")
        code = await ai.generate_docx_code(questions_text, settings, header_path if has_header else None)

        await status_msg.edit_text("📝 در حال ساخت فایل...")
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
            output_path = tmp.name

        # ── finally تضمین می‌کنه فایل موقت همیشه پاک بشه ──────────────────
        try:
            success, error = run_ai_code(
                code,
                output_path=output_path,
                letterhead_path=header_path if has_header else None,
            )

            if not success:
                log.error("Code execution error:\n%s", error)
                await status_msg.edit_text(
                    f"❌ خطا در اجرای کد:\n```\n{error[:500]}\n```",
                    parse_mode="Markdown"
                )
                return

            level = settings["level"] or "EXAM"
            filename = f"FINAL_EXAM_{level}.docx"

            await status_msg.edit_text("📤 در حال ارسال فایل...")
            with open(output_path, "rb") as f:
                await update.message.reply_document(document=f, filename=filename)

            await status_msg.delete()

        finally:
            # همیشه اجرا میشه — چه موفق، چه خطا
            if os.path.exists(output_path):
                os.unlink(output_path)
                log.debug("Temp file cleaned up: %s", output_path)

    except Exception as e:
        log.error("Unexpected error: %s", traceback.format_exc())
        await status_msg.edit_text(f"❌ خطا: {str(e)[:300]}")


# ── Cancel ───────────────────────────────────────────────────────────────────
async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❎ لغو شد.")
    return ConversationHandler.END


# ── App builder ──────────────────────────────────────────────────────────────
# ── Photo handler (OCR) ──────────────────────────────────────────────────────
@restricted
async def handle_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    کاربر عکس می‌فرسته → OCR → تولید DOCX
    از همون AI API که کاربر تنظیم کرده استفاده می‌کنه.
    """
    uid = update.effective_user.id
    storage = UserStorage(uid)

    if not storage.get("api_key"):
        await update.message.reply_text("❌ اول API Key رو با /key تنظیم کن.")
        return

    status_msg = await update.message.reply_text("🔍 در حال استخراج متن از تصویر...")

    try:
        # ── دانلود تصویر با بالاترین کیفیت ───────────────────────────────────
        photo = update.message.photo[-1]   # آخری = بزرگ‌ترین
        file = await photo.get_file()
        image_bytes = await file.download_as_bytearray()

        # ── OCR ───────────────────────────────────────────────────────────────
        ocr = OCRClient(
            api_key=storage.get("api_key"),
            model=storage.get("model"),
            provider=storage.get("provider", "gemini"),
            base_url=storage.get("base_url", ""),
        )
        extracted_text = await ocr.extract_text(bytes(image_bytes))

        if not extracted_text.strip():
            await status_msg.edit_text("❌ متنی در تصویر پیدا نشد.")
            return

        # ── نمایش متن استخراج‌شده به کاربر ───────────────────────────────────
        preview = extracted_text[:300] + ("..." if len(extracted_text) > 300 else "")
        await status_msg.edit_text(
            f"✅ متن استخراج شد:\n\n`{preview}`\n\n⏳ در حال تولید فایل...",
            parse_mode="Markdown"
        )

        # ── تولید DOCX با همان flow متن ───────────────────────────────────────
        settings = {
            "font":      storage.get("font", "Calibri"),
            "font_size": storage.get("font_size", 12),
            "level":     storage.get("level", ""),
            "margins":   storage.get("margins", 1.8),
        }
        header_path = storage.header_path()
        has_header = Path(header_path).exists()

        ai = AIClient(
            api_key=storage.get("api_key"),
            model=storage.get("model"),
            provider=storage.get("provider", "gemini"),
            base_url=storage.get("base_url", ""),
        )
        code = await ai.generate_docx_code(extracted_text, settings, header_path if has_header else None)

        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
            output_path = tmp.name

        try:
            from docx_runner import run_ai_code
            success, error = run_ai_code(
                code,
                output_path=output_path,
                letterhead_path=header_path if has_header else None,
            )
            if not success:
                await status_msg.edit_text(
                    f"❌ خطا در ساخت فایل:\n```\n{error[:400]}\n```",
                    parse_mode="Markdown"
                )
                return

            level = settings["level"] or "EXAM"
            filename = f"FINAL_EXAM_{level}.docx"
            await status_msg.edit_text("📤 در حال ارسال فایل...")
            with open(output_path, "rb") as f:
                await update.message.reply_document(document=f, filename=filename)
            await status_msg.delete()

        finally:
            if os.path.exists(output_path):
                os.unlink(output_path)

    except Exception as e:
        log.error("OCR handler error: %s", traceback.format_exc())
        await status_msg.edit_text(f"❌ خطا: {str(e)[:300]}")


# ── Document (PDF) handler (OCR) ─────────────────────────────────────────────
@restricted
async def handle_document_ocr(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    اگه کاربر عکس رو به صورت فایل (بدون فشرده‌سازی) بفرسته.
    تلگرام عکس‌هایی که به صورت Document ارسال میشن رو اینجا می‌گیریم.
    """
    doc = update.message.document
    if not doc:
        return

    mime = doc.mime_type or ""
    if not mime.startswith("image/"):
        # فایل DOCX یا غیر تصویر — نادیده بگیر (header handler اون رو می‌گیره)
        return

    # تبدیل به photo update و پردازش
    status_msg = await update.message.reply_text("🔍 استخراج متن از تصویر...")
    uid = update.effective_user.id
    storage = UserStorage(uid)

    if not storage.get("api_key"):
        await status_msg.edit_text("❌ اول API Key رو با /key تنظیم کن.")
        return

    try:
        file = await doc.get_file()
        image_bytes = bytes(await file.download_as_bytearray())

        # تشخیص mime type از extension
        ext = (doc.file_name or "img.jpg").rsplit(".", 1)[-1].lower()
        mime_map = {"jpg": "image/jpeg", "jpeg": "image/jpeg",
                    "png": "image/png", "webp": "image/webp"}
        mime_type = mime_map.get(ext, "image/jpeg")

        ocr = OCRClient(
            api_key=storage.get("api_key"),
            model=storage.get("model"),
            provider=storage.get("provider", "gemini"),
            base_url=storage.get("base_url", ""),
        )
        extracted = await ocr.extract_text(image_bytes, mime=mime_type)

        if not extracted.strip():
            await status_msg.edit_text("❌ متنی در تصویر پیدا نشد.")
            return

        await status_msg.edit_text(
            f"✅ متن استخراج شد — حالا فایل DOCX می‌سازم...\n\n"
            f"`{extracted[:200]}...`",
            parse_mode="Markdown"
        )

        # ─ ادامه مثل handle_photo ─
        settings = {
            "font": storage.get("font", "Calibri"),
            "font_size": storage.get("font_size", 12),
            "level": storage.get("level", ""),
            "margins": storage.get("margins", 1.8),
        }
        header_path = storage.header_path()
        has_header = Path(header_path).exists()

        ai = AIClient(
            api_key=storage.get("api_key"),
            model=storage.get("model"),
            provider=storage.get("provider", "gemini"),
            base_url=storage.get("base_url", ""),
        )
        code = await ai.generate_docx_code(extracted, settings, header_path if has_header else None)

        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
            output_path = tmp.name

        try:
            from docx_runner import run_ai_code
            success, error = run_ai_code(code, output_path=output_path,
                                          letterhead_path=header_path if has_header else None)
            if not success:
                await status_msg.edit_text(f"❌ خطا:\n```\n{error[:400]}\n```", parse_mode="Markdown")
                return

            level = settings["level"] or "EXAM"
            with open(output_path, "rb") as f:
                await update.message.reply_document(document=f, filename=f"FINAL_EXAM_{level}.docx")
            await status_msg.delete()
        finally:
            if os.path.exists(output_path):
                os.unlink(output_path)

    except Exception as e:
        log.error("Document OCR error: %s", traceback.format_exc())
        await status_msg.edit_text(f"❌ خطا: {str(e)[:300]}")


def build_app():
    app = Application.builder().token(BOT_TOKEN).build()

    key_conv = ConversationHandler(
        entry_points=[CommandHandler("key", cmd_key)],
        states={
            AWAIT_KEY:      [MessageHandler(filters.TEXT & ~filters.COMMAND, recv_key)],
            AWAIT_MODEL:    [MessageHandler(filters.TEXT & ~filters.COMMAND, recv_model)],
            AWAIT_PROVIDER: [MessageHandler(filters.TEXT & ~filters.COMMAND, recv_provider)],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
    )

    settings_conv = ConversationHandler(
        entry_points=[CommandHandler("settings", cmd_settings)],
        states={
            AWAIT_FONT:    [MessageHandler(filters.TEXT & ~filters.COMMAND, recv_font)],
            AWAIT_SIZE:    [MessageHandler(filters.TEXT & ~filters.COMMAND, recv_size)],
            AWAIT_LEVEL:   [MessageHandler(filters.TEXT & ~filters.COMMAND, recv_level)],
            AWAIT_MARGINS: [MessageHandler(filters.TEXT & ~filters.COMMAND, recv_margins)],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
    )

    header_conv = ConversationHandler(
        entry_points=[CommandHandler("header", cmd_header)],
        states={
            AWAIT_HEADER_FILE: [MessageHandler(filters.Document.ALL, recv_header_file)],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("me", cmd_me))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(key_conv)
    app.add_handler(settings_conv)
    app.add_handler(header_conv)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_exam_text))

    # عکس فشرده‌شده توسط تلگرام
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))

    # عکس ارسال‌شده به عنوان فایل (Send as File → بدون فشرده‌سازی)
    app.add_handler(MessageHandler(
        filters.Document.IMAGE,
        handle_document_ocr
    ))

    return app


if __name__ == "__main__":
    build_app().run_polling(drop_pending_updates=True)


# ── /reset ────────────────────────────────────────────────────────────────────
@restricted
async def cmd_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """پاک کردن همه تنظیمات یه کاربر."""
    uid = update.effective_user.id
    storage = UserStorage(uid)
    settings_file = Path(storage.settings_file)
    header_file   = Path(storage.header_path())

    deleted = []
    if settings_file.exists():
        settings_file.unlink()
        deleted.append("تنظیمات")
    if header_file.exists():
        header_file.unlink()
        deleted.append("سربرگ")

    if deleted:
        await update.message.reply_text(f"🗑 پاک شد: {' + '.join(deleted)}")
    else:
        await update.message.reply_text("ℹ️ چیزی برای پاک کردن وجود نداشت.")
