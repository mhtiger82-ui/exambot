"""
AI کد python-docx رو اینجا اجرا می‌کنیم.

بهبودها:
 1. Sanitization — قبل از exec، کد برای دستورات خطرناک اسکن می‌شه
 2. Namespace محدود — فقط ماژول‌های مورد نیاز در دسترس هستن
"""

import ast
import traceback
import logging
from ai_client import clean_code

log = logging.getLogger(__name__)

# ── Blacklist: نام ماژول‌ها و توابعی که نباید در کد AI باشن ──────────────────
FORBIDDEN_MODULES = {
    "os", "sys", "subprocess", "shutil", "socket",
    "http", "urllib", "requests", "aiohttp",
    "importlib", "builtins", "eval", "exec",
    "open",   # open مجاز نیست — فقط از طریق docx کار میشه
    "pathlib", "glob", "io",
    "__import__",
}

# توابع builtin مجاز (لیست سفید)
SAFE_BUILTINS = {
    "print", "len", "range", "enumerate", "zip",
    "str", "int", "float", "bool", "list", "dict", "tuple", "set",
    "min", "max", "sum", "abs", "round",
    "isinstance", "hasattr", "getattr", "setattr",
    "True", "False", "None",
    "__name__", "__import__",  # برای import داخل exec لازمه
}


class UnsafeCodeError(Exception):
    pass


def sanitize(code: str) -> None:
    """
    Parse the AST and raise UnsafeCodeError if forbidden patterns are found.
    این تابع فقط اسکن می‌کنه — کد رو اجرا نمی‌کنه.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise UnsafeCodeError(f"Syntax error in AI code: {e}") from e

    for node in ast.walk(tree):

        # چک import ها
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = ""
            if isinstance(node, ast.Import):
                for alias in node.names:
                    module = alias.name.split(".")[0]
                    if module in FORBIDDEN_MODULES:
                        raise UnsafeCodeError(f"Forbidden import: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                module = (node.module or "").split(".")[0]
                if module in FORBIDDEN_MODULES:
                    raise UnsafeCodeError(f"Forbidden import from: {node.module}")

        # چک __dunder__ attribute access (مثل __class__.__subclasses__)
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                if node.attr not in ("__init__", "__name__"):
                    raise UnsafeCodeError(f"Forbidden dunder attribute: {node.attr}")

        # چک مستقیم exec/eval در کد
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in ("exec", "eval", "compile", "__import__"):
                    raise UnsafeCodeError(f"Forbidden call: {node.func.id}()")


def _make_safe_builtins() -> dict:
    """فقط builtins ایمن رو برمی‌گردونه."""
    import builtins
    safe = {}
    for name in SAFE_BUILTINS:
        if hasattr(builtins, name):
            safe[name] = getattr(builtins, name)
    # __import__ رو اضافه می‌کنیم تا import داخل exec کار کنه
    # ولی با یه wrapper که فقط ماژول‌های مجاز رو اجازه میده
    allowed_top = {
        "docx", "docx.shared", "docx.enum", "docx.enum.text",
        "docx.oxml", "docx.oxml.ns",
        "copy", "re", "math",
    }

    original_import = builtins.__import__

    def safe_import(name, *args, **kwargs):
        top = name.split(".")[0]
        if top not in {m.split(".")[0] for m in allowed_top}:
            raise ImportError(f"Import not allowed: {name}")
        return original_import(name, *args, **kwargs)

    safe["__import__"] = safe_import
    safe["__builtins__"] = safe  # خودش رو به عنوان builtins بذاره
    return safe


def run_ai_code(
    raw_code: str,
    output_path: str,
    letterhead_path: str | None,
) -> tuple[bool, str]:
    """
    Execute AI-generated python-docx code safely.

    مراحل:
      1. clean کردن markdown fences
      2. sanitize (AST scan)
      3. exec در namespace محدود

    Returns:
        (True, "")             on success
        (False, error_message) on failure
    """
    code = clean_code(raw_code)
    log.info("Executing AI code (%d chars)", len(code))
    log.debug("--- CODE START ---\n%s\n--- CODE END ---", code)

    # ── ۱. Sanitize ───────────────────────────────────────────────────────────
    try:
        sanitize(code)
    except UnsafeCodeError as e:
        log.warning("UNSAFE code blocked: %s", e)
        return False, f"کد ناامن بلاک شد:\n{e}"

    # ── ۲. Build safe namespace ───────────────────────────────────────────────
    namespace = {
        **_make_safe_builtins(),
        "output_path":     output_path,
        "letterhead_path": letterhead_path,
    }

    # ── ۳. Execute ────────────────────────────────────────────────────────────
    try:
        exec(compile(code, "<ai_generated>", "exec"), namespace)
        return True, ""
    except Exception:
        err = traceback.format_exc()
        log.error("AI code execution failed:\n%s", err)
        return False, err
