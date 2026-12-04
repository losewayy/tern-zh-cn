# Tern 简体中文 0.7.5（已归档）

> **本项目已归档，不再更新。**
>
> Tern 自 **0.9.40** 起官方内置界面语言（43 种，含简体中文）。升级到 0.9.40 或更新版本，在 **设置 → 常规 → 语言** 里选「简体中文」或「系统默认」即可，切换不需要重启，也不需要本项目。
>
> 下面的内容只对 **Tern 0.9.39 及更早版本**有效，请不要在 0.9.40 及以上版本安装本项目。

适用于 Windows 的非官方 Tern 汉化项目，面向还没有官方多语言的旧版本。Tern 0.9.39 及更早版本没有多语言接口，因此这里提供**一键补丁**和**原生插件**两种汉化方式，**二选一使用即可**。

[更新记录](CHANGELOG.md) · [历史发行](https://github.com/losewayy/tern-zh-cn/releases) · [一键补丁说明](windows-patch/README.md) · [隐私说明](PRIVACY.md) · [MIT 许可证](LICENSE)

## 两种方式怎么选

| 对比项 | 方式一：Windows 一键补丁（推荐怕断更的用户） | 方式二：原生插件（推荐追求全界面覆盖） |
| --- | --- | --- |
| **实现原理** | 在本机副本校验后，直接修改 `tern.exe` 内的界面文字 | 通过 Tern 插件机制动态加载 CSS 与界面脚本 |
| **跨版本表现** | **Tern 升级后重新运行一次即可**，能认准的旧译文自动保留，新条目留英文 | 只支持[已适配的构建版本](#兼容性)，遇到未适配新版时设置页正文自动回退英文 |
| **覆盖范围** | 设置侧栏、部分设置标题和说明、部分按钮与命令面板（支持中文搜设置） | 14 个设置页的标题、说明和常见选项，动态按钮、命令面板和部分右键菜单 |
| **使用前提** | Windows x64，系统已安装 Python 3.10+ | 需要 Git，可在 Tern 内直接在线安装 |
| **主要限制** | 修改 `.exe` 有可能会被安全软件误报（本机实测暂未触发）；若后续 Tern 加上 Windows 数字签名会自动停用 | 每次 Tern 大改设置页结构都需要等仓库适配更新 |

> 两种方式请勿同时启用，否则命令面板会出现重复条目，原插件也可能会识别不到已被补丁改写为中文的分类。

---

## 方式一：Windows 一键补丁

适合已经升级到最新 Tern、不想等插件适配的用户。

1. 下载本仓库中的 [`windows-patch`](windows-patch) 目录（或从 [Releases](https://github.com/losewayy/tern-zh-cn/releases) 下载对应压缩包解压）。
2. 保存工作并**完全退出 Tern**（包括系统托盘图标）。
3. 双击 `Apply.cmd`，等待副本校验和替换完成后再打开 Tern。

- **Tern 升级后**：退出 Tern，再双击一次 `Apply.cmd` 即可重新对齐汉化。
- **恢复英文原版**：退出 Tern 后双击 `Restore.cmd`。
- **如果之前装过方式二的插件**：建议先卸载或禁用，详见 [一键补丁详细说明](windows-patch/README.md)。

---

## 方式二：原生插件

不修改 `tern.exe` 主程序，需要[受支持的 Tern](#兼容性) 和 [Git](https://git-scm.com/install/windows)，在线安装需要能访问 GitHub。

- **方法一，终端**：在 Tern 的终端里运行以下命令，完成后重启 Tern：
  ```powershell
  tern plugin install github.com/losewayy/tern-zh-cn
  ```
- **方法二，图形界面**：打开 Tern 设置 → **Plugins** → **Install…**，输入 `github.com/losewayy/tern-zh-cn`，安装后重启 Tern。

### 更新和卸载

保存工作并关闭所有 Tern 窗口，在 PowerShell 或 Windows 终端中运行：

| 操作 | 命令 |
| --- | --- |
| 更新 | `tern plugin install github.com/losewayy/tern-zh-cn --force` |
| 卸载 | `tern plugin remove tern-zh-plus` |

安装和更新都获取 GitHub 主分支的当前版本。

### 兼容性

推荐 **Tern 0.9.39 (9ca0ebf)**（以下兼容性只适用于 0.9.39 及更早版本）。也支持 **0.9.38 (0433d11)**、**0.9.36 (7123a24)**、**0.9.30 (fe54a4c)**、**0.9.23 (35c63ab)**、**0.9.12 (e498b49)** 和 **0.9.9 (9c1c09f)**。请核对版本号和括号内的构建编号。

插件翻译 14 个设置分类的标题、说明和常见选项。程序名、主题名和配置键保留原文，设置搜索和部分动态文字仍显示英文。其他 Tern 构建只启用基础界面和命令汉化。

---

## 截图

| Tern 常规设置 | Tern 外观设置 |
| :---: | :---: |
| ![Tern 常规设置](assets/screenshots/settings-general-zh.png) | ![Tern 外观设置](assets/screenshots/settings-appearance-zh.png) |

上面两张 Tern 截图来自 0.9.36。

### OMP 原生设置

下图实拍于 **Tern 0.9.36 + OMP 19.2.1**。在 OMP 里运行 `/settings` 会打开这个窗口。它在 Tern 里显示，管理的是 OMP 自己的设置，汉化需另装 [omp-di18n](https://github.com/losewayy/omp-di18n)。

![OMP 19.2.1 的原生设置窗口，左侧是分类列表，右侧是交互设置](assets/screenshots/omp-settings-native-zh.png)

## 常见问题

- **找不到 `tern`**：重新打开终端后再试，或用安装目录中的 `tern.com` 完整路径运行命令，例如 `& "<Tern 安装目录>/tern.com" plugin install github.com/losewayy/tern-zh-cn`。
- **插件安装失败**：确认 Git 已安装且可以访问 GitHub。若提示插件已存在，使用更新命令。
- **插件版设置还是英文**：重新打开 Tern，检查设置 → **Plugins** 中插件是否启用，再核对上面的构建编号。
- **一键补丁提示无法替换文件**：确认已经退出所有 Tern 窗口和右下角系统托盘里的后台图标。

## 归档说明

- 最后适配的是 Tern 0.9.39 (9ca0ebf)，它正好是官方加入界面语言之前的最后一个版本。
- 0.9.40 起官方自带简体中文，本项目的插件和补丁都不再需要，也不要和官方语言同时启用。
- 官方翻译还在完善，个别条目可能仍显示英文。
- 仓库保持只读，方便仍在用 0.9.39 及更早版本的人继续下载；不再处理 issue 和 PR。
- 0.9.40 起插件可以自带翻译，以后若想继续做汉化，可以改用官方翻译接口重写。

## 维护

- `windows-patch/`：负责扫描本机 Tern 并在验证副本后写入可逆的 `.zhui` 汉化区段。
- 根目录插件文件：新版固定设置文字由 `compat/` 中的样式按选中的分类显示；动态状态、命令面板和部分菜单由随窗口运行的本地小程序处理。可用 `python tools/check_tern_settings.py --exe "<Tern 安装目录>/tern.com"` 对照 0.9.23 的设置布局基准。
