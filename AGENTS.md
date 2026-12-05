# 仓库约定（给 AI 助手和贡献者）

CToD 的功能说明、架构、平台约束和已知限制**全部写在 [README.md](README.md) 里**。本文件只规定“怎么改”；两者的描述冲突时以 README.md 为准，并顺手把 README 里的过期内容改掉。

## 1. README.md 必须与代码同步更新（强制）

同一批改动里，凡是涉及下面任意一项，**必须**同时修改 README.md，并和代码放在同一个 commit 里：

- 用户可见行为：界面、交互、提示文案、快捷键、权限要求；
- 模块职责或文件增删（`## 目录结构`）；
- 提醒/通知、地图与定位、多语言、图片等专题的实现方式（各自的章节）；
- 构建、打包、部署的步骤、选项和产物（`## 打包 Windows …`、`## 以后构建 iOS 版`、`## 以后构建 Android 版`）；
- 平台约束、`pysidedeploy.spec` 的字段约定、第三方/系统限制；
- 功能的验证状态（已在哪些平台验证、哪些还没有）。

另外：

- 无法在真实设备或系统上验证的行为，在 README 中标**未验证**；之后验证通过时把这句话改掉，不要留着过期的“未验证”。
- 排查出来的原因和限制修好后，删掉 README 里对应的“已知问题/限制”说明。
- **只改代码不改 README 视为改动未完成。**

## 2. 必须成对修改的文件

| 改动 | 必须同时更新 |
| --- | --- |
| 版本号 | `todo/__init__.py` 的 `__version__`（README「关于与测试模式」里的版本号也要改）；`deploy.sh` 打包时会把它写进生成的 `buildozer.spec` |
| QML 里的 `qsTr()` 文案 | `i18n/todo_zh_CN.ts` → `i18n/todo_zh_CN.qm` → `todo/translations_rc.py`（命令见 README「多语言」；`tests/test_i18n.py` 会检查漏翻和不同步） |
| `i18n/translations.qrc` | `todo/translations_rc.py` |
| 图标原图 `res/wawaj.png` | `res/make_icons.py` 重新生成的 `res/wawaj.ico`、`res/ios/Assets.xcassets`、`res/android/icon.png` |

## 3. 架构不变量（改之前先确认不会破坏）

- 跨平台：只用标准库、QtQuick 和**纯 Python** 的第三方包（iOS 打包无法处理 C 扩展）；数据目录一律通过 `QStandardPaths` 获取，不写死路径；翻译内嵌在 `todo/translations_rc.py`。
- 平台相关代码按 `sys.platform` 隔离，非目标平台不能导入对应模块（如 Windows 的 `windows-toasts`、iOS 的 `rubicon`）。
- Android 上需要系统 API 的能力用 Java 实现（`android/src/org/ctod/ctod/`），Python 侧只负责写数据文件或发 `ctod-map://` 之类的 Intent。清单里的 `<activity>` / `<receiver>` / `<service>` 由 `deploy.sh` 的 `patch_buildozer_spec` / `add_reminder_receiver` 在 buildozer 生成工程之后注入——python-for-android 每次构建都会 `git reset --hard`，改它的模板无效。
- `pysidedeploy.spec`：`[qt] modules` 保持在留空状态（按 import 自动计算，写死会漏模块）；`[android] plugins` 需要显式列出 geoservices/tls/networkinformation/imageformats（依赖 XML 里是 `<bundled>`，工具不会展开）；`python_path`、`wheel_pyside`、`wheel_shiboken`、`icon` 不要提交本机绝对路径（打包脚本会临时改并在结束时恢复）。
- Android/iOS 的部署工程、APK/AAB、`.buildozer/`、`__pycache__`、`log` 都在 `.gitignore` 中，不要提交。

## 4. 验证

- 单元测试在 Windows 上跑：`python -m pytest`（本机是 `D:\python\python.exe`；WSL 里缺 `libxkbcommon.so.0`，跑不了）。QML 改动再跑 `pyside6-qmllint`，命令见 README「测试与检查」。
- 测试基线（1.0.0 时）：`141 passed / 4 failed`。这 4 条是历史遗留、与当前改动无关，**不要**为了让它们通过去改代码或用例：`tests/test_model.py` 的 3 条（角色/字段期望）、`tests/test_reminders.py::test_add_update_done_remove_keep_schedule_in_sync`（用例里写死了一个已经过去的日期）。
- Android 的行为只能在真机上验证：`./deploy.sh android` 打包 → `adb install -r` → 用 `adb logcat`、`adb shell dumpsys`、`adb shell input tap/text` 检查（touch 注入需要开启“USB 调试（安全设置）”）。
- 改动 README 里的验证状态时，只写实际验证过的东西。
