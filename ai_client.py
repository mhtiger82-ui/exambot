"""
AI Client — پشتیبانی از چند Provider مختلف برای تولید کد python-docx.
"""

import re
import aiohttp
import logging

log = logging.getLogger(__name__)

# ── System prompt ─────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are an expert Python developer specializing in python-docx exam document generation.

Your ONLY job: write executable Python code that creates a formatted exam DOCX file.

RULES:
- Output ONLY Python code. No markdown. No explanations. No triple backticks.
- The code must be self-contained and run with exec().
- Variables already defined (do NOT redefine): output_path (str), letterhead_path (str or None)
- If letterhead_path is not None: open it with Document(letterhead_path) as base document.
- If letterhead_path is None: create Document() from scratch.
- Always save to output_path at the end: doc.save(output_path)

IMPORTS TO USE:
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

FORMATTING RULES:
- FONT: use the font name from settings for all runs
- SECTION HEADERS (A. B. C. ...): bold, section_sz, spacing before=200 after=100
- BODY TEXT: body_sz, spacing after=120, line rule auto, line=276
- Word bank: single-row bordered table, text centered in each cell
- Fill-in-blank underline: use "____________" (12 underscores)
- True/False checkboxes: "True  □    False  □"
- Image placeholders: dashed-border table cell with label text
- Writing lines: "→  ___________________________"
- Passive/rewrite: sentence then "→  ___________________________" on next line
- Page margins: use settings margins value in cm
- Set page margins in section properties

HOW TO SET PAGE MARGINS:
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
section = doc.sections[0]
section.top_margin = Cm(margin)
section.bottom_margin = Cm(margin)
section.left_margin = Cm(margin)
section.right_margin = Cm(margin)

HOW TO ADD DASHED BORDER CELLS (for image placeholders):
def set_cell_border(cell, border_type="dashed"):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    for side in ["top","left","bottom","right"]:
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "dashed")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:color"), "999999")
        tcPr.append(el)

WORD BANK TABLE:
table = doc.add_table(rows=1, cols=len(words))
for i, word in enumerate(words):
    cell = table.cell(0, i)
    cell.text = word
    # set solid border on all sides
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in p.runs:
        run.font.name = font
        run.font.size = Pt(body_pt)

IMPORTANT: After adding content to a paragraph, always set font on all runs:
    for run in para.runs:
        run.font.name = FONT
        run.font.size = Pt(size)
"""


def _build_user_prompt(questions: str, settings: dict, has_header: bool) -> str:
    font = settings.get("font", "Calibri")
    body_pt = settings.get("font_size", 12)
    section_pt = body_pt + 2
    level = settings.get("level", "")
    margin = settings.get("margins", 1.8)

    return f"""SETTINGS:
font = "{font}"
body_pt = {body_pt}
section_pt = {section_pt}
level = "{level}"
margin = {margin}  # cm

LETTERHEAD: {"YES - use Document(letterhead_path) as base" if has_header else "NO - use Document()"}

EXAM QUESTIONS TO FORMAT:
{questions}

