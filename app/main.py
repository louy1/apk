"""
Addon Merger v3 - دمج ملفات mcaddon/mcpack مع دعم عربي صحيح وإصلاح آلية اختيار/حفظ الملفات
على أندرويد 10+ (Storage Access Framework بدل المسارات المباشرة).
"""

import json
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.image import Image
from kivy.uix.popup import Popup
from kivy.uix.checkbox import CheckBox
from kivy.uix.progressbar import ProgressBar
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelItem
from kivy.metrics import dp
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.core.text import LabelBase
from kivy.graphics import Color, RoundedRectangle

import packmerger as pm
from arabic_text import ar
from android_storage import resolve_selection_to_path, save_to_downloads, get_app_private_dir

try:
    from plyer import filechooser, share
except Exception:
    filechooser = None
    share = None

try:
    from android.permissions import request_permissions, Permission
    ANDROID = True
except Exception:
    ANDROID = False


# ---------- تسجيل الخط العربي ----------
FONT_PATH = str(Path(__file__).parent / "fonts" / "NotoNaskhArabic.ttf")
try:
    LabelBase.register(name="Arabic", fn_regular=FONT_PATH)
    ARABIC_FONT = "Arabic"
except Exception as e:
    print(f"تعذر تحميل الخط العربي: {e}")
    ARABIC_FONT = None


THEME = {
    "bg": (0.09, 0.10, 0.12, 1),
    "panel": (0.15, 0.16, 0.19, 1),
    "panel_light": (0.19, 0.20, 0.24, 1),
    "text": (0.94, 0.94, 0.95, 1),
    "muted": (0.62, 0.63, 0.67, 1),
    "accent": (0.35, 0.68, 0.95, 1),
    "accent_dark": (0.22, 0.5, 0.78, 1),
    "warn": (0.95, 0.68, 0.28, 1),
    "danger": (0.92, 0.35, 0.38, 1),
    "success": (0.35, 0.82, 0.55, 1),
}


def styled_label(text, **kwargs):
    kwargs.setdefault("font_name", ARABIC_FONT)
    kwargs.setdefault("color", THEME["text"])
    kwargs.setdefault("halign", "right")
    lbl = Label(text=ar(text), **kwargs)
    lbl.bind(size=lambda *_: setattr(lbl, "text_size", lbl.size))
    return lbl


def styled_button(text, **kwargs):
    kwargs.setdefault("font_name", ARABIC_FONT)
    kwargs.setdefault("background_normal", "")
    kwargs.setdefault("background_color", THEME["accent"])
    kwargs.setdefault("color", (1, 1, 1, 1))
    return Button(text=ar(text), **kwargs)


class RoundedCard(BoxLayout):
    """حاوية ببطاقة بزوايا دائرية وخلفية ملونة، تستخدم لكل صف حزمة."""

    def __init__(self, bg_color=None, **kwargs):
        super().__init__(**kwargs)
        self._bg_color = bg_color or THEME["panel"]
        with self.canvas.before:
            Color(*self._bg_color)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(12)])
        self.bind(pos=self._update_rect, size=self._update_rect)

    def _update_rect(self, *args):
        self._rect.pos = self.pos
        self._rect.size = self.size


def get_downloads_cache_name() -> Path:
    """مجلد داخلي مؤقت (private) تحفظ فيه قبل الرفع النهائي لـ Downloads."""
    d = get_app_private_dir() / "outputs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def history_file() -> Path:
    return get_app_private_dir() / "history.json"


def load_history():
    f = history_file()
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_history(entries):
    history_file().write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")


