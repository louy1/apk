"""
arabic_text.py
Kivy ما يدعم تشكيل الحروف العربية (الربط بين الحروف واتجاه الكتابة) افتراضياً.
هذا الملف يجهز أي نص عربي قبل عرضه بـ Label/Button عشان يطلع متصل وبالاتجاه الصحيح.
"""

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    SUPPORT_AVAILABLE = True
except Exception:
    SUPPORT_AVAILABLE = False


def ar(text: str) -> str:
    """يجهز نص عربي (أو مختلط عربي/إنجليزي) للعرض الصحيح داخل Kivy."""
    if not text:
        return text
    if not SUPPORT_AVAILABLE:
        return text
    try:
        reshaped = arabic_reshaper.reshape(text)
        return get_display(reshaped)
    except Exception:
        return text
