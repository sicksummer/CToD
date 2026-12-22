# 仓库约定（给 AI 助手和贡献者）

文档分三份：[README.md](README.md) 只写**使用说明**，[ARCH.md](ARCH.md) 写架构（模块、目录结构、数据存储、开发环境与测试、多语言流程），[PLAT.md](PLAT.md) 写平台相关的实现、约束、打包步骤和验证状态。本文件只规定**怎么改**；与这三份文档冲突时以文档为准，并把过期的内容改掉。

## 1. 工作模式（先确定模式再动手）

用户在请求里声明模式；**没有声明时按快速模式**。**模式和平台都只对当次请求有效**：某次请求声明了 full 模式或指定了平台，只在那一次生效；下一次请求没有重新声明，就回到快速模式、Windows 桌面版和 Web 版（common）。不要沿用上一次请求的模式或平台。

**适用平台**：CToD 只支持 Windows 桌面版和 Web 版（浏览器版）。用户没有声明平台时，功能的变更**针对 Windows 桌面版和 Web 版**：共用逻辑放 `ctod/common/`，桌面界面放 `qml/common/`，Web 前端放 `web/`、服务端放 `ctod/platform/web/`，两边的行为保持一致，需要时都修改。只有用户明确指定平台（如“只改 Web”）时，才只在该平台实现：代码放 `ctod/platform/<平台>/`、`web/` 等。验证方式不受影响，仍按第 4 节在 Windows 上验证。

| | 快速模式（快速开发模式） | 全流程模式（full 模式） |
| --- | --- | --- |
| 改什么 | **只改用户提到的功能**及让它能运行必需的文件 | 用户提到的功能 + 对应的单元测试 + UI 全功能测试脚本 |
| 单元测试 `tests/**/test_*.py` | **不改、不新增** | 同步修改/新增覆盖该功能的用例 |
| UI 全功能测试脚本 | 不改 | 同步更新（见第 4 节） |
| 无关文件/脚本（`deploy.sh`、`start.sh`、其他模块、其他功能的 QML…） | 不碰，看到问题只在回复里提一句 | 同左，只改与该功能相关的 |
| 验证 | 只验证该功能（见第 4 节） | 全量 `pytest` + UI 全功能测试脚本 + 启动检查 |
| 文档（README / ARCH / PLAT） | 只更新该功能相关的段落 | 同左，另外更新 PLAT.md 的验证状态和第 4 节的测试基线 |
| 待补清单（第 5 节） | 追加本次跳过的内容 | 补齐清单里**所有**条目后删除 |

两种模式都要遵守第 2、3 节和上面的适用平台规则。快速模式下如果现有测试因为行为改变而失败，不改测试，在回复里列出失败的用例和原因，留给全流程模式处理。

**快速模式欠下的要补**：快速模式每次跳过的东西（没补的单元测试、没更新的 UI 全功能测试脚本、没跑的全量验证、因行为改变而失败却没改的测试）都要在第 5 节「快速模式待补清单」里记一条。**进入全流程模式时，除了当前功能，还要把清单里所有条目一起补齐**（补单元测试和 UI 检查项、修好对应的失败用例、跑全量验证），补完后从清单中删掉这些条目，并在回复里列出补了哪些。

## 2. 每次改动都要做的

- **文档与代码同步**（同一批改动、同一个 commit；只改代码不改文档视为未完成）：
  - 用户可见行为（界面、交互、文案、快捷键、权限）→ README.md；
  - 模块职责、文件增删（「目录结构」）、数据存储、通用实现（地图服务、多语言）、开发与测试命令 → ARCH.md；
  - 平台相关的实现（提醒、托盘、定位等）、平台约束、构建与打包步骤、验证状态 → PLAT.md。
- 无法在真实设备上验证的行为在 PLAT.md 标**未验证**；验证通过后删掉这句话。修好的问题删掉对应的“已知问题/限制”说明。验证状态只写实际验证过的。
- **成对修改的文件**：

  | 改动 | 同时更新 |
  | --- | --- |
  | QML 里的 `qsTr()` 文案 | `i18n/ctod_zh_CN.ts` → `i18n/ctod_zh_CN.qm` → `ctod/common/translations_rc.py`（命令见 ARCH.md「多语言」） |
  | `i18n/translations.qrc` | `ctod/common/translations_rc.py` |
  | 版本号 | 只改 `ctod/__init__.py` 的 `__version__`，以及 README「关于与测试模式」里的版本号 |
  | 图标原图 `res/wawaj.png` | 用 `res/make_icons.py` 重新生成 `res/wawaj.ico` |