class PackRow(RoundedCard):
    """صف حزمة: تضمين + أيقونة + اسم + وصف + تحذيرات + زر أيقونة + زر تجديد UUID عند التعارض"""

    def __init__(self, pack: dict, on_icon_change, on_toggle, on_regen_uuid, **kwargs):
        super().__init__(orientation="vertical", size_hint_y=None, height=dp(150),
                          spacing=dp(4), padding=dp(10), bg_color=THEME["panel"], **kwargs)
        self.pack = pack
        self.on_icon_change = on_icon_change
        self.on_regen_uuid = on_regen_uuid

        top_row = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(72))

        self.checkbox = CheckBox(active=pack.get("included", True), size_hint=(None, None), size=(dp(36), dp(36)))
        self.checkbox.bind(active=lambda cb, val: on_toggle(pack, val))
        top_row.add_widget(self.checkbox)

        icon_src = str(pack["icon_path"]) if pack["icon_path"] else ""
        self.icon_widget = Image(source=icon_src, size_hint=(None, None), size=(dp(56), dp(56)))
        top_row.add_widget(self.icon_widget)

        info_box = BoxLayout(orientation="vertical", spacing=dp(2))
        type_txt = "حزمة سلوكيات" if pack["type"] == "behavior_pack" else "حزمة موارد"
        self.type_label = styled_label(type_txt, size_hint_y=None, height=dp(18),
                                        font_size=dp(11), color=THEME["accent"])
        self.name_input = TextInput(text=pack["name"], multiline=False, size_hint_y=None, height=dp(38),
                                     font_name=ARABIC_FONT, halign="right",
                                     background_color=THEME["panel_light"], foreground_color=THEME["text"])
        info_box.add_widget(self.type_label)
        info_box.add_widget(self.name_input)
        top_row.add_widget(info_box)

        change_icon_btn = styled_button("أيقونة", size_hint=(None, None), size=(dp(76), dp(50)),
                                         font_size=dp(12))
        change_icon_btn.bind(on_release=self._pick_icon)
        top_row.add_widget(change_icon_btn)

        self.add_widget(top_row)

        self.desc_input = TextInput(text=pack.get("description", ""), multiline=False,
                                     size_hint_y=None, height=dp(36), font_name=ARABIC_FONT,
                                     halign="right", hint_text=ar("وصف الحزمة (اختياري)"),
                                     background_color=THEME["panel_light"], foreground_color=THEME["text"])
        self.add_widget(self.desc_input)

        bottom_row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(26), spacing=dp(6))
        self.warn_label = styled_label(self._warnings_text(), font_size=dp(11),
                                        color=THEME["warn"], size_hint_x=1)
        bottom_row.add_widget(self.warn_label)

        self.regen_btn = styled_button("تجديد UUID", size_hint=(None, None), size=(dp(104), dp(26)),
                                        font_size=dp(11), background_color=THEME["danger"])
        self.regen_btn.bind(on_release=lambda *_: self.on_regen_uuid(self))
        self.regen_btn.opacity = 0
        self.regen_btn.disabled = True
        bottom_row.add_widget(self.regen_btn)
        self.add_widget(bottom_row)

    def _warnings_text(self):
        if not self.pack["warnings"]:
            return "لا توجد ملاحظات"
        return " | ".join(self.pack["warnings"])

    def mark_duplicate(self, is_dup: bool):
        self.regen_btn.opacity = 1 if is_dup else 0
        self.regen_btn.disabled = not is_dup
        if is_dup:
            self.warn_label.text = ar("⚠ UUID مكرر مع حزمة ثانية")
            self.warn_label.color = THEME["danger"]
        else:
            self.warn_label.text = ar(self._warnings_text())
            self.warn_label.color = THEME["warn"]

    def _pick_icon(self, *args):
        if not filechooser:
            return
        filechooser.open_file(on_selection=self._icon_selected,
                               filters=[["Images", "*.png", "*.jpg", "*.jpeg"]])

    def _icon_selected(self, selection):
        if selection:
            cache_dir = get_app_private_dir() / "icon_cache"
            real_path = resolve_selection_to_path(selection[0], cache_dir)
            self.icon_widget.source = real_path
            self.icon_widget.reload()
            self.on_icon_change(self.pack, real_path)

    def get_edits(self):
        return {"name": self.name_input.text, "description": self.desc_input.text}


