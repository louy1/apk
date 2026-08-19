"""
android_storage.py
على أندرويد 10+، منتقي الملفات (filechooser) يرجع "content://" URIs مو مسارات حقيقية.
هذا الملف يحول أي URI إلى ملف حقيقي بمساحة التطبيق، ويرفع الملف النهائي لمجلد التنزيلات
باستخدام SAF (Storage Access Framework) عبر مكتبة androidstorage4kivy، بدون الحاجة
لصلاحيات التخزين الخطرة (MANAGE_EXTERNAL_STORAGE) اللي أندرويد الحديث يقيدها بشدة.
"""

from pathlib import Path

try:
    from android.storage import app_storage_path
    ANDROID = True
except Exception:
    ANDROID = False

try:
    from androidstorage4kivy import SharedStorage
    SHARED_STORAGE_AVAILABLE = True
except Exception:
    SHARED_STORAGE_AVAILABLE = False

_shared_storage = None


def _get_shared_storage():
    global _shared_storage
    if _shared_storage is None and SHARED_STORAGE_AVAILABLE:
        _shared_storage = SharedStorage()
    return _shared_storage


def resolve_selection_to_path(selection: str, cache_dir: Path) -> str:
    """
    يحول أي عنصر راجع من filechooser لمسار حقيقي على القرص.
    لو مو content:// (يعني ديسكتوب أو مسار عادي) يرجعه كما هو.
    """
    if not selection:
        return selection

    if not str(selection).startswith("content://"):
        return selection

    if not (ANDROID and SHARED_STORAGE_AVAILABLE):
        return selection

    ss = _get_shared_storage()
    if ss is None:
        return selection

    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        local_path = ss.copy_from_shared(selection)
        return local_path
    except Exception as e:
        print(f"تعذر نسخ الملف من التخزين المشترك: {e}")
        return selection


def save_to_downloads(local_file_path: Path) -> bool:
    """
    يرفع ملف من مساحة التطبيق الخاصة إلى مجلد Downloads العام عبر SAF.
    يرجع True لو نجح.
    """
    if not (ANDROID and SHARED_STORAGE_AVAILABLE):
        return False

    ss = _get_shared_storage()
    if ss is None:
        return False

    try:
        ss.copy_to_shared(str(local_file_path), collection="downloads")
        return True
    except Exception as e:
        print(f"تعذر حفظ الملف بمجلد التنزيلات: {e}")
        return False


def get_app_private_dir() -> Path:
    if ANDROID:
        try:
            return Path(app_storage_path())
        except Exception:
            pass
    return Path.home() / ".addonmerger"
