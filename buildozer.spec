[app]
title = Addon Merger
package.name = addonmerger
package.domain = com.eldoria

source.dir = app
source.include_exts = py,png,jpg,ttf,kv,atlas

version = 3.0

requirements = python3,kivy,plyer,pillow,arabic_reshaper,python-bidi,androidstorage4kivy

orientation = portrait
fullscreen = 0

android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE

# minapi 24 = يشتغل من أندرويد 7 وطالع (يغطي 12 إلى 16+ بمرتاحية)
# target/compile على أحدث API متوفر وقت البناء عشان يوافق متطلبات المتاجر ويدعم 16
android.api = 34
android.minapi = 24
android.ndk = 25b
android.build_tools_version = 34.0.0
android.archs = arm64-v8a,armeabi-v7a

# احتياط: يقبل تراخيص NDK/SDK تلقائي أثناء أول تثبيت
android.accept_sdk_license = True

icon.filename = %(source.dir)s/icon.png

[buildozer]
log_level = 2
warn_on_root = 1
