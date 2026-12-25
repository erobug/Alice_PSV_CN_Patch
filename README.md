# Alice PSV 汉化补丁生成器（独立项目）

对应游戏：**新装版ハートの国のアリス ～Wonderful Wonder World～（PCSG00614）**。  
本项目由通用 `QuinRose_PSV_Pretrans_Patcher` 的构建引擎裁剪而来；**只保留 Alice**，不再使用 profile 选择器，也不再混入其他 QuinRose 游戏配置。

## 当前状态

- 文本：第二轮风格润色已合并到最终 DB；构建校验 `layout ok=88809 failures=0`、`verify: True`。
- 图片：`TGA_EVENT_SELECT` 的 23 张日文图片按已验收的 Round 1 标准程序化重绘（圆体、内框清理、固定字号、颜色匹配原图）；英文 `sel05`–`sel12` 保持原样。
- 图片：系统菜单、共通界面、标题 caution、地图提示、eff_text、eye_eve 等全部从原版 TGA + 字体 + 程序化无字底板现场生成；exe 不内嵌任何图片文件。
- 图片字体当前推荐：`img_map`/`img_sysmenu`/`img_common_rest` = 方正兰亭圆_GBK_中粗，`img_sel` = 方正粗圆_GBK，`img_eve` = 方正兰亭圆_GBK_粗，`img_notice` = SourceHanSansSC-Bold，`img_common` = 方正锐正圆 简 Bold，`img_eff` = 汉仪润圆-75W，`img_map_prompt` = 方正准圆_GBK。
- 强制开场声明：任何 UI 改动（TGA 资产包或 CSV 系统菜单描述）都会要求 `TGA_SCREEN_TITLE/caution` 自定义声明存在且哈希匹配；`patch-manifest.json` 记录 `opening_notice`，`verify_patch` 复核，缺失/哈希不符直接失败。
- 文本字体当前推荐：思源黑体 SC Regular（a/c/d），强调/系统用 SourceHanSansSC-Bold（b/dbg/sys）。
- 一键还原包含 **KS/GOF/TGA/CSV** 八类资源。

## 项目结构

- `alice_psv_patcher.py`：GUI/CLI 主程序（固定 Alice，无 profile 选项）
- `engine/`：文本排版、GOF、QPK、TGA 图片渲染/打包、校验引擎
- `nameplates.csv`：**外置姓名牌 CSV**（`日文名,中文译名,备注`），主程序/姓名牌管理器直接读写；不在 exe 内嵌
- `font_config.json`：**本机字体路径配置，已加入 .gitignore，不随仓库公开**；首次使用请通过 GUI 字体选择器生成/修改
- `LICENSE_ncrsl_1_0_chs.md` / `LICENSE_ncrsl_1_0_english.md`：项目许可证（NCRSL 1.0，中文正式文本 / English translation）
- `engine/tga_render/`：图片渲染脚本与译文 CSV（只含代码/数据，不含图片）；`tga_extra.py` 在临时目录解包原版 TGA、重建无字底板并执行这些脚本。
- `nameplate_manager.py`：外置 CSV 姓名牌管理器（不依赖预翻译 DB）
- `dist/AlicePSVPatcher.exe`：独立分发版（GUI/CLI）
- `docs/`：使用说明；历史文档在 `archive/legacy_20261224/`

## 使用（GUI）

1. 双击 `AlicePSVPatcher.exe`。
2. 填写原版日版 PSV 目录（`ux0/app/PCSG00614`）、预翻译 sqlite、输出目录。
3. 确认外置姓名牌 CSV（默认 exe 同目录 `nameplates.csv`）；可点“管理姓名牌…”编辑。
4. 需要时点“字体选择…”；预设 **“Alice 当前推荐”** 即当前补丁实际使用的文本/图片字体。
5. 点“开始生成”；可选生成后安装（自动备份原版 KS/GOF/TGA/CSV）。
6. 需要回退时点“还原日版…”（恢复 KS/GOF/TGA/CSV）。

## 使用（CLI）

```bat
AlicePSVPatcher.exe ^
  --psv "<ux0/app/PCSG00614>" ^
  --pretrans "<translation.sqlite>" ^
  --name-csv "<nameplates.csv>" ^
  --font-config "<font_config.json>" ^
  --out "<out>" ^
  --install
```

其他：

