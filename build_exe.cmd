@echo off
setlocal
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --console --name AlicePSVPatcher --distpath dist --workpath build/pyinstaller --specpath . --paths engine --add-data "profiles/alice.json;profiles" --add-data "engine/tga_render;tga_render" --hidden-import ce_akb --hidden-import ce_gof --hidden-import ce_layout --hidden-import ce_matching --hidden-import ce_native --hidden-import ce_pretrans --hidden-import ce_transport --hidden-import db_csv --hidden-import scene_csv --hidden-import font_picker --hidden-import nameplate_csv --hidden-import nameplate_miner --hidden-import nameplate_manager --hidden-import verify_patch --hidden-import qpk --hidden-import qpk_codec --hidden-import hkt_names --hidden-import tga_select --hidden-import tga_extra --hidden-import tga_notice --hidden-import tga_map_prompt --hidden-import cv2 --hidden-import xp3_read alice_psv_patcher.py
if errorlevel 1 exit /b 1
if exist nameplates.csv copy /Y nameplates.csv dist\ >nul
if exist font_config.json copy /Y font_config.json dist\ >nul
if exist README.md copy /Y README.md dist\ >nul
if exist NOTICE.md copy /Y NOTICE.md dist\ >nul
if exist LICENSE_ncrsl_1_0_chs.md copy /Y LICENSE_ncrsl_1_0_chs.md dist\ >nul
if exist LICENSE_ncrsl_1_0_english.md copy /Y LICENSE_ncrsl_1_0_english.md dist\ >nul
if exist 使用说明.txt copy /Y 使用说明.txt dist\ >nul
echo Build complete: dist\AlicePSVPatcher.exe
