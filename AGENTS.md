# 仓库约定（给 AI 助手和贡献者）

文档分三份：[README.md](README.md) 只写**使用说明**，[ARCH.md](ARCH.md) 写架构（模块、目录结构、数据存储、开发环境与测试、多语言流程），[PLAT.md](PLAT.md) 写平台相关的实现、约束、打包步骤和验证状态。本文件只规定**怎么改**；与这三份文档冲突时以文档为准，并把过期的内容改掉。

## 1. 工作模式（先确定模式再动手）

用户在请求里声明模式；**没有声明时按快速模式**。

| | 快速模式（快速开发模式） | 全流程模式（full 模式） |
| --- | --- | --- |
| 改什么 | **只改用户提到的功能**及让它能运行必需的文件 | 用户提到的功能 + 对应的单元测试 + UI 全功能测试脚本 |
| 单元测试 `tests/**/test_*.py` | **不改、不新增** | 同步修改/新增覆盖该功能的用例 |
| UI 全功能测试脚本 | 不改 | 同步更新（见第 4 节） |
| 无关文件/脚本（`deploy.sh`、`start.sh`、其他模块、其他功能的 QML…） | 不碰，看到问题只在回复里提一句 | 同左，只改与该功能相关的 |
| 验证 | 只验证该功能（见第 4 节） | 全量 `pytest` + UI 全功能测试脚本 + 启动检查 |
| 文档（README / ARCH / PLAT） | 只更新该功能相关的段落 | 同左，另外更新 PLAT.md 的验证状态和第 4 节的测试基线 |

两种模式都要遵守第 2、3 节。快速模式下如果现有测试因为行为改变而失败，不改测试，在回复里列出失败的用例和原因，留给全流程模式处理。

## 2. 每次改动都要做的

- **文档与代码同步**（同一批改动、同一个 commit；只改代码不改文档视为未完成）：
  - 用户可见行为（界面、交互、文案、快捷键、权限）→ README.md；
  - 模块职责、文件增删（「目录结构」）、数据存储、通用实现（地图服务、多语言）、开发与测试命令 → ARCH.md；
  - 平台相关的实现（提醒、托盘、定位、图片选择、输入法等）、平台约束、构建与打包步骤、验证状态 → PLAT.md。
- 无法在真实设备上验证的行为在 PLAT.md 标**未验证**；验证通过后删掉这句话。修好的问题删掉对应的“已知问题/限制”说明。验证状态只写实际验证过的。
- **成对修改的文件**：

  | 改动 | 同时更新 |
  | --- | --- |
  | QML 里的 `qsTr()` 文案 | `i18n/ctod_zh_CN.ts` → `i18n/ctod_zh_CN.qm` → `ctod/common/translations_rc.py`（命令见 ARCH.md「多语言」） |
  | `i18n/translations.qrc` | `ctod/common/translations_rc.py` |
  | 版本号 | 只改 `ctod/__init__.py` 的 `__version__`，以及 README「关于与测试模式」里的版本号 |
  | 图标原图 `res/wawaj.png` | 用 `res/make_icons.py` 重新生成 `res/wawaj.ico`、`res/ios/Assets.xcassets`、`res/android/icon.png` |

- **不写主机绝对路径**：项目在多台主机上开发，文档、脚本、配置里不写某台机器的 Python、虚拟环境或工具路径，用 PATH 中的 `python` / `pyside6-*` 或相对路径。`pysidedeploy.spec` 的 `python_path`、`wheel_pyside`、`wheel_shiboken`、`icon` 由打包脚本临时填写并恢复，不要提交。

## 3. 架构与跨平台（Windows / Android / iOS 都必须能跑）