- **不写主机绝对路径**：项目在多台主机上开发，文档、脚本、配置里不写某台机器的 Python、虚拟环境或工具路径，用 PATH 中的 `python` / `pyside6-*` 或相对路径。`pysidedeploy.spec` 的 `python_path`、`icon` 由打包脚本临时填写并恢复，不要提交。
- **改完就提交到本地**：每次改动（代码、文档、翻译等）完成并验证后，用 `git add` 加入**本次**更改、新增、删除的文件（删除的文件也要 add，或用 `git add -A <路径>`；不要顺带加入与本次无关的改动或临时文件），再 `git commit` 提交到本地仓库（只提交，不 push）。提交说明只用一行简单写清改了什么，如 `git commit -m "fix xxx"`、`git commit -m "calendar: light gray line between week rows"`；**不写与 AI 助手 / AGENTS 相关的内容**（不加 `Co-authored-by` 之类的尾注，不提 Copilot、AGENTS.md）。一次请求一个 commit；改动没有完成或验证失败时不提交，先在回复里说明。

## 3. 架构与平台（Windows 桌面版和 Web 版）

- 只用标准库、QtQuick 和**纯 Python** 第三方包；数据目录用 `QStandardPaths`；翻译内嵌在 `ctod/common/translations_rc.py`。
- 源码按 common / platform 组织（见 ARCH.md「目录结构」）：共用代码放 `ctod/common/`、`qml/common/`；平台相关代码放 `ctod/platform/<windows|web>/`、`qml/platform/windows/`；浏览器版的服务端在 `ctod/platform/web/`、前端静态文件在 `web/`，入口是 `web_server.py`，复用 `ctod/common/` 的模型，HTTP 层用 Python 标准库（不依赖 QtHttpServer）。共用代码只通过 `ctod.platform`（`__init__.py`）使用平台代码。测试按同样的方式放在 `tests/common/`、`tests/platform/`（`windows/`）。
- 平台差异隔离：
  - Python 用 `sys.platform` 判断 Windows；平台专属包（`windows-toasts`、`winreg`）只在 Windows、在函数内导入，Web 服务端在 Linux 上也能导入全部共用模块。
  - QML 只在 Windows 上运行，不再区分平台；没有的控制器（如 `locationService`）属性默认 `null`，使用前判空。
- 浏览器版（Web）的修改同样要更新 `web/` 前端和 `ctod/platform/web/` 服务端；服务端复用 `ctod/common/` 的逻辑，不要在 Web 端另写一套模型。改完 Web 代码后按需用 `./deploy.sh web` 部署（连接参数在 `.deploy.local`，不提交）。
- `pysidedeploy.spec`：`[qt] modules` 留空（按 import 自动计算）。
- 部署工程（`deployment/`、`*.dist/`、`*.exe`）、`__pycache__`、`log` 都在 `.gitignore` 中，不要提交。

## 4. 验证

- **在 Windows 上验证**（`pytest`、`pyside6-qmllint`、真实窗口、`python main.py` 启动）；Web 版用本地 `web_server.py` 加真实浏览器验证。
- 没有实际验证过的行为，在 PLAT.md 标**未验证**。

**快速模式**：只验证用户提到的功能。

- 改过的 QML 跑 `pyside6-qmllint <文件>`；改过的 Python 只跑相关的测试文件（如 `python -m pytest tests/common/test_model.py`）。
- 改了界面文案时跑 `python -m pytest tests/common/test_i18n.py`。
- `python main.py` 能启动且没有 stderr 输出；需要时启动真实窗口检查该功能（临时脚本用完删除）。

**全流程模式**：

- `python -m pytest` 全量，`pyside6-qmllint` 检查全部 QML，`python main.py` 启动检查。
- UI 全功能测试脚本：桌面版 `tests/ui/ui_full_test.py`（独立脚本，不叫 `test_*.py`，不被 pytest 收集）用真实窗口（`QQmlApplicationEngine` + 临时数据库）模拟点击，逐项检查主要功能，打印 PASS/FAIL，有失败时退出码非 0，截图写到被 `.gitignore` 忽略的目录，运行方式 `python tests/ui/ui_full_test.py [zh_CN|en]`，中英文都要跑；Web 版 `tests/ui/web_full_test.py`（配合 `tests/ui/web_cdp.py`，用标准库实现 CDP）启动本地 `web_server.py` 后用真实 Edge/Chrome 无头浏览器检查主要功能，运行方式 `python tests/ui/web_full_test.py`，截图写到 `.pytest_cache/web_full_test`。之后每次改功能同步增删对应的检查项。
- 测试基线写在这里，用例数变化时更新：目前 `244 passed`（全部通过）。

## 5. 快速模式待补清单

快速模式每次改动后在这里追加一条（功能、改动的文件、跳过了什么）；全流程模式补齐后删除对应条目（见第 1 节）。

