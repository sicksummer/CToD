# Copilot 指令

本仓库的协作约定见根目录 [AGENTS.md](../AGENTS.md)，其中以下几条在每次改动时都必须遵守：

1. **改代码必须同步更新 [README.md](../README.md)**（新增/修改行为、模块、构建步骤、平台约束、验证状态都算；只改代码不改 README 视为未完成）。
2. 界面文案改动要同步 `i18n/todo_zh_CN.ts` → `i18n/todo_zh_CN.qm` → `todo/translations_rc.py`。
3. 版本号只在 `todo/__init__.py` 修改。
4. 验证用 `python -m pytest`（`tests/test_model.py` 的 3 条和 1 条日期相关的 `test_reminders` 是历史失败，不要顺手改）。
5. Android 相关行为在 Windows 上验证（`./deploy.sh android` 打包后 `adb install -r` 装到真机即可，不需要真机点验）。
6. **三个平台（Windows / Android / iOS）都要能跑**：平台相关代码用 `sys.platform` / `Qt.platform.os` 隔离，平台专属包只在对应平台导入；桌面没有的控制器属性默认 `null` 并判空。改完至少确认 Windows 上 `pytest` + `python main.py` 正常，Android 只在 Windows 侧验证并装到真机，iOS 无法验证时在 README 标“未验证”。详见 AGENTS.md 第 4 节。