- 只用标准库、QtQuick 和**纯 Python** 第三方包（iOS 打包不能处理 C 扩展）；数据目录用 `QStandardPaths`；翻译内嵌在 `ctod/common/translations_rc.py`。
- 源码按 common / platform 组织（见 ARCH.md「目录结构」）：共用代码放 `ctod/common/`、`qml/common/`；平台相关代码放 `ctod/platform/<windows|ios|android>/`、`qml/platform/<平台>/`（Android 的 Java 在 `ctod/platform/android/java/`）。共用代码只通过 `ctod.platform`（`__init__.py`）使用平台代码。测试按同样的方式放在 `tests/common/`、`tests/platform/<平台>/`。
- 平台差异隔离：
  - Python 用 `sys.platform`；判断 Android 统一用 `ctod/platform/__init__.py` 的 `is_android()`（CPython 3.13+ 报 `"android"`，老版本报 `"linux"`）。平台专属包（`windows-toasts`、`rubicon`）只在对应平台、在函数内导入，任何模块在三个平台都能被导入。
  - QML 用 `Qt.platform.os`；桌面/iOS 上没有的控制器（如 `imagePicker`、`locationService`）属性默认 `null`，使用前判空。
- Android 的系统能力用 Java 实现（`ctod/platform/android/java/org/ctod/ctod/`），Python 只写数据文件或发 `ctod-map://` 之类的 Intent。清单组件由 `deploy.sh` 的 `patch_buildozer_spec` / `add_reminder_receiver` 在生成工程后注入（python-for-android 每次构建都会 `git reset --hard`，改模板无效）；不要为 Android 改 `deploy_windows` / `deploy_ios`。
- `pysidedeploy.spec`：`[qt] modules` 留空（按 import 自动计算）；`[android] plugins` 显式列出 geoservices/tls/networkinformation/imageformats。
- 部署工程、APK/AAB、`.buildozer/`、`__pycache__`、`log` 都在 `.gitignore` 中，不要提交。

## 4. 验证

- **优先在 Windows 上验证**（WSL 缺 `libxkbcommon.so.0`，跑不了）。Android/iOS 的行为也先在 Windows 侧验证（`pytest`、QML 检查、真实窗口），靠第 3 节的隔离保证不走错分支。
- **只有用户明确要求在 Android / iOS 真机上验证时**，才打包（`./deploy.sh android` / `ios`）、装机（`adb install -r`）或用 `adb logcat` / `adb shell` 等在真机上检查；用户没要求时不打包、不连真机。
- 没有在真机上验证过的平台相关行为，在 PLAT.md 标**未验证**。

**快速模式**：只验证用户提到的功能。

- 改过的 QML 跑 `pyside6-qmllint <文件>`；改过的 Python 只跑相关的测试文件（如 `python -m pytest tests/common/test_model.py`）。
- 改了界面文案时跑 `python -m pytest tests/common/test_i18n.py`。
- `python main.py` 能启动且没有 stderr 输出；需要时启动真实窗口检查该功能（临时脚本用完删除）。

**全流程模式**：

- `python -m pytest` 全量，`pyside6-qmllint` 检查全部 QML，`python main.py` 启动检查。
- UI 全功能测试脚本 `tests/ui/ui_full_test.py`（独立脚本，不叫 `test_*.py`，不被 pytest 收集）：用真实窗口（`QQmlApplicationEngine` + 临时数据库）模拟点击，逐项检查主要功能，打印 PASS/FAIL，有失败时退出码非 0，截图写到被 `.gitignore` 忽略的目录；运行方式 `python tests/ui/ui_full_test.py [zh_CN|en]`，中英文都要跑。**该脚本目前还没有，第一次以全流程模式改动时创建**，之后每次改功能同步增删对应的检查项。
- 测试基线写在这里，用例数变化时更新：目前 `167 passed / 4 failed`。这 4 条是历史遗留，**不要**为了让它们通过去改代码或用例：`tests/common/test_model.py` 的 3 条（角色/字段的旧期望值）和 `tests/common/test_reminders.py::test_add_update_done_remove_keep_schedule_in_sync`（写死了已过去的日期）。