- 位置和闹钟图标也移到标题行右侧（与循环图标一起：`statusIcons` 在 `titleRow` / `.row-title-line` 内，顺序为位置、重复、闹钟；展开行 `detailsRow` / `.row-details` 只保留时间属性，不再有状态图标）（`qml/common/TodoDelegate.qml`、`web/js/main-view.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的图标位置检查项更新（`ui_full_test.py` 仍能按 `locationIcon` / `repeatIcon` / `alarmIcon` 找到并检查可见和蓝色，但未增加“在标题行/展开行下面没有状态图标”的断言），以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 无头浏览器里的位置、重复、闹钟三个蓝色图标都在标题行右侧、折叠和展开都显示、展开行下面只有历史时间属性、普通任务不显示，`qmllint`、`test_i18n.py`、启动检查和树莓派部署）。

- 循环事件的蓝色循环图标移到标题行右侧（折叠和展开都显示），不再显示在 notes 展开后最下面的状态图标行（`qml/common/TodoDelegate.qml` 的 `repeatIcon` 移到 `titleRow`、`statusIcons` 只保留位置和闹钟；`web/js/main-view.js` 的标题行 `.row-title-line` 增加 `.repeat-indicator.status-icon`、展开行 `.status-icons` 去掉 repeat；`web/css/app.css` 新增 `.repeat-indicator`；`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的循环图标位置/展开行状态图标检查项更新（`ui_full_test.py` 仍能按 `repeatIcon` 找到并检查蓝色，但未增加“在标题行/不在下面状态图标行”的断言），以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 无头浏览器里的标题行右侧循环图标、展开后仍在标题行且下方只有位置和闹钟、灰色顺延记录行首循环图标保留，`qmllint`、`test_i18n.py`、启动检查和树莓派部署）。

- 同步触发源改为：确有修改时同步（桌面端任务/固定文字/高德凭据防抖 0.8 秒，Web 端本机操作提交后刷新）、启动时同步、点击主界面左上角服务器状态按钮同步（桌面端登录窗口“立即同步”保留）；移除周期同步（`ctod/common/sync.py` 去掉 `_poll` / `_poll_sync`，`_on_data_changed` 忽略只改 `ExpandedRole` / `LastDayRole` / `DelayTimesRole` 的显示变化；`web/js/store.js` 去掉 `startPolling` / `stopPolling` / `pollRevision` / `pollRevisionIfStale` 和轮询字段，`web/js/app.js` 去掉恢复/焦点/在线/触摸时的自动检查，`web/js/trash-view.js` 去掉打开时的版本检查；`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（无周期同步、启动/修改/手动触发、只改显示角色不触发、Web 无轮询/恢复刷新）、`tests/common/test_sync.py::test_coerce_row_defaults_and_validation` 的旧断言更新（仍期望 `expanded` 键，因之前移除该字段已失败，本次未改）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 中关于轮询/自动刷新的检查项更新，以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口里的启动同步、等待 16.5 秒无周期同步、显示角色/展开不触发、完成任务触发同步、点击 `serverStatus` 按钮触发同步，Edge 无头移动视口里无轮询代码/等待 16.5 秒不自动刷新/focus 等事件不刷新/点击状态按钮刷新/本机完成提交并刷新/重新加载显示最新数据，测试 `test_sync.py` 25 passed / 1 known failed，`main.py` 启动无 stderr 和树莓派部署）。

- 过去已经顺延的记录不再在标题右侧显示 “Carried over / 已顺延” 标签（`qml/common/TodoDelegate.qml` 移除 `carriedTag` 和 `Tag` 组件、`web/js/main-view.js` 不再追加 `.tag`、`web/css/app.css` 移除 `.tag`、`i18n/ctod_zh_CN.ts` / `.qm` / `ctod/common/translations_rc.py` 重新生成并移除 1 条旧文案、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 的检查项更新（`phase_carried_and_locked` 仍要求 `carriedTag` 可见，现在会失败，需要删除该检查；同一条里旧的垃圾箱图标检查也要改为 `carriedIcon` / `repeat`）、`tests/ui/web_full_test.py` 的对应检查项，以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 无头浏览器里的已顺延记录标题行没有 “Carried over / 已顺延” 标签和 `.tag` 元素、灰色循环图标保留，`qmllint`、`test_i18n.py`、启动检查和树莓派部署）。

- 已顺延记录行首图标由灰色垃圾箱改为灰色循环图标（`qml/common/TodoDelegate.qml` 的 `carriedIcon`、`web/js/main-view.js` 的 `_buildDoneButton`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 的检查项更新（`phase_carried_and_locked` 仍按 `name == "delete"` 检查“carried row shows trash-can icon”，现在会失败，需要改为检查 `carriedIcon` / `repeat`）、`tests/ui/web_full_test.py` 的对应检查项，以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 无头浏览器里的已顺延记录行首循环图标、`repeat` 路径、灰色、完成按钮禁用和普通顺延任务仍是完成圆点，`qmllint`、`test_i18n.py`、启动检查和树莓派部署）。

- 新建事件时不再选择日期：选中的是今天或更早的日期时建在今天，选中的是将来的日期时到那天才显示，`Created` 仍是实际新建的时间；往日也可以点 “+” / 长按新建（`qml/common/TodoDetailPage.qml`、`qml/common/TodoListPage.qml`、`qml/common/Main.qml`、`web/js/detail-view.js`、`web/js/main-view.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（新建时 `defaultDate` 归一化、`created_at` 是实际时间、未来事件只在当天显示）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的检查项（其中 `web_full_test.py` 的 `expanded` 等旧断言仍会失败，且新建页现在没有日期选择、往日也显示 “+”，旧检查需要改写），以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 无头浏览器里的新建今天/过去/将来、往日 “+” 和长按新建、`Created` 实际时间、将来事件到那天才显示、新建页日期栏隐藏和编辑已有事件仍显示日期，`qmllint`、`test_i18n.py`、启动检查和树莓派部署）。

