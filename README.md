# STEINS;GATE: Linear Bounded Phenogram 简体中文补丁

为 Steam 版《STEINS;GATE: Linear Bounded Phenogram》（AppID `930910`）制作的简体中文本地化补丁，基于 [CommitteeOfZero / LanguageBarrier](https://github.com/CommitteeOfZero/LanguageBarrier) 框架。

本仓库**只包含制作补丁所需的源代码与构建数据**，成品请到 [Releases](../../releases) 下载。

---

## 成品内容

| 部分 | 说明 |
| --- | --- |
| 剧本文本 | 全量简体中文（26,519 条字符串 / 125 个 `.SCX`） |
| 字库 | 重新生成的 `FONT_A` 中文字库纹理 + 字符宽度表 |
| 系统图 | `GUIDE` / `OPTION` / `DATA01` 等 DDS 界面汉化 |
| HELP 页 | `manual.mpk` 两页说明图汉化 |
| 手机 / PBG 图片 | 手机界面与短信配图汉化 |
| FMV 字幕 | `op` / `fd2_end` / `fd2_gend` 三段外挂中文字幕，含日文对照 |
| FMV 音频 | 主题歌与插曲替换（4 轨） |
| 字体 | 思源宋体 / 思源黑体 / Kochi Gothic 等 |

文本与字库的**译文**来源是 [fengberd/MagesTools](https://github.com/fengberd/MagesTools) 发布的简体中文补丁；本补丁把这些内容装进了 CoZ 的 LanguageBarrier 框架，因此额外获得了图片、字幕与音频的汉化能力。

## 安装

1. 下载 Releases 里的发行包并解压。
2. 把解压出来的内容**全部**复制到游戏根目录（含 `Game.exe` 的那一层）。
   ```text
   <Steam>\steamapps\common\SG_Phenogram\
       Game.exe
       dinput8.dll          <- 新增
       VSFilter.dll         <- 新增
       languagebarrier\     <- 新增
   ```
3. 启动游戏。首次运行时 LanguageBarrier 会在游戏目录生成 `log.txt`。

补丁不写入系统目录，不需要管理员权限。

## 卸载

双击游戏根目录下的 **`卸载补丁.bat`**。

它会删除 `dinput8.dll`、`VSFilter.dll`、`log.txt` 与 `languagebarrier\` 目录，以及 `%LOCALAPPDATA%\sglbp-cn\` 里的设置。游戏本体的 `script.mpk` / `system.mpk` 从未被修改，无需还原。

## 仓库结构

```text
tools/          Python 构建流水线（22 个脚本 + 详细文档 README.md）
work/
  cn_text.tsv   中文译文 ground truth，26,519 行，file/index/text 三列
  jp_text.tsv   日文原文，用于对照
  cnscript/     已写好中文的 .SCX 源文件，125 个
  subs/         三段 .ass 字幕 + 字体 + 4 轨 ogg 音频
  manual/       渲染好的 HELP 页 PNG
  *.json        字符集、图片 manifest 等构建元数据
patches/        LanguageBarrier 的 C++ 改动（中文排版 / 字形 / 字体替换）
dist/           发行包附带的辅助文件（卸载脚本）
```

## 构建

### 1. 前置依赖（不随仓库分发）

- **游戏本体**（Steam AppID `930910`）
- **CoZ 官方 v1.0.0 补丁包**，从项目主页获取：<https://sonome.dareno.me/projects/sglbp-patch.html>
  - 需要其中的 `DIST\languagebarrier\enscript.mpk`（字幕/字体纹理容器）与 `c0data.mpk`（图片与字库档案），解压到仓库根目录的 `SGLBPPatch-v1.0.0-Setup\`
- **fengberd 中文补丁**的 `berd\` 目录（`script.json` / `system.json`），仅在需要重新生成译文时使用
- **Python 3** + `numpy` `Pillow` `fontTools` `capstone` `opencv-python`
- **mgsfontgen-dx**（PNG→字库纹理），从 [CommitteeOfZero/mgsfontgen-dx2](https://github.com/CommitteeOfZero/mgsfontgen-dx2) 编译，放在 `coz-src\mgsfontgen-dx2\bin\Release\net461\mgsfontgen-dx.exe`

### 2. 生成补丁数据

```powershell
python tools\update_all.py            # 全量构建并部署
python tools\update_all.py --dry-run  # 只看计划
```

流程见 [tools/README.md](./tools/README.md)，涵盖 TSV 格式、字形 ID、图片重定向、字幕字体与音频替换的细节。

### 3. 编译 `dinput8.dll`

```powershell
git clone https://github.com/CommitteeOfZero/LanguageBarrier
cd LanguageBarrier
git apply ..\patches\languagebarrier-cn.patch
copy ..\patches\Directory.Build.props .\LanguageBarrier\Directory.Build.props
```

`LanguageBarrier\Directory.Build.props` 是 MSBuild 自动 import 的，作用是往链接行里补上 MinHook、FreeType、DirectXTex、imgui 等静态库 —— 上游的 `.vcxproj` 只会引用 `%(AdditionalDependencies)`，自己不会把这些库加进去。

```powershell
MSBuild.exe LanguageBarrier.sln /p:Configuration=dinput8-Release /p:Platform=x86 /p:PlatformToolset=v145 /v:minimal
```

产物 `dinput8-Release\dinput8.dll` 复制到游戏根目录。

获取新 TIPS 的通知使用独立的单行绘制函数。中文补丁通过
`gamedef.json` 的 `tipsBannerWidthLookup` 特征，将其字形裁剪宽度与推进距离
统一到 `widths.bin`，与标题长度测量保持一致，避免汉字额外间距及末尾括号重叠。
更新此修复时，须同时部署新 `dinput8.dll` 和 `languagebarrier\gamedef.json`。
若使用上游配置，在 `signatures.game` 中加入：

```json
"tipsBannerWidthLookup": {
  "pattern": "81 FA 5F 01 00 00 73 26 85 FF 74 11 0F B6 BA ?? ?? ?? ?? 8B C7 0F AF C3 C1 E8 05 EB 31",
  "offset": 0,
  "occurrence": 0,
  "return": 78
}
```

第三方头文件不入仓，用 `vcpkg.json` 里的依赖清单自行安装（`vcpkg install`）。如果不想往源码树里塞 `Directory.Build.props`，也可以用 `patches\lb-local.props` 配合 `/p:CustomBeforeMicrosoftCommonProps=<repo>\lb-local.props` 注入同样的一行。

对话末尾的等待圆圈原本使用固定的“基线减 24”定位，在 32 像素中文正文旁
会偏低 8 像素。SGLBP 的 `dialogueEndMarkerY` hook 改为与末尾正文字形
垂直居中，保留固定位置模式及没有对应字形的页面；不同字号也按实际字形高度计算。
更新时须同时部署 DLL 与 `gamedef.json`。在 `signatures.game` 中加入：

```json
"dialogueEndMarkerY": {
  "pattern": "8B 83 ?? ?? ?? ?? 83 E8 18 EB 10 0F B7 80 ?? ?? ?? ?? 89 45 FC 8B 83",
  "offset": 0,
  "occurrence": 0,
  "return": 9
}
```

## 致谢

- **[CommitteeOfZero / sglbp-patch](https://github.com/CommitteeOfZero/sglbp-patch)** —— LanguageBarrier 框架、图片/字幕/音频管线的一切基础；本项目是其英文补丁的中文化分支。LanguageBarrier 本体为 MIT，但因内含 xy-VSFilter 而整体以 **GPLv2** 分发。
- **[fengberd / MagesTools](https://github.com/fengberd/MagesTools)**（MIT）—— 简体中文译文与字库来源。
- **Adobe Source Han Serif / Source Han Sans / Noto Sans CJK** —— SIL Open Font License 1.1。
- 字体文件保留原 `name` 表记录以满足 OFL 的保留字体名要求。

## 声明

本仓库不包含游戏本体、不含 CoZ 或 fengberd 的发行包，也不含任何游戏的原始资源。请自行合法持有游戏。

CoZ 要求分享时链接项目主页而非直接外链其发行文件，本项目遵循该要求。