class MergeTab(BoxLayout):
    def __init__(self, app_ref, **kwargs):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kwargs)
        self.app_ref = app_ref
        self.all_packs = []
        self.pack_rows = {}
        self.pending_icon_edits = {}
        self.tmp_workdir = Path(tempfile.mkdtemp(prefix="addonmerger_"))

        top_bar = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(6))
        pick_btn = styled_button("📂 اختر ملفات / حزم", size_hint_y=None, height=dp(56))
        pick_btn.bind(on_release=self.pick_files)
        top_bar.add_widget(pick_btn)
        self.add_widget(top_bar)

        search_bar = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))
        self.search_input = TextInput(hint_text=ar("بحث بالاسم..."), multiline=False,
                                       font_name=ARABIC_FONT, halign="right",
                                       background_color=THEME["panel_light"], foreground_color=THEME["text"])
        self.search_input.bind(text=self._on_search)
        select_all_btn = styled_button("تحديد الكل", size_hint=(None, None), size=(dp(96), dp(40)),
                                        font_size=dp(12))
        select_all_btn.bind(on_release=lambda *_: self._set_all(True))
        select_none_btn = styled_button("إلغاء الكل", size_hint=(None, None), size=(dp(96), dp(40)),
                                         font_size=dp(12), background_color=THEME["panel_light"])
        select_none_btn.bind(on_release=lambda *_: self._set_all(False))
        search_bar.add_widget(self.search_input)
        search_bar.add_widget(select_all_btn)
        search_bar.add_widget(select_none_btn)
        self.add_widget(search_bar)

        self.status_label = styled_label("ما تم اختيار ملفات بعد", size_hint_y=None, height=dp(30),
                                          color=THEME["muted"])
        self.add_widget(self.status_label)

        self.scroll = ScrollView()
        self.pack_list = GridLayout(cols=1, size_hint_y=None, spacing=dp(8))
        self.pack_list.bind(minimum_height=self.pack_list.setter("height"))
        self.scroll.add_widget(self.pack_list)
        self.add_widget(self.scroll)

        self.progress = ProgressBar(max=100, value=0, size_hint_y=None, height=dp(6))
        self.add_widget(self.progress)

        bottom_bar = BoxLayout(size_hint_y=None, height=dp(64), spacing=dp(8))
        self.output_name_input = TextInput(text="merged_addon", multiline=False, font_name=ARABIC_FONT,
                                            halign="right", hint_text=ar("اسم الملف الناتج"),
                                            background_color=THEME["panel_light"], foreground_color=THEME["text"])
        bottom_bar.add_widget(self.output_name_input)
        merge_btn = styled_button("🔗 دمج", size_hint=(None, None), size=(dp(110), dp(56)),
                                   background_color=THEME["success"])
        merge_btn.bind(on_release=self.do_merge)
        bottom_bar.add_widget(merge_btn)
        self.add_widget(bottom_bar)

    def pick_files(self, *args):
        if not filechooser:
            self.status_label.text = ar("خطأ: أداة اختيار الملفات غير متوفرة")
            return
        filechooser.open_file(on_selection=self.files_selected, multiple=True,
                               filters=[["Addon files", "*.mcaddon", "*.mcpack", "*.zip"]])

    def files_selected(self, selection):
        if not selection:
            return
        self.status_label.text = ar("جارٍ فك وتحليل الملفات...")
        Clock.schedule_once(lambda dt: self._process_files(selection), 0.1)

    def _process_files(self, selected_paths):
        self.pack_list.clear_widgets()
        self.pack_rows = {}
        self.all_packs = []

        extract_root = self.tmp_workdir / "extracted"
        if extract_root.exists():
            shutil.rmtree(extract_root)
        extract_root.mkdir(parents=True)

        input_cache_dir = get_app_private_dir() / "input_cache"

        any_failed = False
        for raw_selection in selected_paths:
            real_path = resolve_selection_to_path(raw_selection, input_cache_dir)
            src = Path(real_path)
            if not src.exists():
                any_failed = True
                continue
            dest = extract_root / src.stem
            dest.mkdir(parents=True, exist_ok=True)
            if pm.extract_archive(src, dest):
                self.all_packs.extend(pm.find_packs(dest))
            else:
                any_failed = True

        seen = set()
        unique_packs = []
        for p in self.all_packs:
            if p["uuid"] in seen:
                continue
            seen.add(p["uuid"])
            unique_packs.append(p)
        self.all_packs = unique_packs

        for pack in self.all_packs:
            row = PackRow(pack, on_icon_change=self._icon_changed,
                           on_toggle=self._pack_toggled, on_regen_uuid=self._regen_uuid)
            self.pack_rows[pack["uuid"]] = row
            self.pack_list.add_widget(row)

        self._refresh_duplicates()

        if not self.all_packs:
            msg = "ما لقيت أي حزمة صالحة بالملفات المختارة" if not any_failed else \
                  "تعذرت قراءة بعض الملفات، جرب تختارها مرة ثانية"
            self.status_label.text = ar(msg)
        else:
            extra = " (بعض الملفات ما انقرت)" if any_failed else ""
            self.status_label.text = ar(f"تم العثور على {len(self.all_packs)} حزمة{extra}")

    def _icon_changed(self, pack, new_path):
        self.pending_icon_edits[pack["uuid"]] = new_path

    def _pack_toggled(self, pack, active):
        pack["included"] = active

    def _regen_uuid(self, row: PackRow):
        old_uuid = row.pack["uuid"]
        if pm.regenerate_uuid(row.pack):
            self.pack_rows.pop(old_uuid, None)
            self.pack_rows[row.pack["uuid"]] = row
            self._refresh_duplicates()

    def _refresh_duplicates(self):
        dupes = pm.find_duplicate_uuids(self.all_packs)
        for uid, row in self.pack_rows.items():
            row.mark_duplicate(uid in dupes)

    def _on_search(self, instance, value):
        value = value.strip().lower()
        for pack in self.all_packs:
            row = self.pack_rows.get(pack["uuid"])
            if not row:
                continue
            match = value in pack["name"].lower() or not value
            row.height = dp(150) if match else dp(0)
            row.opacity = 1 if match else 0

    def _set_all(self, state: bool):
        for row in self.pack_rows.values():
            row.checkbox.active = state

    def do_merge(self, *args):
        if not self.all_packs:
            self.status_label.text = ar("اختر ملفات أول")
            return

        for pack in self.all_packs:
            row = self.pack_rows.get(pack["uuid"])
            if not row:
                continue
            edits = row.get_edits()
            new_icon = self.pending_icon_edits.get(pack["uuid"])
            pm.apply_pack_edits(pack, new_name=edits["name"], new_description=edits["description"],
                                 new_icon_path=new_icon)

        out_name = self.output_name_input.text.strip() or "merged_addon"
        if not out_name.endswith(".mcaddon"):
            out_name += ".mcaddon"

        local_output_dir = get_downloads_cache_name()
        output_path = local_output_dir / out_name

        included_count = len([p for p in self.all_packs if p.get("included", True)])
        self.progress.max = max(included_count, 1)
        self.progress.value = 0

        def progress_cb(current, total):
            self.progress.value = current
            self.progress.max = total

        pm.merge_to_mcaddon(self.all_packs, output_path, progress_cb=progress_cb)

        uploaded = save_to_downloads(output_path)

        if uploaded:
            self.status_label.text = ar(f"تم! الملف بمجلد التنزيلات: {out_name}")
        else:
            self.status_label.text = ar(f"تم إنشاء الملف محلياً: {output_path}")

        self._add_history(output_path, out_name, included_count, uploaded)
        self._show_done_popup(out_name, str(output_path), uploaded)

    def _add_history(self, output_path: Path, out_name: str, pack_count: int, uploaded: bool):
        entries = load_history()
        entries.insert(0, {
            "name": out_name,
            "path": str(output_path),
            "packs": pack_count,
            "uploaded": uploaded,
            "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })
        save_history(entries[:50])
        self.app_ref.refresh_history_tab()

    def _show_done_popup(self, out_name, path, uploaded):
        content = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))
        msg = f"تم إنشاء: {out_name}\n"
        msg += "انحفظ بمجلد التنزيلات ✓" if uploaded else "انحفظ بمساحة التطبيق الخاصة (اضغط مشاركة عشان تحفظه)"
        content.add_widget(styled_label(msg, halign="center"))
        btn_row = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        share_btn = styled_button("مشاركة")
        close_btn = styled_button("تمام", background_color=THEME["panel_light"])
        btn_row.add_widget(share_btn)
        btn_row.add_widget(close_btn)
        content.add_widget(btn_row)
        popup = Popup(title=ar("نجح الدمج"), content=content, size_hint=(0.88, 0.42),
                       title_align="center")
        close_btn.bind(on_release=popup.dismiss)

        def do_share(*_):
            if share:
                try:
                    share.share(filepath=path)
                except Exception as e:
                    print(f"تعذرت المشاركة: {e}")
            popup.dismiss()

        share_btn.bind(on_release=do_share)
        popup.open()


