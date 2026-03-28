# Bulk Extract Tool Portable

[中文](#中文) | [English](#english)

## 中文

### 项目简介

这是一个面向 Windows 的本地批量解压工具，带图形界面，适合处理同一目录下的大量压缩包。它支持候选密码列表、保存配置、伪装后缀识别、分卷首包识别，以及单文件便携版 exe 直接运行。

### 主要功能

- 支持 `ZIP` / `7Z` / `RAR`
- 支持候选密码列表的新增、编辑、删除、上移、下移、批量导入、清空
- 支持保存配置
- 支持先尝试无密码解压，再按候选密码顺序轮试
- 支持自定义伪装后缀，例如 `.jpg`、`.jpeg`、`.png`、`.dat`
- 支持只扫描当前目录第一层，不递归扫描子目录
- 支持常见分卷首包识别：
  - `*.7z.001`
  - `*.zip.001`
  - `part1.rar` / `part01.rar`
  - `name.rar` + `name.r00` / `name.r01`
- 解压成功后自动删除源压缩包
- 支持复合解压：只有当输出目录里恰好只有一个文件，并且该文件仍是可处理压缩包时，才继续自动解压
- 发布版 exe 已内置 `7-Zip`，不要求目标机器额外安装 Python 或 7-Zip

### 下载与运行

推荐直接从 GitHub Releases 下载单文件版：

- `bulk_extract_tool.exe`

也可以使用仓库中的现成产物：

- [dist/bulk_extract_tool.exe](dist/bulk_extract_tool.exe)

运行方式：

1. 下载 `bulk_extract_tool.exe`
2. 双击运行
3. 选择压缩包目录和输出目录
4. 维护候选密码列表后开始解压

### 源码运行

如果你想直接运行源码：

1. 安装 Python 3
2. 打开项目目录
3. 运行：
   - `python app.py`

也可以使用：

- [start_bulk_extract_tool.bat](start_bulk_extract_tool.bat)

### 重新打包 exe

项目提供了一键打包脚本：

- [build_exe.bat](build_exe.bat)

它会：

- 自动查找 Python
- 自动安装或升级 PyInstaller
- 生成单文件 exe
- 把内置 `7zip/7z.exe` 和 `7zip/7z.dll` 一起打进去

默认输出：

- `dist/bulk_extract_tool.exe`

### 使用说明

#### 候选密码

左侧密码区域支持：

- 新增
- 编辑
- 删除
- 上移 / 下移
- 导入
- 清空

批量导入时，每行一个密码，重复项会自动跳过。

#### 伪装后缀

启用“伪装后缀”后，程序会把命中的文件视为压缩包候选，并按现有流程尝试：

- 先按 `.7z` 处理
- 失败后再按 `.rar` 处理

#### 分卷压缩包

程序只把首卷加入待处理列表，解压时交给 7-Zip 自动串联后续分卷。

#### 复合解压

程序只会在下面这个条件同时成立时继续自动解压下一层：

- 当前输出目录里恰好只有一个条目
- 这个条目是文件，不是文件夹
- 这个文件仍是支持的压缩包或伪装候选

### 注意事项

- 仅支持 Windows
- 单文件 exe 第一次启动可能稍慢，这是 PyInstaller 单文件模式的正常现象
- 配置文件和日志默认保存在程序所在目录
- 初始扫描只处理当前目录第一层文件，不会递归扫描子目录
- 如果目标机器安全策略较严格，可能会触发 SmartScreen 或安全软件提示

### 隐私说明

仓库中不包含用户的私人路径、候选密码、密码缓存或运行日志。

---

## English

### Overview

This is a local Windows batch extraction tool with a GUI. It is designed for handling many archives in the same directory and supports password lists, saved configuration, disguised archive suffixes, multipart archive detection, and a portable single-file executable.

### Features

- Supports `ZIP` / `7Z` / `RAR`
- Manage candidate passwords: add, edit, delete, move up, move down, bulk import, clear
- Persistent configuration
- Tries extraction without a password first, then retries using candidate passwords in order
- Supports custom disguised suffixes such as `.jpg`, `.jpeg`, `.png`, `.dat`
- Scans only the first level of the selected directory
- Supports common multipart archive entry files:
  - `*.7z.001`
  - `*.zip.001`
  - `part1.rar` / `part01.rar`
  - `name.rar` + `name.r00` / `name.r01`
- Automatically deletes the source archive after successful extraction
- Supports nested extraction only when the output folder contains exactly one file and that file is still a supported archive
- The release executable bundles `7-Zip`, so the target machine does not need Python or a separate 7-Zip installation

### Download and Run

The recommended way is to download the single-file build from GitHub Releases:

- `bulk_extract_tool.exe`

A built executable is also present in the repository:

- [dist/bulk_extract_tool.exe](dist/bulk_extract_tool.exe)

How to use it:

1. Download `bulk_extract_tool.exe`
2. Double-click to run it
3. Select the archive directory and output directory
4. Manage your candidate passwords and start extraction

### Run from Source

If you want to run it from source:

1. Install Python 3
2. Open the project directory
3. Run:
   - `python app.py`

You can also use:

- [start_bulk_extract_tool.bat](start_bulk_extract_tool.bat)

### Build the Executable

The repository includes a build script:

- [build_exe.bat](build_exe.bat)

It will:

- detect Python automatically
- install or upgrade PyInstaller automatically
- build a single-file executable
- bundle `7zip/7z.exe` and `7zip/7z.dll` into the executable

Default output:

- `dist/bulk_extract_tool.exe`

### Notes

#### Candidate passwords

The password panel supports:

- add
- edit
- delete
- move up / move down
- import
- clear

Bulk import expects one password per line. Duplicate entries are skipped automatically.

#### Disguised suffixes

When disguised suffix mode is enabled, matched files are treated as archive candidates and processed using the existing flow:

- try as `.7z` first
- if that fails, try as `.rar`

#### Multipart archives

Only the first volume is listed for processing. Extraction is delegated to 7-Zip, which automatically reads the remaining parts.

#### Nested extraction

The tool only continues to the next layer when all of the following are true:

- the output directory contains exactly one entry
- that entry is a file, not a folder
- the file is still a supported archive or disguised archive candidate

### Important Notes

- Windows only
- The first launch of the single-file executable may be slower because PyInstaller extracts runtime files at startup
- Configuration and logs are stored next to the program by default
- Initial scanning only checks the first level of the chosen directory
- Strict security environments may still show SmartScreen or antivirus prompts

### Privacy

This repository does not include private local paths, candidate passwords, password caches, or run logs.
