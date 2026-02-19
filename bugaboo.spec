# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for Bugaboo — Deepfake Detector
Build with:  pyinstaller bugaboo.spec
"""

import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

# ── Collect data files from packages that need them ──────────────────────────
datas = []
datas += collect_data_files("customtkinter")
datas += collect_data_files("tkinterdnd2")

# Include the assets folder
datas += [("assets", "assets")]

# ── Hidden imports ────────────────────────────────────────────────────────────
hiddenimports = []
hiddenimports += collect_submodules("customtkinter")
hiddenimports += collect_submodules("tkinterdnd2")
hiddenimports += collect_submodules("PIL")
hiddenimports += collect_submodules("cv2")
hiddenimports += [
    # torch & transformers
    "torch",
    "transformers",
    "transformers.models.vit",
    "transformers.models.wav2vec2",
    # LLM providers
    "openai",
    "anthropic",
    "google.generativeai",
    # document extraction
    "docx",
    "openpyxl",
    "pptx",
    "pypdf",
    "ebooklib",
    "striprtf",
    "striprtf.striprtf",
    # URL fetching
    "requests",
    "bs4",
    "yt_dlp",
    # audio
    "librosa",
    "soundfile",
    "audioread",
]

# ── Analysis ──────────────────────────────────────────────────────────────────
a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "matplotlib",
        "scipy.signal",
        "IPython",
        "notebook",
        "jupyter",
        "pytest",
        "setuptools",
        "pkg_resources",
        "_pytest",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Bugaboo",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,           # no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/flea_icon.ico",  # will fallback gracefully if not found
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Bugaboo",
)
