#!/data/data/com.termux/files/usr/bin/bash
#
# build_apk_termux.sh
# يبني ملف APK من مشروع Addon Merger داخل Termux بأمر واحد.
# يستخدم proot-distro (Ubuntu) لأن buildozer يحتاج بيئة كاملة (NDK/SDK)
# ما تشتغل مباشرة على بيئة Termux (bionic libc).
#
# طريقة التشغيل:
#   1) ثبّت Termux (من F-Droid يفضل، مو من متجر بلاي لأنه قديم هناك)
#   2) داخل Termux: termux-setup-storage
#   3) انقل مجلد AddonMerger كامل لداخل Termux (مثلاً بمجلد ~/AddonMerger)
#   4) cd ~/AddonMerger && bash build_apk_termux.sh
#
# السكربت يحاول يحل أشهر الأخطاء تلقائياً (تراخيص، تحديثات ناقصة، محاولات فاشلة أول مرة).

set -uo pipefail

PROJECT_DIR="$(pwd)"
LOG_FILE="$PROJECT_DIR/build_log.txt"
MAX_RETRIES=3

log() {
    echo -e "$1" | tee -a "$LOG_FILE"
}

fail_and_exit() {
    log "\n[X] فشل البناء: $1"
    log "راجع build_log.txt لتفاصيل الخطأ الكامل (ما يتحذف عند الفشل عشان تقدر تشخّصه)."
    exit 1
}

log "==================================================="
log "  Addon Merger - بناء APK من الصفر (نظافة كاملة بعدها)"
log "==================================================="
: > "$LOG_FILE"

# ---------- 0. تنظيف أي بقايا بناء سابق عشان نبدأ من الصفر فعلياً ----------
log "[*] حذف أي بقايا بناء سابقة (.buildozer, bin/)..."
rm -rf "$PROJECT_DIR/.buildozer" "$PROJECT_DIR/bin" 2>/dev/null || true

# ---------- 1. تحقق أننا داخل Termux ----------
if [ -z "${PREFIX:-}" ] || [[ "$PREFIX" != *"com.termux"* ]]; then
    fail_and_exit "لازم تشغل هذا السكربت من داخل تطبيق Termux."
fi

# ---------- 2. صلاحية التخزين ----------
if [ ! -d "$HOME/storage" ]; then
    log "[*] إعداد صلاحية التخزين (بيطلب منك موافقة على الشاشة)..."
    termux-setup-storage
    sleep 2
fi

# ---------- 3. تحديث حزم Termux ----------
log "[*] تحديث حزم Termux..."
for attempt in $(seq 1 $MAX_RETRIES); do
    if pkg update -y >> "$LOG_FILE" 2>&1 && pkg upgrade -y >> "$LOG_FILE" 2>&1; then
        break
    fi
    log "  [!] محاولة $attempt فشلت، إعادة المحاولة..."
    [ "$attempt" -eq "$MAX_RETRIES" ] && fail_and_exit "تعذر تحديث حزم Termux (تحقق من الإنترنت)"
done

# ---------- 4. تثبيت proot-distro و git ----------
log "[*] تثبيت proot-distro..."
pkg install -y proot-distro git wget >> "$LOG_FILE" 2>&1 \
    || fail_and_exit "تعذر تثبيت proot-distro"

# ---------- 5. تثبيت Ubuntu داخل proot (إذا مو مثبتة فعلياً) ----------
if proot-distro list 2>&1 | grep -q "ubuntu"; then
    log "[✓] Ubuntu مثبتة مسبقاً، تخطي هذي الخطوة"
else
    log "[*] تثبيت Ubuntu داخل proot-distro (أول مرة بس، ياخذ وقت)..."
    proot-distro install ubuntu >> "$LOG_FILE" 2>&1 \
        || fail_and_exit "تعذر تثبيت Ubuntu عبر proot-distro"
fi

# ---------- 6. سكربت الإعداد والبناء داخل Ubuntu ----------
INNER_SCRIPT="/root/inner_build.sh"

cat > "$PROJECT_DIR/inner_build.sh" << 'INNER_EOF'
#!/bin/bash
set -uo pipefail
cd /root/project || exit 1

echo "[*] تحديث حزم Ubuntu..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y && apt-get upgrade -y

echo "[*] تثبيت الأدوات المطلوبة..."
apt-get install -y \
    git zip unzip openjdk-17-jdk python3 python3-pip python3-venv \
    autoconf libtool pkg-config zlib1g-dev libncurses5-dev libncursesw5-dev \
    cmake libffi-dev libssl-dev build-essential libltdl-dev \
    || { echo "[X] فشل تثبيت حزم النظام"; exit 1; }