Write the complete python-docx code now. Remember: output_path and letterhead_path are already defined."""


class AIClient:
    def __init__(self, api_key: str, model: str, provider: str, base_url: str = ""):
        self.api_key = api_key
        self.model = model
        self.provider = provider.lower()
        self.base_url = base_url

    async def generate_docx_code(self, questions: str, settings: dict, letterhead_path) -> str:
        has_header = letterhead_path is not None
        user_msg = _build_user_prompt(questions, settings, has_header)

        if self.provider == "gemini":
            return await self._call_gemini(user_msg)
        elif self.provider == "anthropic":
            return await self._call_anthropic(user_msg)
        else:
            # OpenAI-compatible: openai, groq, openrouter, custom
            return await self._call_openai_compatible(user_msg)

    # ── Gemini ────────────────────────────────────────────────────────────────
    async def _call_gemini(self, user_msg: str) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        payload = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"parts": [{"text": user_msg}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 8192},
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=120)) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    raise RuntimeError(f"Gemini API error {resp.status}: {body[:400]}")
                data = await resp.json()
                return _extract_gemini(data)

    # ── OpenAI-compatible ─────────────────────────────────────────────────────
    async def _call_openai_compatible(self, user_msg: str) -> str:
        base = self.base_url or "https://api.openai.com/v1"
        url = f"{base.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": user_msg},
            ],
            "temperature": 0.2,
            "max_tokens": 8192,
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=120)) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    raise RuntimeError(f"API error {resp.status}: {body[:400]}")
                data = await resp.json()
                return data["choices"][0]["message"]["content"]

    # ── Anthropic ─────────────────────────────────────────────────────────────
    async def _call_anthropic(self, user_msg: str) -> str:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": 8192,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user_msg}],
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=120)) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    raise RuntimeError(f"Anthropic API error {resp.status}: {body[:400]}")
                data = await resp.json()
                return data["content"][0]["text"]


# ── Helpers ───────────────────────────────────────────────────────────────────
def _extract_gemini(data: dict) -> str:
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"Unexpected Gemini response: {data}") from e


def clean_code(raw: str) -> str:
    """Strip markdown fences if AI added them despite instructions."""
    raw = re.sub(r"^```(?:python)?\n?", "", raw.strip())
    raw = re.sub(r"\n?```$", "", raw.strip())
    return raw.strip()


# ══════════════════════════════════════════════════════════════════════════════
# OCR — استخراج متن از تصویر با همون AI API
# ══════════════════════════════════════════════════════════════════════════════

OCR_PROMPT = """Extract all text from this exam image exactly as written.
Keep the original structure: section letters (A. B. C.), numbers, sub-items (a. b. c.).
Output ONLY the extracted text. No commentary. No markdown."""


class OCRClient:
    """
    از همون API key و مدل کاربر استفاده می‌کنه.
    هر provider پروتکل متفاوتی برای ارسال تصویر داره.
    """

    def __init__(self, api_key: str, model: str, provider: str, base_url: str = ""):
        self.api_key = api_key
        self.model = model
        self.provider = provider.lower()
        self.base_url = base_url

    async def extract_text(self, image_bytes: bytes, mime: str = "image/jpeg") -> str:
        """
        image_bytes: raw bytes of the image
        mime:        image/jpeg  |  image/png  |  image/webp
        Returns extracted text string.
        """
        import base64
        b64 = base64.b64encode(image_bytes).decode()

        if self.provider == "gemini":
            return await self._ocr_gemini(b64, mime)
        elif self.provider == "anthropic":
            return await self._ocr_anthropic(b64, mime)
        else:
            # openai / groq / openrouter / custom — همه OpenAI-compatible هستن
            return await self._ocr_openai(b64, mime)

    # ── Gemini Vision ─────────────────────────────────────────────────────────
    async def _ocr_gemini(self, b64: str, mime: str) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        payload = {
            "contents": [{
                "parts": [
                    {"inline_data": {"mime_type": mime, "data": b64}},
                    {"text": OCR_PROMPT},
                ]
            }],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 4096},
        }
        async with aiohttp.ClientSession() as s:
            async with s.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=60)) as r:
                if r.status != 200:
                    raise RuntimeError(f"Gemini OCR error {r.status}: {await r.text()}")
                return _extract_gemini(await r.json())

    # ── OpenAI-compatible Vision (gpt-4o-mini, llava, groq llama-vision ...) ──
    async def _ocr_openai(self, b64: str, mime: str) -> str:
        base = self.base_url or "https://api.openai.com/v1"
        url = f"{base.rstrip('/')}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "max_tokens": 4096,
            "messages": [{
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    },
                    {"type": "text", "text": OCR_PROMPT},
                ],
            }],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        async with aiohttp.ClientSession() as s:
            async with s.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=60)) as r:
                if r.status != 200:
                    raise RuntimeError(f"OpenAI OCR error {r.status}: {await r.text()}")
                data = await r.json()
                return data["choices"][0]["message"]["content"]

    # ── Anthropic Vision ──────────────────────────────────────────────────────
    async def _ocr_anthropic(self, b64: str, mime: str) -> str:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": [{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": mime, "data": b64},
                    },
                    {"type": "text", "text": OCR_PROMPT},
                ],
            }],
        }
        async with aiohttp.ClientSession() as s:
            async with s.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=60)) as r:
                if r.status != 200:
                    raise RuntimeError(f"Anthropic OCR error {r.status}: {await r.text()}")
                data = await r.json()
                return data["content"][0]["text"]
