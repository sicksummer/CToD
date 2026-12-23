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
- 测试基线写在这里，用例数变化时更新：目前 `251 passed`（全部通过）。

## 5. 快速模式待补清单

快速模式每次改动后在这里追加一条（功能、改动的文件、跳过了什么）；全流程模式补齐后删除对应条目（见第 1 节）。
- 同步结果摘要增加垃圾箱、标题固定文字（Pattern）和高德 Key 的独立状态（`ctod/common/sync.py`、`qml/common/TodoListPage.qml`、`web/js/store.js`、`web/js/main-view.js`、`web/i18n-web.json`、`i18n/ctod_zh_CN.ts` / `.qm`、`ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`syncDetails` 的垃圾箱/固定文字/高德 Key 双向计数、基线 `trash`、本地改动红色标记包含 patterns/amap、Web `_syncSummary` 的 trash/patterns/amap 变化与 settings 拉取）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的三种新摘要图标与中文提示检查项；只验证了全量 `pytest`（251 passed）、全部 QML `qmllint`、本地服务器 + 真实 `SyncService` / `PatternStore` / `AmapService` 的桌面双向同步计数、Edge 无头移动视口里 Web 的三种摘要、现有两份 UI 脚本回归和树莓派 Web 部署。
- 主界面显示选中日期并为 Web 端增加日期切换（`qml/common/TodoListPage.qml`、`web/js/main-view.js`、`web/js/icons.js`、`web/css/app.css`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（日期标签格式、`_shiftDay`、今天按钮禁用和隐藏日历切换）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的选中日期显示与日期切换检查项；只验证了全量 `pytest`（251 passed）、全部 QML `qmllint`、真实 QML 窗口的日期标签和前一天/今天/后一天切换、Edge 无头移动视口的 Web 日期切换/跨年补零/隐藏日历/360px 布局、现有两份 UI 脚本回归和树莓派 Web 部署。
- 桌面版快捷键调整：移除 Ctrl+M，新增 Ctrl+F 打开搜索、Ctrl+N 等同右下角 “+”、Ctrl+D 删除鼠标悬停的事件并弹出确认（`qml/common/Main.qml`、`qml/common/TodoListPage.qml`、`README.md` / `ARCH.md` / `PLAT.md`；按用户要求 Web 端不提供这些快捷键）：跳过了单元测试（`deleteHovered` / `addNew` / `openSearch`、快捷键在日期视图外不触发）、`tests/ui/ui_full_test.py` 的快捷键检查项更新；现有 `tests/ui/ui_full_test.py en` 因行为改变失败 3 条：`Ctrl+Q toggles calendar`、`Ctrl+W hides completed todos`、`Ctrl+T opens trash`（拖动测试后鼠标仍悬停在行上，旧的 `Ctrl+A and Ctrl+D do nothing` 步骤现在会打开删除确认框，阻止后续快捷键；全流程模式需在该步骤前把鼠标移出行或改为先取消/确认删除确认框，并补 Ctrl+F/N/D、Ctrl+M 移除的检查）；只验证了全量 `pytest`（251 passed）、全部 QML `qmllint`、真实 QML 窗口里的 Ctrl+F/N/D/M 行为和现有 UI 脚本其余 172 项。
- 移除桌面版 Ctrl+T 打开垃圾箱快捷键（`qml/common/Main.qml` 去掉 `trashShortcut`，保留 `showView("trash")`；`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试和 `tests/ui/ui_full_test.py` 的快捷键检查项更新；现有 `tests/ui/ui_full_test.py en` 仍为 `172 passed, 3 failed`（`Ctrl+T opens trash` 现在是已移除功能的旧断言；`Ctrl+Q toggles calendar`、`Ctrl+W hides completed todos` 仍因前面的 Ctrl+D 旧步骤在悬停行上打开删除确认框所阻止，和上一条一起在全流程模式修复）；只验证了全量 `pytest`（251 passed）、`Main.qml` 的 `qmllint` 和真实 QML 窗口里 Ctrl+T 不再打开垃圾箱、Ctrl+F 打开搜索、Ctrl+M 无效、`showView("trash")` 仍可用。
- 搜索默认展开全部事件信息、高亮匹配处、历史最后一行显示 UUID（不参与匹配）、点击结果打开详情并在关闭详情后回到原搜索状态（`ctod/common/model.py`、`qml/common/TodoListPage.qml`、`web/js/search.js`、`web/js/search-view.js`、`web/js/main-view.js`、`web/js/app.js`、`web/js/detail-view.js`、`web/css/app.css`、`i18n/ctod_zh_CN.ts` / `.qm` / `ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`_highlight_escaped` / `notes_rich_text` 高亮的转义和多次匹配、`TodoListModel.search` 的新字段与 uuid 不匹配、`openSearchResult` / `resumeSearch`、Web `appendHighlighted` / `openSearch(initialQuery)` / `onClose` 恢复）、`tests/ui/ui_full_test.py` 和 `tests/ui/web_full_test.py` 的搜索结果完整信息/高亮/UUID/只读与可编辑/返回搜索检查项；只验证了真实 QML 窗口和 Edge 无头移动视口里的完整搜索流程、全量 `pytest`（251 passed）、全部 QML `qmllint`、现有 Web UI 脚本（111 passed）、现有桌面 UI 脚本（172 passed / 3 failed，仍是之前的 Ctrl+Q/W/T 旧断言问题）和树莓派 Web 部署。
- 搜索结果改为与日期视图相同的行（单击标题显示/隐藏，左滑 Edit（往日已完成不显示）/ Copy to / View / Delete），View 只读打开详细信息并在左上角提供 Edit / Copy to（`qml/common/TodoListPage.qml`、`qml/common/TodoDelegate.qml`、`qml/common/TodoDetailPage.qml`、`qml/common/Main.qml`、新增 `qml/common/CopyDialog.qml`、`pysidedeploy.spec`、`ctod/common/model.py`、`web/js/main-view.js`、`web/js/search-view.js`、`web/js/search.js`、`web/js/detail-view.js`、`web/js/app.js`、`web/css/app.css`、`i18n/ctod_zh_CN.ts` / `.qm` / `ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`TodoListModel.search` 新增的 notes/images/carried/reopenedAt/conflict 字段）、`tests/ui/ui_full_test.py` 的搜索行/左滑操作/View 只读详情/Edit/Copy to 检查项，以及 `tests/ui/web_full_test.py` 的搜索步骤（仍查找已移除的 `.search-result` / `.search-result-title` / `.search-result-snippet` / `.search-result-history`，点击结果打开详情的旧行为也已改为单击显示/隐藏，现为 108 passed / 1 failed，全流程模式需改为检查 `.search-list .row-wrap.search-row`、左滑操作和 `.header-actions`）；只验证了真实 QML 窗口（中英文各 31 项）和 Edge 无头移动视口（21 项）里的完整流程、全量 `pytest`（251 passed）、改过的 QML `qmllint`、`main.py` 隔离启动和现有两份 UI 脚本回归。
- 桌面版最大化（横宽窗口）时月历只占约 40% 高度、搜索窗口与主窗口一样大、桌面和 Web 搜索显示匹配数量（`qml/common/TodoListPage.qml`、`web/js/search-view.js`、`web/css/app.css`、`i18n/ctod_zh_CN.ts` / `.qm` / `ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了 `tests/ui/ui_full_test.py`（横宽窗口的月历高度、搜索窗口大小与 `searchCount`）和 `tests/ui/web_full_test.py`（`.search-count`）的检查项；只验证了真实 QML 窗口的尺寸测量与搜索数量（中英文）、Edge 无头视口的 Web 数量、全量 `pytest`（251 passed）、`qmllint`、`main.py` 隔离启动和现有桌面 UI 脚本回归。
- 搜索标签筛选（All / 可完成 / 不可完成 / 今天 / 过去 / 将来 / 已完成 / 未完成 / 位置 / 重复 / 闹钟 / 备注 / 图片，默认全选，“或”的关系）（`ctod/common/search.py`、`ctod/common/model.py`、`qml/common/TodoListPage.qml`、`web/js/search.js`、`web/js/search-view.js`、`web/js/main-view.js`、`web/js/app.js`、`web/css/app.css`、`i18n/ctod_zh_CN.ts` / `.qm` / `ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`event_tags` 各标签的边界：顺延到今天、无日期、不可完成的重复/闹钟、只有图片的备注；`TodoListModel.search` 的 `tags`）和两份 UI 脚本的标签检查项；只验证了真实 QML 窗口（中英文各 14 项）、Edge 无头视口的 Web 筛选、全量 `pytest`（251 passed）、`qmllint` 和 `main.py` 隔离启动。
- 桌面版搜索结果鼠标悬停 + Ctrl+D 删除（`qml/common/TodoListPage.qml`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了 `tests/ui/ui_full_test.py` 的搜索 Ctrl+D 检查项（悬停删除、无悬停无反应、取消保留、关闭搜索后日期视图 Ctrl+D 仍可用）；只验证了真实 QML 窗口（中英文各 8 项）、`qmllint`、现有桌面 UI 脚本回归和 `main.py` 隔离启动。
- 搜索新增 In title / 标题中 标签（`ctod/common/search.py`、`ctod/common/model.py`、`qml/common/TodoListPage.qml`、`web/js/search.js`、`web/js/search-view.js`、`i18n/ctod_zh_CN.ts` / `.qm` / `ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了单元测试（`title_matches`、`TodoListModel.search` 的 `inTitle` 标签）和两份 UI 脚本的检查项；只验证了真实 QML 窗口（中英文各 6 项）、Edge 无头视口（6 项）、全量 `pytest`（251 passed）、`qmllint` 和 `main.py` 隔离启动。
- 桌面版搜索右上角 ✕ 关闭和 Esc 关闭（`qml/common/TodoListPage.qml`、`i18n/ctod_zh_CN.ts` / `.qm` / `ctod/common/translations_rc.py`、`README.md` / `ARCH.md` / `PLAT.md`）：跳过了 `tests/ui/ui_full_test.py` 的检查项（✕ 位置、Esc 关闭、上层弹窗先关闭）；只验证了真实 QML 窗口（中英文各 10 项）、Web 端复核（3 项）、`qmllint`、`test_i18n.py` 和 `main.py` 隔离启动。
