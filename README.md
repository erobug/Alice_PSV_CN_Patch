# Alice PSV 汉化补丁生成器

对应游戏：**《新装版ハートの国のアリス ～Wonderful Wonder World～》（PCSG00614）**

本项目由通用 `QuinRose_PSV_Pretrans_Patcher` 构建引擎裁剪并定制而来，**仅面向 Alice（PCSG00614）**，用于在本地从日版原版资源 + 预翻译数据库 + 本机字体现场生成完整中文汉化补丁，不内嵌、不分发任何游戏版权资源。

> [!IMPORTANT]
> **本仓库与生成器不提供预翻译数据库（`.sqlite`）及游戏本体**，请先自行准备原版日版 PSV 游戏目录与预翻译数据库：
> - **原版预翻译库**：可前往 [flamecho@github](https://github.com/flamecho) 获取原版预翻译数据库；
> - **润色精修预翻译库**：可前往 [otoame](https://www.otoame.top/) 获取作者经**二轮风格润色 + 一条路线精修**后的预翻译库。

---

## 核心功能

- **全量剧情与选项汉化**：自动匹配预翻译 SQLite 并执行语义软换行（优先句末/子句标点断行，保护角色名与游戏宏，零溢出），自动重建 `AKB` 脚本索引与容量表。
- **支持自定义中文主角名（Vita3K）**：在 Vita3K 模拟器的新建游戏命名界面中，**可直接自行输入中文作为主角名与姓氏**，游戏内 `[print value="firstname/familyname"]` 宏会正确按所输中文显示。
- **统一中文字体渲染（GOF）**：将游戏全 18 套位图字库统一重绘为所选中文字体，避免中日字形混排割裂，同时保留回退原字库的兼容模式（`--no-unify-fonts`）。
- **全界面与特效图程序化现场重绘（零预制图片）**：构建时仅读取原版 `TGA.QPK` 中所需条目，用纯代码（Pillow + NumPy）擦除原日文并按原版视觉风格现场绘制中文：
  - 大地图按钮与波浪渐变提示（`要移动到哪里？`）
  - 地点/事件选项卡（`TGA_EVENT_SELECT`，保留英文角色卡 `sel05`–`sel12` 与全部遮罩原字节）
  - 系统菜单、选项设置页、角色语音名（`TGA_SCREEN_SYSMENU`）
  - 共通对话框与提示弹窗（`TGA_SCREEN_COMMON`）
  - 特效字幕（`eff_text`）、结局标题（`eye_eve`）及标题开场声明（`caution`）
  - 系统设置顶部条目描述文本（`CSV.QPK`）
- **流式低内存构建与全链路校验**：采用单次流式 `TGA.QPK` 重建（峰值内存控制在 1 GB 以内），构建完成后自动独立回读校验 `KS / AKB / GOF / TGA / CSV` 全部产物。
- **外置姓名牌与文本二次编辑**：姓名牌由外置 `nameplates.csv` 管理（内置独立 GUI 管理器，无需数据库即可扫描 PSV 脚本）；同时支持翻译表 CSV 与按剧情顺序排列的场景 CSV 导出/回填。
- **一键备份与完整还原**：安装前先全量备份原版 **KS / GOF / TGA / CSV** 共 8 个文件，随时可一键还原回纯净日版。

---

## 按推荐设置渲染效果图

以下截图均在 Vita3K 模拟器中按 **“Alice 当前推荐”** 字体预设实测截取：

| 对话正文与姓名牌 | 主角姓名自定义（支持中文输入） |
| :---: | :---: |
| ![对话正文与姓名牌](docs/previews/01_dialogue.png) | ![主角姓名自定义](docs/previews/02_name_input.png) |
| **大地图按钮与波浪提示** | **系统菜单** |
| ![大地图按钮与波浪提示](docs/previews/03_map.png) | ![系统菜单](docs/previews/04_sysmenu.png) |
| **系统设置、角色语音与共通弹窗** | **特效字幕（eff_text）** |
| ![系统设置与共通弹窗](docs/previews/05_option_dialog.png) | ![特效字幕](docs/previews/06_eff_text.png) |

---

## 快速开始

### 方式一：图形界面（GUI，推荐）

1. 双击运行 `AlicePSVPatcher.exe`（或运行 `python alice_psv_patcher.py`）。
2. 依次选择：
   - **PSV 游戏目录**：原版日版 `ux0/app/PCSG00614`（或其 `DATA` 目录）；
   - **预翻译 sqlite**：自行获取的预翻译数据库；
   - **输出目录**：补丁输出与备份存放位置。
3. 确认 **姓名牌 CSV**（默认同目录 `nameplates.csv`），如需修改可点 **“管理姓名牌…”**。
4. 如需自定义字体，点 **“字体选择…”**；预设 **“Alice 当前推荐”** 即上方效果图所用配置（若本机未安装推荐商用字体，构建时会自动回退到已安装的思源黑体/系统常见中文字体）。
5. 勾选 **“生成后安装到 PSV 目录”**（会自动备份原版 8 个文件），点击 **“开始生成”** 并在日志框查看实时进度。
6. 如需回退日版，点击 **“还原日版…”** 即可恢复原版 `KS / GOF / TGA / CSV`。

### 方式二：命令行（CLI）

```bat
AlicePSVPatcher.exe ^
  --psv "<ux0/app/PCSG00614>" ^
  --pretrans "<translation.sqlite>" ^
  --name-csv "<nameplates.csv>" ^
  --font-config "<font_config.json>" ^
  --out "<out>" ^
  --install
```

常用辅助命令：

```bat
:: 打开独立姓名牌 CSV 管理器（不依赖预翻译 sqlite）
AlicePSVPatcher.exe --psv "<PSV>" --name-csv "<nameplates.csv>" --manage-names

:: 还原原版 KS / GOF / TGA / CSV
AlicePSVPatcher.exe --psv "<PSV>" --restore-originals --backup-dir "<backup_original>"

:: 导出 / 导入整库翻译 CSV（--db-out 可输出新副本，不改动原库）
AlicePSVPatcher.exe --pretrans "<db.sqlite>" --export-db-csv "<translations.csv>"
AlicePSVPatcher.exe --pretrans "<db.sqlite>" --import-db-csv "<translations.csv>" --db-out "<edited.sqlite>"

:: 按游戏场景顺序导出 / 导入场景 CSV（含说话人、语音、章节标签）
AlicePSVPatcher.exe --psv "<PSV>" --pretrans "<db.sqlite>" --export-scene-csv "<scene.csv>"
AlicePSVPatcher.exe --pretrans "<db.sqlite>" --import-scene-csv "<scene.csv>" --db-out "<edited.sqlite>"
```

---

## 字体配置

字体选择器共提供 **15 组字体**（6 组游戏正文/系统字库 + 9 组图片重绘字体）。程序**不内置任何字体文件**，全部从用户本机读取；`font_config.json` 仅保存在本地（已加入 `.gitignore`，不随仓库公开）。

| 类别 | 键名 | 用途 | “Alice 当前推荐”预设 |
|---|---|---|---|
| **正文** | `a` / `c` / `d` | 对话正文字库 | `SourceHanSansSC-Regular.otf`（思源黑体 Regular） |
| **正文** | `b` / `dbg` / `sys` | 强调 / 调试 / 系统字库 | `SourceHanSansSC-Bold.otf`（思源黑体 Bold） |
| **图片** | `img_map` / `img_sysmenu` / `img_common_rest` | 地图按钮 / 系统菜单 / 共通正文 | `方正兰亭圆_GBK_中粗.ttf` |
| **图片** | `img_sel` | 地点卡与选项卡 | `方正粗圆_GBK.OTF` |
| **图片** | `img_eve` | `eye_eve` 结局标题 | `方正兰亭圆_GBK_粗.ttf` |
| **图片** | `img_common` | 共通弹窗标题 | `方正锐正圆 简 Bold.OTF` |
| **图片** | `img_eff` | `eff_text` 特效字幕 | `汉仪润圆-75W.ttf` |
| **图片** | `img_map_prompt` | 地图波浪提示（`要移动到哪里？`） | `方正准圆_GBK.ttf` |
| **图片** | `img_notice` | 标题开场声明（`caution`） | `SourceHanSansSC-Bold.otf` |

> [!TIP]
> 若本机未安装方正/汉仪等商用字体，未配置或缺失的图片字体会自动降级回退到本机已安装的思源黑体、微软雅黑、黑体或宋体，可直接完成构建；也可在 GUI 字体选择器中自由指定自己喜欢的开源字体。

---

## 外置姓名牌与二次编辑

- 姓名牌全部由外置 `nameplates.csv`（列：`日文名,中文译名,备注`）维护，不写死在程序内。
- `中文译名` 留空时保留原日文名；默认已全量维护游戏内 41 个有效角色名（已剔除开发测试脚本中的 3 个乱码占位名）。
- 通过 GUI 的 **“导出翻译 CSV / 导出场景 CSV”** 可在 Excel 等工具中校对润色，再通过对应导入按钮写回 SQLite（写回前会自动生成带时间戳的 `.bak_*` 备份）。

---

## 项目结构

```text
Alice_PSV_CN_Patch/
├── alice_psv_patcher.py         # GUI / CLI 主程序入口
├── nameplate_manager.py         # 独立外置姓名牌 CSV 管理器
├── nameplates.csv               # 外置姓名牌译文表（41 条）
├── profiles/alice.json          # Alice 固定配置
├── engine/                      # 核心引擎：流式 QPK、AKB、GOF、排版、校验、图片与 CSV 管线
│   └── tga_render/              # 程序化图片渲染脚本与 UI 译文 CSV（仅代码与文本，不含图片）
├── docs/previews/               # 按推荐设置渲染的效果截图
├── NOTICE.md                    # 版权与分发提示
├── LICENSE_ncrsl_1_0_chs.md     # NCRSL 1.0 许可证（中文正式文本）
└── LICENSE_ncrsl_1_0_english.md # NCRSL 1.0 License (English translation)
```

---

## 已知限制与注意事项

> [!WARNING]
> - **仅进行模拟器测试**：本补丁目前**仅在 Vita3K 模拟器下完成测试**，尚未在 PSV 实机环境验证。
> - **Vita3K 版本回归提醒**：**Vita3K 在 12 月 20 日以后的更新中很有可能引入了针对该游戏的回归问题**。如在使用新版 Vita3K 时遇到异常，建议自行更换为 **12 月 20 日之前的早期版本**。

- **字体与渲染差异**：图片重绘依赖本机字体与 Pillow 版本，不同环境下可能存在极细微的抗锯齿差异，文字内容与排版规则保持一致。
- **不分发版权与外部资源**：本仓库不包含游戏本体、原版资源、预翻译 SQLite、字体文件及已打包的汉化 `DATA`，请由用户自行提供并妥善备份。
- **开场声明校验**：凡修改 UI（TGA/CSV）的构建均会自动生成并校验 `TGA_SCREEN_TITLE/caution` 免费公开声明。

---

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
