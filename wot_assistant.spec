# -*- mode: python ; coding: utf-8 -*-
import os, sys, glob

root = os.path.dirname(os.path.abspath(SPECPATH))

def _rp(rel):
    return os.path.join(root, rel)

runtime_jsons = []
_exclude_spec = {
    "opencode.json", "magic-context.jsonc",
    "_fill_progress.json",
    ".client_update_manifest.json", ".icon_extract_manifest.json",
    ".tank_extract_manifest.json",
    "tomato_build_cache.json", "tomato_consumables_json.json",
    "tomato_debug.json", "tomato_full_debug.json",
    "tomato_next_data.json", "tomato_result.json",
    "ukrainian_map_names.json",
    "vehicle_slots_test.json", "vehicle_slots_v2.json",
}

for fn in os.listdir(root):
    if fn.endswith(".json") and os.path.isfile(os.path.join(root, fn)):
        if fn not in _exclude_spec:
            runtime_jsons.append(fn)

runtime_jsons.append("VERSION")

datas = []

for f in runtime_jsons:
    path = _rp(f)
    if os.path.exists(path):
        datas.append((path, "."))

for f in ["xvmsymbol.ttf", "fontawesome-webfont.ttf"]:
    path = _rp(f)
    if os.path.exists(path):
        datas.append((path, "."))

for f in ["artefacts_en.mo", "crew_perks_en.mo", "item_types_en.mo"]:
    path = _rp(f)
    if os.path.exists(path):
        datas.append((path, "."))

logo = _rp("logo.png")
if os.path.exists(logo):
    datas.append((logo, "."))

em_dir = _rp("extracted_maps")
if os.path.exists(em_dir):
    for f in os.listdir(em_dir):
        fpath = os.path.join(em_dir, f)
        if os.path.isfile(fpath) and f not in ("ukrainian_map_names_cache.json", ".map_extract_manifest.json"):
            datas.append((fpath, "extracted_maps"))

ei_dir = _rp("extracted_icons")
if os.path.exists(ei_dir):
    for sub in os.listdir(ei_dir):
        spath = os.path.join(ei_dir, sub)
        if os.path.isdir(spath):
            for root2, dirs2, files2 in os.walk(spath):
                for f in files2:
                    src = os.path.join(root2, f)
                    rel = os.path.relpath(src, ei_dir)
                    datas.append((src, os.path.join("extracted_icons", os.path.dirname(rel))))

wu_dir = _rp("web_ui")
if os.path.exists(wu_dir):
    for root2, dirs2, files2 in os.walk(wu_dir):
        dirs2[:] = [d for d in dirs2 if d != "spike"]
        for f in files2:
            src = os.path.join(root2, f)
            rel = os.path.relpath(src, wu_dir)
            datas.append((src, os.path.join("web_ui", os.path.dirname(rel))))


ed_pp = _rp(os.path.join("extracted_data", "common", "post_progression"))
if os.path.exists(ed_pp):
    for root2, dirs2, files2 in os.walk(ed_pp):
        for f in files2:
            src = os.path.join(root2, f)
            rel = os.path.relpath(src, _rp("extracted_data"))
            datas.append((src, os.path.join("extracted_data", os.path.dirname(rel))))


hiddenimports = [
    "keyboard",
    "PIL._tkinter_finder",
    "deep_translator",
]

# ===========================================================================
a = Analysis(
    ["main.py"],
    pathex=[root],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SM WoT Assistant",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # SPEC = повний шлях до spec-файлу (PyInstaller build_main.py:1187), SPECPATH =
    # його папка — os.path.dirname(SPECPATH) дав батьківську папку репо, тому
    # icon.ico ніколи не знаходився і EXE збирався з дефолтною іконкою Python
    # (19.12.2026). `root` лишається як є НАВМИСНО: його datas зараз вказують на
    # батьківську папку і мертві; пробудження б включило deprecated maps/ у бандл.
    icon=os.path.join(os.path.dirname(os.path.abspath(SPEC)), "icon.ico")
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(SPEC)), "icon.ico"))
    else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="SM WoT Assistant",
)