- 移除事件的开始/结束时间（Date & Time 的 Time 开关、Starts / Ends）（`ctod/common/storage.py`、`ctod/common/model.py`、`ctod/common/sync_merge.py`、`ctod/platform/web/serialize.py`、`ctod/platform/web/api.py`、`qml/common/TodoDetailPage.qml`、`qml/common/TodoDelegate.qml`、`web/js/detail-view.js`、`i18n/ctod_zh_CN.ts` / `.qm` / `ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`tests/common/test_model.py` 导入已删除的 `DAY_START` / `start_time` 无法收集；`tests/common/test_storage.py` 的 `test_start_and_end_time_round_trip_and_validation`、`test_migration_adds_start_and_end_time` 仍用已移除的 `start_time` / `end_time`；`tests/platform/web/test_web_helpers.py` 导入 `start_time` 无法收集；`tests/platform/web/test_web_api.py::test_todo_crud_actions_trash_and_move` 仍断言 DTO 的 `startTime` / `endTime`；同步行与 DTO 不再含开始/结束时间、旧行忽略这两个字段）、`tests/ui/ui_full_test.py` 的 `startTimeLabel` / `endTimeLabel` / `Timed task` / `Span task` 等检查项、以及全量 pytest / 全量 QML 检查；只验证了 Python 存储/模型/同步字段与旧库兼容、真实 QML 窗口（中文）新建与已有事件页无开始/结束时间设置且保存/闹钟正常、Edge 无头浏览器里 Web 新建与已有事件页无 Time/Starts/Ends 且保存成功/闹钟保留、`test_i18n.py`、其余相关测试 54 passed / 12 failed（失败为上述旧断言及 0087098 已记录的旧断言）、启动检查和树莓派 Web 部署。
- 修复桌面版列表滚动到底部后过一会儿自动跳回顶部（`ctod/common/sync.py` 的 `_rows_differ` / `_apply_sync`、`qml/common/TodoListPage.qml` 的 `dayList.restoreContentY` 与 `Connections`、`ARCH.md` / `PLAT.md`）：跳过了单元测试（无变化的同步不调用 `replace_sync_rows` / `reload()`；模型重载后恢复 `contentY`）、`tests/ui/ui_full_test.py` 的滚动检查项、以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口 + 真实 `SyncService` 的 30 行列表滚到底部后无变化同步、完成触发的防抖同步、其他客户端改动拉回并重载后 `contentY` 均保持 1058，旧代码第一次同步后变为 0；`qmllint` 通过；`test_sync.py` 25 passed / 1 failed（上一提交已记录的旧断言）；启动检查）。
- 备注展开/折叠状态只保存在本地、不同步服务器（`ctod/common/sync_merge.py`、`ctod/common/storage.py` 的 `export_rows` / `replace_sync_rows`、`ctod/common/model.py`、`ctod/common/sync.py` 的 `_on_data_changed`、`ctod/platform/web/serialize.py`、`ctod/platform/web/api.py`、`web/js/store.js` 的 `localStorage` `ctod.expanded` / `_applyExpanded`、`web/js/main-view.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`SYNC_FIELDS` 不含 `expanded`、`replace_sync_rows` 保留本机 `expanded`、`_on_data_changed` 忽略只改 `ExpandedRole` 的更新、Web `store.setExpanded` 写 `localStorage` 与 `_applyExpanded`）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的检查项（`web_full_test.py` 的 `server remembers collapsed state` 仍检查 DTO 的 `expanded`，现在会失败）、以及全量 pytest / 全量 QML 检查；现有相关测试新增 3 条因行为改变而失败（`tests/common/test_sync.py::test_coerce_row_defaults_and_validation` 仍断言 `coerce_row` 结果含 `expanded`；`tests/platform/web/test_web_helpers.py::test_todo_dto_expanded_and_locked_from_repository` 和 `tests/platform/web/test_web_api.py::test_todo_crud_actions_trash_and_move` 仍期望 DTO 含 `expanded` / 旧的 `/expanded` 接口）。只验证了真实 `SyncService` + 本地服务器的本机改动保留与多端独立、真实 QML 窗口点击不触发同步且同步后保留、Edge 无头浏览器 `localStorage` 持久化与另一浏览器互不影响、`test_sync.py` / `test_storage.py` / `tests/platform/web` / `test_model.py`、启动检查和树莓派 Web 部署。
- 修复点击事件展开/折叠备注后触发同步、展开状态又被恢复（`ctod/common/sync.py` 的 `_sent_rows` / `_local_rows_changed` / `_apply_sync` / `_finish_sync`、`web/js/store.js` 的 `_pendingExpand` / `setExpanded` / `refresh`、`ARCH.md` / `PLAT.md`）：跳过了单元测试（`SyncService` 同步进行中本机改动保留与后续同步、Web `store.setExpanded` 与过期 `refresh()` 的先后顺序）、`tests/ui/ui_full_test.py` / `tests/ui/web_full_test.py` 的检查项、以及全量 pytest / 全量 QML 检查（只验证了模型 + 真实 `SyncService` 的本机改动保留、真实 QML 窗口点击展开/收起与真实同步、Edge 无头浏览器里过期刷新不覆盖点击结果、`test_sync.py` + `tests/platform/web` 和启动检查；`tests/platform/web` 里失败的 2 条为 0087098 已记录的旧断言）。
- 事件模型调整：UUID、移除日记/地址类型与两个列表、“可完成”开关、顺延不复制（`ctod/common/storage.py` 的 `uuid` / `achievable` 列与 `_migrate_event_types`；`ctod/common/sync_merge.py` 的 `new_uuid` / `legacy_uuid`、SYNC_FIELDS、`coerce_row`、`row_hash`；`ctod/common/model.py` 的 `shown_until` / `shows_on` / `delayed_days`、`AchievableRole` / `LastDayRole`、`roll_repeats`、删除 `carry_over` 和 `TodoFilterModel` 的 `addressView` / `diaryView` / `hideDiary`；`main.py`；`ctod/platform/web/serialize.py` / `api.py` / `contexts.py`；`qml/common/Main.qml` / `TodoListPage.qml` / `TodoDelegate.qml` / `TodoDetailPage.qml`；`web/js/store.js` / `main-view.js` / `detail-view.js` / `app.js`、`web/css/app.css`；翻译；README / ARCH / PLAT）：
  - **因行为改变而失败、未改的用例（34 条，全量 `210 passed / 34 failed`）**：
    - 用到已删除的 `carry_over`：`tests/common/test_model.py` 的 `test_uncompleted_repeating_days_are_carried_over`、`test_repeating_todo_day_by_day_and_period_days`、`test_period_anchor_is_kept_and_reset`、`test_filter_by_day_hides_carried_in_list`、`test_save_copy_and_carry_keep_notes_format`、`test_carry_over_copies_fields_and_marks_original`、`test_carry_over_skips_completed_diary_address_future_and_short_repeats`、`test_restore_carried_record_keeps_original_or_moves_to_today`；`tests/common/test_reminders.py::test_carried_over_days_are_not_reminded`。改为按 `shown_until` 断言（同一个任务在之后每天显示、不生成副本）。
    - 日记/地址类型和两个列表：`test_model.py` 的 `test_diary_is_a_todo_that_cannot_be_completed`、`test_saving_a_diary_drops_alarm_and_repeat`、`test_saving_a_todo_as_diary_clears_its_completion`、`test_diary_view_orders_by_day_and_time`、`test_hide_diary_and_address_views`、`test_address_entries_only_show_in_the_address_view`、`test_an_address_entry_is_a_record_that_cannot_be_completed`；`tests/common/test_storage.py` 的 `test_diary_entries_cannot_be_completed`、`test_turning_a_todo_into_a_diary_clears_its_completion`、`test_diary_rows_are_normalized_when_the_database_is_opened`、`test_address_entries_cannot_be_completed_and_have_no_schedule`、`test_an_address_entry_keeps_its_type`、`test_a_diary_entry_is_not_an_address_entry`；`tests/platform/web/test_web_frontend.py::test_frontend_store_and_views_cover_current_features`（找 `diaryTodos`）、`tests/platform/web/test_web_helpers.py::test_todo_dtos_include_new_fields_and_no_removed_ones`（期望 `diary` 字段）。改为 `achievable` 的用例（不能完成、没有闹钟/重复、迁移、可以改回可完成）。
    - 角色/字段变化（`diary` / `address` 换成 `achievable`、`get()` 多了 `uuid` / `createdAt`）：`test_model.py` 的 `test_loads_existing_rows_and_roles`、`test_save_and_get_round_trip`、`test_set_reminder_changes_only_reminder_fields`；`test_storage.py::test_migrates_db_without_done_column`（没有日期的旧行现在以创建日为日期）。
    - 显示范围和锁定按完成那天：`test_model.py` 的 `test_due_days_marks_days`、`test_day_counts_for_the_progress_bar`（圆点/完成度按显示的天数）、`test_roll_repeats_completed_day`、`test_yearly_repeat_on_february_29`、`test_roll_repeats_keeps_completion_time_and_clears_reopening`（完成那天过去后才移到下一个周期日；当天完成的过期任务不锁定、可以重新打开）。
    - `test_model.py::test_expanded_can_change_on_a_locked_record_without_touching_modified_at` 在改动前（HEAD）就已失败（与日期有关），一并修复。
  - 补单元测试：`legacy_uuid` 稳定、新 uuid 随机、`_migrate_event_types`（diary/address → 不可完成、补日期、补 uuid）、`coerce_row` / `row_hash`（升级前基线不变、旧 diary 行转换、冲突新 uuid）、`shown_until` / `shows_on` / `delayed_days`（未完成、已完成、记录、未来、分钟/小时重复、旧的 carried）、`TodoFilterModel` 跨天显示与 `_set_today` 刷新、`_locked` 按 done_date、`roll_repeats` 的新规则、`save` 的 `achievable`、Web DTO 的 `uuid` / `achievable` / `lastDay`；放 `tests/common/`、`tests/platform/web/`。
  - UI 脚本：`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 里地址列表、日记列表、Ctrl+A / Ctrl+D、日记排序、地址导航、顺延副本与“已顺延”行的检查项都要删掉或改写，并加上“可完成”开关、跨天显示、记录的笔记本图标；ARCH.md「测试与检查」里对这两个脚本覆盖范围的描述同步更新。
  - 未做：全量 QML 检查、用真实账号的桌面 ↔ 服务器同步、部署到服务器；README 里 Web 版没有前一天/今天/后一天按钮（桌面版有）的差异未处理。

- 修复复制表情后面的文字少第一个字、多一个换行（`ctod/common/notes.py` 新增 `text_index`，`NotesEditor.copySelection` / `copyText` 先把 UTF-16 位置换成字符下标；`PLAT.md`）：跳过了单元测试（`text_index` 的 BMP 内外字符、代理对中间的位置、-1；`copyText` / `copySelection` 在表情后、跨行、行尾的选区），放 `tests/common/test_notes.py`；`tests/ui/ui_full_test.py` 的复制检查项；全量 pytest / 全量 QML 检查（只跑了 `test_notes.py` 和该功能的真实窗口检查）。
- 日期标题行的前一天 / 今天 / 后一天按钮（`qml/common/TodoListPage.qml` 的 `showDay()` 和三个按钮、`qml/common/Icon.qml` 新增 `chevronLeft` / `chevronRight` / `today`、翻译、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了 `tests/ui/ui_full_test.py` 的检查项（三个按钮切换日期、今天时“今天”变灰、跨月跨年、日历隐藏时可用、中英文提示）以及全量 pytest / 全量 QML 检查（只验证了该功能、`qmllint`、`test_i18n.py` 和启动检查）。
- Windows 日期视图快捷键 Ctrl+Q（显示/隐藏日历）/ Ctrl+W（显示/隐藏已完成）（`qml/common/Main.qml`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 的快捷键检查项、以及全量 pytest / 全量 QML 检查（只验证了这两个快捷键和启动检查）。
- Web 端移除快捷键（`web/js/app.js`、`web/js/main-view.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了 `tests/ui/web_full_test.py` 的更新（其中 Ctrl+A / Ctrl+D / Ctrl+T / Ctrl+M / Ctrl+E 检查现在会失败，且部分步骤用 Ctrl+T 打开垃圾箱需改为通过菜单/按钮），以及全量 pytest / 全量 QML 检查（只验证了 Web 端不再响应 Ctrl 快捷键、Esc 仍可关闭弹窗和返回）。
- 图片全屏查看支持 Esc 退出（`qml/common/Main.qml` 的 `imageViewer` 增加 `focus: true` 和 `closePolicy: Popup.CloseOnEscape`；Web 端已有 Esc 监听未改代码；`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的图片查看器 Esc 关闭检查项、以及全量验证（只验证了 Esc 关闭图片查看器且不影响详细信息页/日期视图、`qmllint` 和启动检查）。
- 备注工具栏 Pattern 固定文字（`ctod/common/patterns.py`、`main.py`、`qml/common/Main.qml`、`qml/common/TodoDetailPage.qml`、`qml/common/Icon.qml`、`ctod/platform/web/accounts.py`、`api.py`、`web/js/store.js`、`dialog.js`、`detail-view.js`、`icons.js`、`web/css/app.css`、`i18n/ctod_zh_CN.ts`/`.qm`/`ctod/common/translations_rc.py`、`web/i18n-web.json`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`patterns.py`、`accounts` 的固定文字表、`/api/v1/patterns` 接口）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的 Pattern 检查项、以及全量 pytest / 全量 QML 检查（只验证了真实窗口和 Edge 浏览器里的固定文字列表、添加、插入、长按编辑/删除和持久化，以及相关平台测试和启动检查）。
- 备注固定文字随账号保存、同步和去重（`ctod/common/patterns.py`、`ctod/common/sync.py`、`main.py`、`ctod/platform/web/accounts.py`、`api.py`、`web/js/store.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`dedupe_patterns` / `merge_synced_patterns`、`SyncService` 的固定文字同步、`accounts.get_patterns` / `/api/v1/patterns` 去重）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的同步/去重检查项、以及全量 pytest / 全量 QML 检查（只验证了本地 `web_server.py` + 真实 `SyncService`/`PatternStore` 的双向同步与去重、Edge 无头浏览器里的 Web 端刷新、相关测试、启动检查和树莓派部署）。
- 标题也加上备注工具栏（不含链接按钮）（`qml/common/TodoDetailPage.qml`、`web/js/detail-view.js`、`web/js/dialog.js`、`web/css/app.css`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的标题工具栏检查项、以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 浏览器里的标题工具栏数字/图标/固定文字插入、选区替换、只读隐藏、保存、`qmllint`、相关测试、启动检查和树莓派部署）。
- “•••”菜单“关于”上方添加搜索（`ctod/common/search.py`、`ctod/common/model.py`、`qml/common/TodoListPage.qml`、`web/js/main-view.js`、`web/js/search.js`、`web/js/search-view.js`、`web/css/app.css`、`web/i18n-web.json`、`i18n/ctod_zh_CN.ts`/`.qm`/`ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`search.py`、`TodoListModel.search`、`web/js/search.js`）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的搜索检查项（`tests/ui/web_full_test.py` 的菜单项列表检查还需加入“Search…”）、以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 浏览器里的菜单顺序、标题/备注匹配、片段显示、无匹配提示、点击结果打开详细信息、`qmllint`、相关测试、启动检查和树莓派部署）。
- 农历后面显示服务器连接状态（`qml/common/TodoListPage.qml`、`web/js/api.js`、`web/js/store.js`、`web/js/main-view.js`、`web/css/app.css`、`web/i18n-web.json`、`i18n/ctod_zh_CN.ts`/`.qm`/`ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的服务器状态检查项、以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口的连接状态切换、Edge 浏览器里的在线/离线状态切换、`qmllint`、相关测试、启动检查和树莓派部署）。
- 调整未展开备注的事件行间距（`qml/common/TodoDelegate.qml`、`web/js/main-view.js`、`web/css/app.css`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的间距检查项、以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口里折叠行的高度/padding、Edge 浏览器里的 computed padding、`qmllint` 和启动检查）。
- 移除日历下面最左侧的阳历和阴历日期显示（`qml/common/TodoListPage.qml`、`web/js/main-view.js`、`web/css/app.css`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的日期标题检查项（`ui_full_test.py` 还在检查 `dayTitle` / `dayLunar`），以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 浏览器里的日期文字移除、连接状态保留、日历农历保留、`qmllint`、启动检查和树莓派部署）。
- Web 日历宽度铺满屏幕（`web/js/calendar.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/web_full_test.py` 的日历宽度检查项、以及全量 pytest / 全量 QML 检查（只验证了 390×844 和 390×700 手机视口下的网格宽度/列宽/行高/标题宽度、截图核对、启动检查和树莓派部署）。
- 把服务器连接状态移到顶部标题栏与 “•••” 同一行的最左侧（`qml/common/TodoListPage.qml`、`web/js/main-view.js`、`web/css/app.css`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的服务器状态位置检查项、以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 浏览器里的顶栏位置、中心对齐、日历下方移除、离线/在线状态更新、`qmllint`、启动检查和树莓派部署）。
- 网络连接状态只在主页面显示（`qml/common/TodoListPage.qml`、`web/js/main-view.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的服务器状态显示范围检查项、以及全量 pytest / 全量 QML 检查（只验证了真实 QML 窗口和 Edge 浏览器里主页面显示、地址列表/日记列表隐藏、返回主页面重新显示、`qmllint`、启动检查和树莓派部署）。
- 高德地图 Key 随账号保存并同步（`ctod/common/amap.py`、`ctod/common/sync.py`、`main.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`AmapService.credentialsChanged`、`SyncService` 的高德凭据同步与基线哈希）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的相关检查项、以及全量 pytest / 全量 QML 检查（只验证了本地 `web_server.py` + 真实 `SyncService`/`AmapService` 的上传/下拉/冲突/基线/重建、相关测试、启动检查和树莓派部署）。
- Web 全界面在 iOS Web App 禁用页面缩放手势（`web/index.html`、`web/css/app.css`、`web/js/app.js`、`web/js/main-view.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/web_full_test.py` 的触摸手势检查项、以及全量 pytest / 全量 QML 检查（只验证了 Edge 无头移动视口里登录页、主界面、地址/日记列表、详情、搜索、垃圾箱和弹窗的 `touch-action`、`gesturestart`/`gesturechange` 拦截、真实触摸上下滚动、地图选点 `touch-action: none`，以及 `tests/platform/web/test_web_frontend.py`；真实 iPhone / iPad Safari Web App 未验证）。
- 所有页面的返回 ✕ 移到右侧（`qml/common/TodoDetailPage.qml`、`Main.qml`、`MapPicker.qml`、`web/js/trash-view.js`、`search-view.js`、`detail-view.js`、`map.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的按钮位置检查项、以及全量 pytest；只验证了 Windows 真实窗口坐标、`qmllint` 和 Edge 无头移动视口里的 Web 按钮坐标及点击。
- Web 左侧向右滑动返回手势（`web/js/app.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/web_full_test.py` 的手势检查项、以及全量 pytest；只验证了 Edge 无头移动视口里地址/日记列表、搜索、垃圾箱、对话框、详情、地图选点、图片查看器的滑动返回，以及左滑和区域外不触发。
- 主界面和日记列表不再显示事件左侧的时间（`qml/common/TodoDelegate.qml`、`qml/common/TodoListPage.qml`、`web/js/main-view.js`、`web/css/app.css`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的相关检查项（其中 `ui_full_test.py` 仍在检查日期视图 `startTimeLabel` / `endTimeLabel`，`web_full_test.py` 仍在检查 `.time-end` 的 `00:00`，这些用例现在会失败），以及全量 pytest / 全量 QML 检查（只验证了 Windows 真实窗口和 Edge 无头移动视口里的日期视图无左列、日记列表只显示日期、`qmllint`、启动检查和树莓派部署）。
- 桌面版通过 HTTP 80 登录自动升级到 HTTPS（`ctod/common/sync.py` 的 `_adopt_final_url`、Nginx 端口 80 改为 308 跳转、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`build_base_url` / `SyncService` 重定向后保存 `https://` 和 `443` 的用例）、`tests/ui/ui_full_test.py` 的登录检查项、以及全量 pytest；只验证了 Qt 跟随 308 的登录请求、真实 `SyncService` 登录后地址保存，以及相关 42 项测试。
- Windows 标题和备注一次退格删除完整 emoji（`qml/common/TodoDetailPage.qml` 的 `deleteEmojiCluster` 等、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 的相关按键检查项、以及全量 pytest / 全量 QML 检查（只验证了 Windows 真实 QML 窗口里标题和备注的 1️⃣、❤️ 一次 Backspace/Delete 删除、普通字符与单码点 emoji 退格正常、`qmllint` 和启动检查）。
- 主界面服务器连接状态改为可点击按钮（`qml/common/TodoListPage.qml`、`web/js/main-view.js`、`web/js/store.js`、`web/css/app.css`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的状态按钮检查项、以及全量 pytest / 全量 QML 检查（只验证了 Windows 真实 QML 窗口与 Edge 无头移动视口里的按钮样式、点击同步/刷新/Syncing… 状态与离线提示、`qmllint` 和启动检查）。
- Web 端从后台恢复后自动刷新（`web/js/store.js`、`web/js/app.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/web_full_test.py` 的轮询/恢复检查项、以及全量 pytest；只验证了 Edge 无头移动视口里 `focus`、`pageshow`、`pointerdown`、`visibilityState=hidden` 下定时器的自动刷新，以及相关静态测试和树莓派部署。
- 主界面展开备注下面的多个记录时间分行显示（`qml/common/TodoDelegate.qml`、`web/js/main-view.js`、`web/css/app.css`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试、`tests/ui/ui_full_test.py` 的历史记录检查项（仍按 `split("  ")` 断言三行，现在会失败）以及全量 pytest / 全量 QML 检查（只验证了 Windows 真实 QML 窗口和 Edge 无头移动视口里的 `historyLabel` 换行与高度、`qmllint`、启动检查和树莓派部署）。
- 事件历史只显示 Created / Modified，完成/重新打开计入 Modified（`ctod/common/model.py`、`qml/common/TodoDelegate.qml`、`web/js/main-view.js`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试更新（`tests/common/test_model.py::test_expanded_can_change_on_a_locked_record_without_touching_modified_at` 仍断言 `setDone` 后 `modified_at is None`，现在会失败）、`tests/ui/ui_full_test.py` 的历史记录检查项（仍检查 Completed 等三行，现在会失败）、以及全量 pytest / 全量 QML 检查（只验证了 Windows 真实 QML 窗口和 Edge 无头移动视口里的只显示两行、完成/重新打开更新 Modified、`qmllint` 和相关测试）。

