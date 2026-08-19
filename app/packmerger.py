"""
packmerger.py (v2)
منطق الدمج الأساسي + تحسينات: تحقق من صحة الحزم، إعادة توليد UUID عند التعارض،
تعديل الوصف، تطبيع الأيقونة لمقاس Bedrock الصحيح.
"""

import json
import shutil
import zipfile
import uuid as uuid_lib
from pathlib import Path

try:
    from PIL import Image
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False


BEDROCK_ICON_SIZE = (128, 128)


def extract_archive(archive_path: Path, dest_dir: Path) -> bool:
    try:
        with zipfile.ZipFile(archive_path, "r") as z:
            z.extractall(dest_dir)
        return True
    except zipfile.BadZipFile:
        return False


def _read_manifest(manifest_path: Path):
    with open(manifest_path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def _write_manifest(manifest_path: Path, data: dict):
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def find_packs(root: Path):
    """يرجع قائمة dict لكل حزمة لقاها تحت root (بأي عمق)، مع بيانات إضافية ورسائل تحقق."""
    packs = []
    for manifest_path in root.rglob("manifest.json"):
        pack_dir = manifest_path.parent
        try:
            data = _read_manifest(manifest_path)
        except Exception:
            continue

        modules = data.get("modules", [])
        pack_type = "behavior_pack"
        for m in modules:
            t = m.get("type", "").lower()
            if t == "resources":
                pack_type = "resource_pack"
                break
            elif t in ("data", "script"):
                pack_type = "behavior_pack"
                break

        header = data.get("header", {})
        pack_name = header.get("name", pack_dir.name)
        pack_desc = header.get("description", "")
        pack_uuid = header.get("uuid") or str(uuid_lib.uuid4())
        pack_version = header.get("version", [1, 0, 0])
        min_engine = header.get("min_engine_version", [1, 20, 0])

        icon_path = None
        for candidate in ("pack_icon.png", "pack_icon.jpeg", "pack_icon.jpg"):
            p = pack_dir / candidate
            if p.exists():
                icon_path = p
                break

        warnings = []
        if not icon_path:
            warnings.append("لا توجد أيقونة (pack_icon.png)")
        if not pack_desc:
            warnings.append("لا يوجد وصف")
        if not header.get("uuid"):
            warnings.append("UUID مفقود، تم توليد واحد جديد")

        packs.append({
            "manifest_path": manifest_path,
            "path": pack_dir,
            "type": pack_type,
            "name": pack_name,
            "description": pack_desc,
            "uuid": pack_uuid,
            "version": pack_version,
            "min_engine_version": min_engine,
            "icon_path": icon_path,
            "warnings": warnings,
            "included": True,
        })
    return packs


def safe_folder_name(name: str, uid: str) -> str:
    clean = "".join(c for c in name if c.isalnum() or c in (" ", "_", "-")).strip()
    clean = clean.replace(" ", "_") or "pack"
    short_uid = uid.split("-")[0] if uid else "0000"
    return f"{clean}_{short_uid}"


def find_duplicate_uuids(packs: list):
    """يرجع set من الـ uuids المكررة بين الحزم."""
    seen = set()
    dupes = set()
    for p in packs:
        if p["uuid"] in seen:
            dupes.add(p["uuid"])
        seen.add(p["uuid"])
    return dupes


def regenerate_uuid(pack: dict):
    """يولد UUID جديد للحزمة (header + كل modules) عشان يحل تعارض الدمج."""
    try:
        data = _read_manifest(pack["manifest_path"])
        new_header_uuid = str(uuid_lib.uuid4())
        data.setdefault("header", {})["uuid"] = new_header_uuid

        for m in data.get("modules", []):
            m["uuid"] = str(uuid_lib.uuid4())

        _write_manifest(pack["manifest_path"], data)
        pack["uuid"] = new_header_uuid
        pack["warnings"] = [w for w in pack["warnings"] if "UUID" not in w]
        return True
    except Exception as e:
        print(f"تعذر تجديد UUID للحزمة {pack['name']}: {e}")
        return False


def apply_pack_edits(pack: dict, new_name: str = None, new_description: str = None,
                      new_icon_path: str = None):
    """يطبق تعديلات الاسم/الوصف/الأيقونة على الحزمة قبل الدمج."""
    name_changed = new_name and new_name.strip() and new_name.strip() != pack["name"]
    desc_changed = new_description is not None and new_description.strip() != pack.get("description", "")

    if name_changed or desc_changed:
        try:
            data = _read_manifest(pack["manifest_path"])
            header = data.setdefault("header", {})
            if name_changed:
                header["name"] = new_name.strip()
                pack["name"] = new_name.strip()
            if desc_changed:
                header["description"] = new_description.strip()
                pack["description"] = new_description.strip()
            _write_manifest(pack["manifest_path"], data)
        except Exception as e:
            print(f"تعذر تعديل بيانات الحزمة {pack['name']}: {e}")

    if new_icon_path:
        try:
            target_icon = pack["path"] / "pack_icon.png"
            if PIL_AVAILABLE:
                img = Image.open(new_icon_path).convert("RGBA")
                img = img.resize(BEDROCK_ICON_SIZE, Image.LANCZOS)
                img.save(target_icon, "PNG")
            else:
                shutil.copyfile(new_icon_path, target_icon)

            for old in ("pack_icon.jpeg", "pack_icon.jpg"):
                old_p = pack["path"] / old
                if old_p.exists() and old_p != target_icon:
                    old_p.unlink()
            pack["icon_path"] = target_icon
            pack["warnings"] = [w for w in pack["warnings"] if "أيقونة" not in w]
        except Exception as e:
            print(f"تعذر تغيير أيقونة الحزمة {pack['name']}: {e}")


def merge_to_mcaddon(packs: list, output_path: Path, progress_cb=None):
    """
    يضغط الحزم المختارة (included=True) في ملف mcaddon واحد.
    progress_cb(current, total) اختياري لتحديث شريط التقدم.
    """
    included_packs = [p for p in packs if p.get("included", True)]
    seen_uuids = set()
    if output_path.exists():
        output_path.unlink()

    total = len(included_packs)
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, pack in enumerate(included_packs, start=1):
            if pack["uuid"] in seen_uuids:
                if progress_cb:
                    progress_cb(i, total)
                continue
            seen_uuids.add(pack["uuid"])

            folder_name = safe_folder_name(pack["name"], pack["uuid"])
            for file_path in pack["path"].rglob("*"):
                if file_path.is_file():
                    arcname = Path(folder_name) / file_path.relative_to(pack["path"])
                    zf.write(file_path, arcname)

            if progress_cb:
                progress_cb(i, total)

    return output_path