class HistoryTab(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=dp(6), **kwargs)
        self.scroll = ScrollView()
        self.list_box = GridLayout(cols=1, size_hint_y=None, spacing=dp(8), padding=dp(6))
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        self.scroll.add_widget(self.list_box)
        self.add_widget(self.scroll)
        self.refresh()

    def refresh(self):
        self.list_box.clear_widgets()
        entries = load_history()
        if not entries:
            self.list_box.add_widget(styled_label("لا يوجد سجل دمج بعد", size_hint_y=None, height=dp(40),
                                                    color=THEME["muted"]))
            return
        for e in entries:
            card = RoundedCard(orientation="horizontal", size_hint_y=None, height=dp(64),
                                spacing=dp(6), padding=dp(8), bg_color=THEME["panel"])
            status = "☁️ محفوظ" if e.get("uploaded") else "📱 محلي"
            card.add_widget(styled_label(f"{e['name']}\n{e['date']} — {e['packs']} حزمة — {status}",
                                          font_size=dp(12)))
            share_btn = styled_button("مشاركة", size_hint=(None, None), size=(dp(84), dp(48)),
                                       font_size=dp(12))

            def make_share(path):
                def _share(*_):
                    if share:
                        try:
                            share.share(filepath=path)
                        except Exception as ex:
                            print(f"تعذرت المشاركة: {ex}")
                return _share

            share_btn.bind(on_release=make_share(e["path"]))
            card.add_widget(share_btn)
            self.list_box.add_widget(card)


