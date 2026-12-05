# Copilot 指令

本仓库的协作约定见根目录 [AGENTS.md](../AGENTS.md)，其中以下几条在每次改动时都必须遵守：

1. **改代码必须同步更新 [README.md](../README.md)**（新增/修改行为、模块、构建步骤、平台约束、验证状态都算；只改代码不改 README 视为未完成）。
2. 界面文案改动要同步 `i18n/todo_zh_CN.ts` → `i18n/todo_zh_CN.qm` → `todo/translations_rc.py`。
3. 版本号只在 `todo/__init__.py` 修改。
4. 验证用 `python -m pytest`（`tests/test_model.py` 的 3 条和 1 条日期相关的 `test_reminders` 是历史失败，不要顺手改）。
5. Android 相关行为只能在真机上验证（`./deploy.sh android` + `adb`）。