echo "[*] ضبط JAVA_HOME..."
JAVA_PATH=$(dirname $(dirname $(readlink -f $(which javac))))
export JAVA_HOME="$JAVA_PATH"
echo "export JAVA_HOME=$JAVA_PATH" >> /root/.bashrc

# إصلاح مشكلة "dubious ownership" اللي تخلي أوامر git تفشل داخل بيئة proot
git config --global --add safe.directory '*'
echo "export GIT_CONFIG_NOSYSTEM=0" >> /root/.bashrc

# على Ubuntu الحديثة pip يرفض التثبيت العام (PEP 668)، هذا يفعّله لكل استدعاءات pip
# اللي بيسويها buildozer داخلياً أيضاً (مو بس هذا السكربت)
export PIP_BREAK_SYSTEM_PACKAGES=1
echo "export PIP_BREAK_SYSTEM_PACKAGES=1" >> /root/.bashrc

echo "[*] تثبيت buildozer و cython..."
pip3 install --upgrade pip --break-system-packages
pip3 install --upgrade buildozer "cython<3.0" --break-system-packages \
    || { echo "[X] فشل تثبيت buildozer/cython"; exit 1; }

echo "[*] تنظيف كامل لأي SDK/build-tools قديمة (مخزنة عالمياً بـ /root/.buildozer)..."
rm -rf /root/.buildozer

echo "[*] بدء بناء APK (أول مرة قد ياخذ 20-40 دقيقة)..."
for i in 1 2 3; do
    echo "  محاولة البناء رقم $i..."
    yes | buildozer android debug 2>&1
    if [ -f bin/*.apk ] || ls bin/*.apk >/dev/null 2>&1; then
        echo "[✓] نجح البناء بالمحاولة $i"
        exit 0
    fi
    echo "  [!] المحاولة $i فشلت، حذف كامل لكل شي وإعادة من الصفر (عشان أي ملف تالف من تحميل منقطع ما يتكرر)..."
    rm -rf /root/.buildozer
    rm -rf /root/project/.buildozer
done

echo "[X] فشل البناء بعد 3 محاولات"
exit 1
INNER_EOF

chmod +x "$PROJECT_DIR/inner_build.sh"

# ---------- 7. تشغيل البناء داخل Ubuntu مع ربط مجلد المشروع ----------
log "[*] بدء البناء داخل بيئة Ubuntu (قد يأخذ وقت طويل أول مرة، لا تقفل Termux)..."
proot-distro login ubuntu --bind "$PROJECT_DIR:/root/project" -- \
    bash /root/project/inner_build.sh 2>&1 | tee -a "$LOG_FILE"

# ---------- 8. نقل الملف الناتج لمجلد Downloads ----------
APK_FILE=$(find "$PROJECT_DIR/bin" -name "*.apk" | head -n 1)
if [ -z "$APK_FILE" ]; then
    fail_and_exit "البناء انتهى لكن ما لقيت ملف APK بمجلد bin/"
fi

DEST_DIR="$HOME/storage/shared/Download"
mkdir -p "$DEST_DIR"
cp "$APK_FILE" "$DEST_DIR/AddonMerger.apk"

log "\n==================================================="
log "[✓] تم بناء التطبيق بنجاح!"
log "الملف موجود في: Download/AddonMerger.apk"
log "افتحه من تطبيق الملفات وثبّته (فعّل \"مصادر غير معروفة\" أول مرة)"
log "==================================================="

# ---------- 9. تنظيف شامل: حذف كل شي سواه السكربت ما عدا ملف الـ APK النهائي ----------
log "[*] تنظيف شامل: حذف بيئة Ubuntu وملفات البناء المؤقتة (يفرّغ مساحة كبيرة)..."

# حذف حاوية Ubuntu كاملة (proot-distro) لأنها ما نحتاجها بعد ما خلص البناء
proot-distro remove ubuntu >> "$LOG_FILE" 2>&1 || true

# حذف ملفات ومجلدات البناء المؤقتة داخل مجلد المشروع
rm -rf "$PROJECT_DIR/.buildozer"
rm -rf "$PROJECT_DIR/bin"
rm -f "$PROJECT_DIR/inner_build.sh"
rm -f "$LOG_FILE"

echo "==================================================="
echo "[✓] تم! ما تبقى إلا الملف النهائي:"
echo "    Download/AddonMerger.apk"
echo "==================================================="

# ---------- 10. حذف السكربت نفسه ----------
SELF_PATH="$(readlink -f "$0")"
rm -f "$SELF_PATH"
exit 0