class SettingsTab(BoxLayout):
    def __init__(self, app_ref, **kwargs):
        super().__init__(orientation="vertical", padding=dp(16), spacing=dp(14), **kwargs)
        self.add_widget(styled_label("حول التطبيق", font_size=dp(18), size_hint_y=None, height=dp(36),
                                      color=THEME["accent"]))
        self.add_widget(styled_label(
            "يدمج ملفات mcaddon/mcpack في ملف واحد، مع تعديل اسم ووصف وأيقونة كل حزمة، "
            "وحل تعارض UUID تلقائياً.",
            size_hint_y=None, height=dp(80), font_size=dp(13), color=THEME["muted"]))
        self.add_widget(styled_label(
            "الملفات تتحفظ بمجلد التنزيلات مباشرة. الأيقونات تتحول تلقائياً لمقاس 128×128 "
            "المطلوب من ماينكرافت.",
            size_hint_y=None, height=dp(70), font_size=dp(12), color=THEME["muted"]))


class AddonMergerApp(App):
    def build(self):
        self.title = "Addon Merger"
        Window.clearcolor = THEME["bg"]

        if ANDROID:
            try:
                request_permissions([Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE])
            except Exception:
                pass

        self.tabs = TabbedPanel(do_default_tab=False, tab_width=dp(120))

        merge_item = TabbedPanelItem(text=ar("دمج"))
        if ARABIC_FONT:
            merge_item.font_name = ARABIC_FONT
        self.merge_tab = MergeTab(self)
        merge_item.add_widget(self.merge_tab)
        self.tabs.add_widget(merge_item)

        history_item = TabbedPanelItem(text=ar("السجل"))
        if ARABIC_FONT:
            history_item.font_name = ARABIC_FONT
        self.history_tab = HistoryTab()
        history_item.add_widget(self.history_tab)
        self.tabs.add_widget(history_item)

        settings_item = TabbedPanelItem(text=ar("حول"))
        if ARABIC_FONT:
            settings_item.font_name = ARABIC_FONT
        self.settings_tab = SettingsTab(self)
        settings_item.add_widget(self.settings_tab)
        self.tabs.add_widget(settings_item)

        return self.tabs

    def refresh_history_tab(self):
        self.history_tab.refresh()


if __name__ == "__main__":
    AddonMergerApp().run()
