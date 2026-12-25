# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['alice_psv_patcher.py'],
    pathex=['engine'],
    binaries=[],
    datas=[('profiles/alice.json', 'profiles'), ('engine/tga_render', 'tga_render')],
    hiddenimports=['ce_akb', 'ce_gof', 'ce_layout', 'ce_matching', 'ce_native', 'ce_pretrans', 'ce_transport', 'db_csv', 'scene_csv', 'font_picker', 'nameplate_csv', 'nameplate_miner', 'nameplate_manager', 'verify_patch', 'qpk', 'qpk_codec', 'hkt_names', 'tga_select', 'tga_extra', 'tga_notice', 'tga_map_prompt', 'cv2', 'xp3_read'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='AlicePSVPatcher',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