- 事件历史增加 Completed / Delayed N times 且 Modified 只在真正修改过时显示，顺延按次累计并完成后清零，搜索结果显示同样属性（`ctod/common/storage.py`、`ctod/common/model.py`、`ctod/common/sync_merge.py`、`ctod/platform/web/serialize.py`、`qml/common/TodoDelegate.qml`、`qml/common/TodoListPage.qml`、`web/js/history.js`、`web/js/main-view.js`、`web/js/search-view.js`、`web/css/app.css`、`i18n/ctod_zh_CN.ts`/`.qm`/`ctod/common/translations_rc.py`、`web/i18n-web.json`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`delay_times` 存储/迁移/同步、DelayTimesRole / HasModifiedRole、carry_over 顺延计数与完成清零、search 返回属性、DTO 的 `hasModified` / `delayTimes`）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的历史记录/顺延/搜索属性检查项、以及全量 pytest / 全量 QML 检查；现有相关测试有 3 条因行为改变而失败（`tests/common/test_model.py::test_loads_existing_rows_and_roles` 角色集合缺少新增的 delayTimes / hasModified，`test_expanded_can_change_on_a_locked_record_without_touching_modified_at` 仍断言完成不改 modified_at，`test_carry_over_copies_fields_and_marks_original` 仍断言顺延副本 modified_at 为 None）。只验证了模型顺延与重复任务清零、存储迁移和同步字段往返、真实 QML 窗口（中英文）与 Edge 无头移动视口里的历史/搜索属性、`qmllint`、相关测试、启动检查、树莓派 HTTPS 部署。