```bat
:: 仅管理姓名牌 CSV
AlicePSVPatcher.exe --psv "<PSV>" --name-csv "<nameplates.csv>" --manage-names

:: 还原原版 KS/GOF/TGA/CSV
AlicePSVPatcher.exe --psv "<PSV>" --restore-originals --backup-dir "<backup_original>"

:: 文本 CSV 编辑/回填
AlicePSVPatcher.exe --pretrans "<db.sqlite>" --export-db-csv "<translations.csv>"
AlicePSVPatcher.exe --pretrans "<db.sqlite>" --import-db-csv "<translations.csv>" --out "<edited.sqlite>"
```

## 姓名牌 CSV 模式

- 姓名牌不再由 profile/JSON 管理；全部姓名由外置 `nameplates.csv` 提供。
- `日文名` 列对应游戏脚本中的 `name` 属性；`中文译名` 为空时保留日文。
- 管理器可以扫描 PSV 统计出现次数、编辑译文、保存/另存为 CSV；不需要预翻译 sqlite。
- 构建时若 CSV 缺少姓名，会报告名单数量；建议全量维护 41 个姓名（3 个开发测试脚本乱码占位名已从姓名牌 CSV 移除）。

## 字体选择

GUI 的字体选择器已扩展为 8 组：

- 文本：`a`/`b`/`c`/`d`/`dbg`/`sys`
- 图片：`img_map`（地图按钮）、`img_sel`（选项卡/地点卡）

“Alice 当前推荐”预设：

- `a/c/d`：`SourceHanSansSC-Regular.otf`
- `b/dbg/sys`：`SourceHanSansSC-Bold.otf`
- `img_map`：`方正兰亭圆_GBK_中粗.ttf`
- `img_sel`：`方正粗圆_GBK.OTF`

字体文件由用户本机提供；程序不内置字体。

`font_config.json` 保存本机字体绝对路径（如字体库路径），**不会提交到 Git**；可用 GUI 生成。代码只保留推荐字体文件名，不包含本机路径。

## 图片流水线

- 构建时从原版游戏 `TGA.QPI/QPK` 读取 `TGA_EVENT_SELECT` 的 23 张日文图片，现场用 Pillow 程序化清除旧字、修复背景并绘制中文，再回填 `TGA.QPI/QPK`。
- 不调用任何图片生成模型；不预置中文 TGA 图片资源。
- `sel05`–`sel12` 英文角色名、`sel_kidoku`、所有 `*_mask` 保持原字节。
- 输出目录下的 `tga_preview/` 可用于检查生成图片；`reports/tga-report.json` 记录哈希与验证结果。

## 构建分发版

运行项目根目录的 `build_exe.cmd`（等价于 PyInstaller onefile 构建），会生成 `dist/AlicePSVPatcher.exe` 并复制 `nameplates.csv`、`font_config.json`。分发时这两个文件必须与 exe 同目录；它们属于外置数据，不在 exe 内。

## 本地辅助脚本（不随仓库/分发）

TGA 资源解包工具作为本地单独脚本保留在本地工程中，已加入 `.gitignore`，不提交到仓库，也不打包进 exe。构建图片所需的 HKT 名称表读取已抽到 `engine/hkt_names.py`。

## 许可证

本项目代码、构建脚本、文档及随附的译文/姓名牌 CSV 采用 **非商业互惠源码许可证（NCRSL）1.0**：

- 中文正式文本：[LICENSE_ncrsl_1_0_chs.md](LICENSE_ncrsl_1_0_chs.md)
- English translation: [LICENSE_ncrsl_1_0_english.md](LICENSE_ncrsl_1_0_english.md)
- 两个语言版本不一致时，以中文正式文本为准。

NCRSL 1.0 是**源码可见许可证（Source-Available License）**，不是 OSI 开源许可证：

- 仅允许非商业使用、复制、修改和分发。
- 分发时必须提供完整对应源码与许可证副本，并在分发内容中保留本许可证文本。
- 修改版本和衍生作品必须继续按 NCRSL 1.0 许可。
- 商业使用必须事先取得版权持有人另行签署的书面商业许可。
- 游戏素材、第三方依赖与字体分别受其自身许可证约束。

## 限制

- 测试基于本机原版资源 + 当前预翻译 DB；未在干净 Vita3K 全新安装环境重复验证。
- 图片重绘依赖字体和 Pillow 版本；不同 Pillow 版本可能有极小抗锯齿差异，文字内容与版式规则一致。
- 本项目不包含游戏本体、预翻译 DB、已翻译补丁 DATA；这些请用户自行提供/备份。
