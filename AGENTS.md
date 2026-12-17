# 仓库约定（给 AI 助手和贡献者）

文档分三份：[README.md](README.md) 只写**使用说明**，[ARCH.md](ARCH.md) 写架构（模块、目录结构、数据存储、开发环境与测试、多语言流程），[PLAT.md](PLAT.md) 写平台相关的实现、约束、打包步骤和验证状态。本文件只规定**怎么改**；与这三份文档冲突时以文档为准，并把过期的内容改掉。

## 1. 工作模式（先确定模式再动手）

用户在请求里声明模式；**没有声明时按快速模式**。**模式和平台都只对当次请求有效**：某次请求声明了 full 模式或指定了平台，只在那一次生效；下一次请求没有重新声明，就回到快速模式、所有平台（common）。不要沿用上一次请求的模式或平台。

**适用平台**：用户没有声明平台时，功能的变更**针对所有平台**（Windows / Android / iOS）：实现放在共用代码（`ctod/common/`、`qml/common/`），必须照顾到各平台的差异（如手机上全屏、没有鼠标悬停、没有托盘）。只有用户明确指定了平台（如“Windows 增加……”）时，才只在该平台实现：代码放 `ctod/platform/<平台>/`、`qml/platform/<平台>/`，其他平台的行为保持不变。验证方式不受影响，仍按第 4 节优先在 Windows 上验证。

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
- **改完就提交到本地**：每次改动（代码、文档、翻译等）完成并验证后，用 `git add` 加入**本次**更改、新增、删除的文件（删除的文件也要 add，或用 `git add -A <路径>`；不要顺带加入与本次无关的改动或临时文件），再 `git commit` 提交到本地仓库（只提交，不 push）。提交说明只用一行简单写清改了什么，如 `git commit -m "fix xxx"`、`git commit -m "calendar: light gray line between week rows"`；**不写与 AI 助手 / AGENTS 相关的内容**（不加 `Co-authored-by` 之类的尾注，不提 Copilot、AGENTS.md）。一次请求一个 commit；改动没有完成或验证失败时不提交，先在回复里说明。

## 3. 架构与跨平台（Windows / Android / iOS 都必须能跑）

- 只用标准库、QtQuick 和**纯 Python** 第三方包（iOS 打包不能处理 C 扩展）；数据目录用 `QStandardPaths`；翻译内嵌在 `ctod/common/translations_rc.py`。
- 源码按 common / platform 组织（见 ARCH.md「目录结构」）：共用代码放 `ctod/common/`、`qml/common/`；平台相关代码放 `ctod/platform/<windows|ios|android>/`、`qml/platform/<平台>/`（Android 的 Java 在 `ctod/platform/android/java/`）；浏览器版的服务端在 `ctod/platform/web/`、前端静态文件在 `web/`，入口是 `web_server.py`，复用 `ctod/common/` 的模型，HTTP 层用 Python 标准库（不依赖 QtHttpServer）。共用代码只通过 `ctod.platform`（`__init__.py`）使用平台代码。测试按同样的方式放在 `tests/common/`、`tests/platform/<平台>/`。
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
- 测试基线写在这里，用例数变化时更新：目前 `165 passed / 4 failed`。这 4 条是历史遗留，**不要**为了让它们通过去改代码或用例：`tests/common/test_model.py` 的 3 条（角色/字段的旧期望值）和 `tests/common/test_reminders.py::test_add_update_done_remove_keep_schedule_in_sync`（写死了已过去的日期）。

## 5. 快速模式待补清单

快速模式每次改动后在这里追加一条（功能、改动的文件、跳过了什么）；全流程模式补齐后删除对应条目（见第 1 节）。UI 全功能测试脚本还没有，第一次全流程模式创建它时要覆盖下面所有条目和已有的主要功能。

- 移除列表视图/地址视图，地址条目移到 “••• → 地址列表”（`qml/common/TodoListPage.qml`、`qml/common/Main.qml`、`main.py`）：UI 脚本检查项（启动即日期视图、打开/关闭地址列表、Esc 返回、地址列表里 “+” 新建地址条目、筛选只有未完成/拖延/日记）。
- 源码按 common / platform 重组、`todo` 改名为 `ctod`（全部源码、测试、`deploy.sh`、`pysidedeploy.spec`）：UI 脚本检查项（托盘从 `qml/platform/windows` 加载）；Android / iOS 打包未验证（只有用户要求真机验证时才做）。
- Windows 主窗口大小记忆（`ctod/platform/windows/window_size.py`、`main.py`）：单元测试（`saved_size` 的读出/限制屏幕/最小值/格式错误，`WindowSizeKeeper` 只记普通状态的大小、退出时保存），放 `tests/platform/windows/`；UI 脚本检查项（改变大小后重启按该大小打开）。
- 日期视图隐藏/显示日历按钮（`qml/common/TodoListPage.qml`、`qml/common/Icon.qml`）：UI 脚本检查项（点按钮隐藏日历、列表变高、再点恢复，中英文提示）。
- 移除座右铭（`qml/common/TodoListPage.qml`、`qml/common/Main.qml`、`main.py`，删除 `ctod/common/prefs.py` 和 `tests/common/test_prefs.py`）：UI 脚本检查项（“•••” 菜单里没有座右铭、日历紧贴标题栏）。
- 日期视图取消按时间排序，恢复手工顺序和长按拖动（`main.py` 不再设 `dayFilter.byTime`，`qml/common/TodoListPage.qml` 的 `reorderable`）：`TodoFilterModel.byTime`（`ctod/common/model.py`）已无人使用，删掉这段代码和它的单元测试 `tests/common/test_model.py::test_date_view_orders_by_time`；UI 脚本检查项（日期视图按创建顺序排列、长按拖动排序并保存、改时间后位置不变、时间列仍显示开始/结束时间）。
- 列表行展开/折叠（展开状态见下一行）、状态图标移到“创建于 …”左边且只读，折叠后有备注时显示备注图标（`qml/common/TodoDelegate.qml`、`qml/common/TodoListPage.qml`、`qml/common/Icon.qml`，删除 `qml/common/ReminderPopup.qml`）：`TodoListModel` 的 `NotesHtmlRole`（单行预览）已无界面使用（`AmapService.navigate` 已有入口：地址列表行右侧的导航箭头），决定是否删除，并同步 `tests/common/test_model.py`；UI 脚本检查项（展开/折叠、点行或点图标折叠、折叠时备注图标只在有备注时出现、图标不弹出菜单/窗口）。
- 列表行按备注决定默认展开、单击切换并记住（`ctod/common/storage.py` 新增 `expanded` 列和 `set_expanded`，`ctod/common/model.py` 新增 `ExpandedRole` / `setExpanded`，`qml/common/TodoDelegate.qml` 的 `expanded` 改为模型角色 + `expandToggled` 信号，`qml/common/TodoListPage.qml` 接 `onExpandToggled`）：补单元测试（`expanded` 列的迁移与读写（NULL → 按备注）、`ExpandedRole` 的默认值、`setExpanded` 对锁定记录也生效且不改修改时间、`save`/`copyTo` 保留或重置该状态），放 `tests/common/`；UI 脚本检查项（没备注的行默认只显示标题、有备注的行默认展开、点行切换、重启后保持、日记/地址列表同样如此）。
- 移除“今天/之前/未来”（`qml/common/TodoDelegate.qml` 去掉标签和 timeTag，往日锁定改为直接比较日期）：模型里的筛选条件 `today` / `earlier` / `future`（`ctod/common/model.py` 的 `FILTERS`、`_meets`，以及只按日期判断日记的注释）也要删掉，同步 `tests/common/test_model.py` 中 `test_filter_by_time`、`test_filter_by_several_conditions`、`test_diary_days_and_diary_filter`、`test_address_entries_only_show_in_the_address_view` 中用到这些条件的部分；UI 脚本检查项（行上没有今天/之前/未来标签，往日已完成任务仍锁定）。
- 移除优先级（`qml/common/TodoDelegate.qml` 去掉旗子图标，`qml/common/TodoDetailPage.qml` 去掉“优先级”一栏和 `priority` 字段，`qml/common/Icon.qml` 去掉 `flag`）：数据层还保留优先级（`ctod/common/storage.py` 的 `priority` 列、`PRIORITY_*` 常量和旧版“紧急”转紧急优先级的迁移，`ctod/common/model.py` 的 `PriorityRole`、`setPriority`、`save`/`get`/复制/重复滚动里的 priority），删掉它们并同步 `tests/common/test_model.py`、`tests/common/test_storage.py` 中的相关用例；UI 脚本检查项（行上没有旗子、详细信息页没有优先级、保存不报错）。
- 移除“拖延 N 天”标签和“拖延”筛选（`qml/common/TodoDelegate.qml` 去掉 delayTag/delayDays/delayColor，`qml/common/TodoListPage.qml` 的筛选只剩未完成、日记）：数据层还保留拖延逻辑（`ctod/common/model.py` 的 `delay_days`、`DelayDaysRole`、筛选条件 `delayed`，以及重复滚动里累加/清零的 `missed_days`；`ctod/common/storage.py` 的 `missed_days` 列），删掉它们并同步 `tests/common/test_model.py`、`tests/common/test_storage.py` 中的相关用例；UI 脚本检查项（过期未完成任务没有拖延标签、筛选里没有拖延）。
- 日记列表与修改时间（`ctod/common/storage.py` 新增 `modified_at` 列和 `set_modified`，`ctod/common/model.py` 新增 `ModifiedAtRole`、`TodoFilterModel.diaryView` / `hideDiary`，`main.py`、`qml/common/Main.qml`、`qml/common/TodoListPage.qml`、`qml/common/TodoDelegate.qml`、`qml/common/TodoDetailPage.qml`、`qml/common/CalendarPicker.qml` 去掉日记小蓝点）：补单元测试（`modified_at` 的迁移与读写、`save` 有改动才记录修改时间、`diaryView` 只留日记且不分日期、`hideDiary` 不含日记），放 `tests/common/`；`TodoListModel.diaryDays` 和筛选条件 `diary` 界面上已不用，决定删除并同步 `tests/common/test_model.py` 的 `test_diary_days_and_diary_filter`；日期视图的筛选只剩“未完成”一个条件，“多选…”窗口是否还需要（已随筛选菜单一起移除）；UI 脚本检查项（日期视图无日记、无小蓝点，日记列表打开/关闭/新建、日期列，创建于后面有修改于、编辑后更新）。
- 行底部时间与状态图标（`qml/common/TodoDelegate.qml`：创建/完成（或重新打开）/修改时间都显示；闹钟、重复图标只在设置了时显示且为蓝色，去掉按类型/状态变色和带斜杠的闹钟；`qml/common/Icon.qml` 去掉 `alarmOff`）：UI 脚本检查项（无闹钟/重复时不显示图标、有时为蓝色，已完成的行同时有创建于、完成于、修改于）。
- 日记类型固定、日记只有日期（任意一天）、日记列表按日记日期倒序（`ctod/common/model.py` 的 `TodoFilterModel._key`/`_sorted`，`diaryView` 切换改为重置；`qml/common/TodoDetailPage.qml`、`qml/common/TodoDelegate.qml`、`qml/common/TodoListPage.qml`）：补单元测试（`diaryView` 按日记日期最新在前、同一天按显示时间（当天写的为创建时分，否则 00:00）再按创建时间和 id 倒序、新增/改日期后插到正确位置），放 `tests/common/`；UI 脚本检查项（日记列表 “+” 新建页无类型开关、只有日期一行且可选过去/将来、编辑日记同样如此、普通任务转日记后隐藏、左列为日记的年月日和时间（当天写的为创建时分，否则 00:00）、底部为实际创建/修改时间、日记列表不能拖动）。
- 移除 “••• → 筛选”，日期标题行新增“隐藏已完成”按钮（`qml/common/TodoListPage.qml` 去掉筛选菜单、筛选条和“多选…”窗口，按钮切换 `dayFilter.showCompleted`；`qml/common/Icon.qml` 新增 `doneAll`）：`TodoFilterModel` 的 `filters` / `matchAll` / `filterOnly` / `FILTERS` / `_meets`（`ctod/common/model.py`）界面上已全部不用，删掉并同步 `tests/common/test_model.py` 中用到它们的用例（`test_filter_by_time`、`test_filter_by_several_conditions`、`test_diary_days_and_diary_filter` 等），与上面“今天/之前/未来”“拖延”“日记筛选”的待补项一并处理；UI 脚本检查项（菜单里没有筛选、按钮在日历按钮左边、点后隐藏/显示已完成、隐藏时完成任务约 0.7 秒后消失）。
- 往日未完成任务自动顺延到今天（`ctod/common/model.py` 的 `carry_over`、`_refresh`、`start_time` 的 09:00 规则（`DAY_START`）、`_locked` 包括已顺延、`restore` 恢复到今天时改写创建时间；`ctod/common/storage.py` 的 `set_created`、`set_carried`；`main.py` 的 `new_day`；`qml/common/TodoDelegate.qml` 垃圾箱图标和左滑动作、`qml/common/Icon.qml` 用 `delete` 替换 `redo`、`qml/common/TodoDetailPage.qml` 时间提示）：补单元测试（`carry_over` 复制的字段、创建时间为今天 09:00 且无修改时间、开始/结束时间清空、原任务已顺延、再次运行不重复、跳过已完成/重复/日记/地址/今天及以后；`start_time` 的 09:00 规则；已顺延不能完成/保存；`restore` 到原日期保持原样、到今天改写创建时间并取消已顺延；`set_created`/`set_carried`），放 `tests/common/`；检查重复任务留下的已顺延记录现在也锁定是否影响已有用例；UI 脚本检查项（往日已顺延行的垃圾箱图标、圆点不可点、左滑只有复制/删除，今天的副本左边 09:00、创建于今天 09:00，过 0 点后自动顺延）。
- 重复任务未完成时逐日顺延（`ctod/common/model.py`：`roll_repeats` 只处理已完成的每 N 天/每年任务并按 `period_anchor` 移到下一个周期日，`carry_over` 也顺延这些重复任务（副本带规则和周期起始日、原任务去掉重复），`_with_schedule` 在 `repeat_from` 中保留周期起始日）：**因行为改变而失败、未改的用例**：`tests/common/test_model.py::test_roll_repeats_missed_days_are_carried`、`tests/common/test_model.py::test_filter_by_day_hides_carried_in_list`、`tests/common/test_reminders.py::test_carried_over_days_are_not_reminded`（都期望 `roll_repeats` 给未完成的重复任务留“已顺延”副本，现在由 `carry_over` 完成，要改为先 `roll_repeats` 再 `carry_over` 并按新行为断言）；重复任务的 `missed_days` 不再累加（界面上已不用，见上面“拖延”条目）；补单元测试（`period_anchor`/`repeat_from` 的保留与重置、逐日顺延、周期日以顺延的副本为准、完成后按起始日移到下一个周期日、每年重复的 2 月 29 日）；UI 脚本检查项（同 PLAT.md 中的例子）。基线暂为 `162 passed / 7 failed`。
- `./deploy.sh android --install`（`deploy.sh`、`.gitignore`、`ARCH.md` 的目录结构、`PLAT.md` 的打包段落与验证状态）：Windows Git Bash 里打包 + 装机的 aarch64 debug 流程已实际跑通；`--arch x86_64`、`--release`、macOS 宿主、`.deploy.local` 之外的自定义 adb 位置**未验证**（打包脚本本身没有单元测试 / UI 脚本覆盖，只有本次手工验证）。
- 地址列表的导航箭头（`qml/common/TodoDelegate.qml` 的 `navigable` / `navigateRequested`、`qml/common/TodoListPage.qml` 的 `navigate()`、`ctod/common/amap.py` 的 `_open_maps` 支持 "navigate"/"show"/"search"、新增 `ctod/platform/ios/map_link.py` 和 `ctod/platform/__init__.py` 的 `map_app_opener()`）：补单元测试（`_open_maps` 在 iOS 上先试 App 再回退网页、`ios/map_link.py` 的 `app_url()`（`navi` / `viewMap` / `poi`、中文名与关键字的编码）、`open_in_app()` 在没有 rubicon 时返回 False），放 `tests/common/test_amap.py`；UI 脚本检查项（地址列表有位置的条目右侧显示导航箭头、没有位置的不显示、点击后打开地图链接、点击不折叠行）；Android / iOS 真机上的行为**未验证**（只有 Windows 上用记录链接的方式验证过）。
- 日期视图的“显示/隐藏已完成”和“显示/隐藏日历”记忆（新增 `ctod/common/view_state.py` 的 `ViewState`，`main.py` 用保存的值初始化 `dayFilter.showCompleted` 并把 ViewState 传给 QML，`qml/common/Main.qml` 透传 `viewState`，`qml/common/TodoListPage.qml` 的 `calendarShown` / `showCompleted` 改从 `viewState` 读、`toggleCalendar()` / `toggleCompleted()` 写回）：补单元测试（`ViewState` 的两个开关默认开、改后写入 QSettings、重新创建时读回、QSettings 里存成字符串 `true`/`false` 时仍能读对），放 `tests/common/`；UI 脚本检查项（点“隐藏日历”“隐藏已完成”后重启，日历和已完成仍是隐藏的；再点回来重启，恢复显示）。
- 日期视图月历随窗口缩放（`qml/common/CalendarPicker.qml` 的 `responsive` / `heightBudget` / `cellSize` 及按比例缩放的字号、圆点、星期行，`qml/common/TodoListPage.qml` 的 `responsive` / `heightBudget`）：UI 脚本检查项（窗口拉大后格子变大且靠左、不铺满整宽，最大化时日期可读，缩小窗口列表仍在、最小 34 像素，对话框/详细信息页里的日历保持原来的固定大小）。QML 部分没有单元测试，只做了 Windows 真实窗口验证。`python main.py` 启动时 stderr 有两条 `TodoListPage.qml:314:9: QML CalendarPicker: Qt Quick Layouts: Detected recursive rearrange`（与快捷键改动无关，去掉快捷键后同样出现），要查明并消除。
- `tests/common/test_model.py::test_start_and_end_times` 因为用例里写死了 `2026-12-10` 而失败（今天已经过了这一天，没选时间的任务按 09:00 计算）：在全流程模式里把它改成相对日期（如 `date.today()`），并恢复 §4 的测试基线。
- 日期标题行把农历挪到阳历日期后面（`qml/common/TodoListPage.qml` 的 `dayTitle` / `dayLunar` 放进一个 Row，阳历日期宽度按可用空间计算并省略）：UI 脚本检查项（窄窗口时阳历日期省略、农历完整，宽窗口/最大化时两者都在左边、两个按钮在最右边）。QML 改动，只做了 Windows 真实窗口验证。
- Windows 快捷键 Ctrl+M / Ctrl+A / Ctrl+D / Ctrl+T（`qml/common/Main.qml` 的 `showView()` 和四个 `Shortcut`）：只做了 `qmllint` 和 Windows 真实窗口的模拟按键验证（切换、垃圾箱不重复打开、详细信息页里无效且 Ctrl+A 全选、菜单打开时无效）；UI 脚本检查项（同上，另加中英文界面、全屏图片时无效）。
- Windows 上 Ctrl+E 编辑鼠标指向的行（`qml/common/Main.qml` 的 `editShortcut`、`qml/common/TodoListPage.qml` 的 `hoveredRow` / `editHovered()`、`qml/common/TodoDelegate.qml` 的 `pointerOver`）：UI 脚本检查项（指向标题/备注打开对应任务、已顺延行和鼠标不在行上时无效、垃圾箱里无效、地址/日记列表可用、往日已完成的只读打开、中英文界面）。
- 列表行只在单击标题行时展开/折叠、展开的备注可选中复制（`qml/common/TodoDelegate.qml`：`onTitleLine`、备注由 Label 改为只读 `TextEdit`（`notesText`）、右键/长按菜单 `notesMenu`、`copyNotes` 纯文字复制；`ctod/common/model.py` 只改注释）：UI 脚本检查项（单击备注/时间行不折叠、单击标题行切换、拖选 + Ctrl+C、右键“复制 / 全部复制”、全部复制不含图片占位符、链接仍可打开、从标题行左滑和长按拖动仍可用）。
- 日历每周之间的浅灰色横线（`qml/common/CalendarPicker.qml` 的 `weekSeparator`）：UI 脚本检查项（日期视图和详细信息页日历各有 5 条横线、每条 7 段连成一线、切换月份时跟着滑动、放大窗口后仍在行间；有圆点时各种窗口大小下圆点都不压到横线）。
- Windows 上备注里 Tab 输入 4 个空格（`qml/common/TodoDetailPage.qml` 中 `notesArea` 的 `Keys.onPressed`）：只做了 `qmllint` 和 Windows 真实窗口的模拟按键验证；UI 脚本检查项（Tab 插入 4 个空格、替换选区、Ctrl+Tab 不变、只读时不插入）。
- 备注工具栏：链接、数字、内置图标（字号功能已移除；`ctod/common/storage.py` 新增 `notes_format` 列、`update` 不传时保留；`ctod/common/notes.py` 新增 `parse_format`（也读旧的带字号区段）/`dump_format`/`segments`/`drop_format_markers`/`normalize_url`、编辑器的 `set_link`/`format_at`/`link_range`/`content_format` 和 `NotesEditor.format`/`formatAt`/`setLink`/`linkAt`，`load` 多一个格式参数；`ctod/common/model.py` 的 `notes_rich_text` 支持链接区段、`get`/`save` 的 `notesFormat`、`copyTo`/`carry_over`/`_add_day_copy` 带上格式；`qml/common/TodoDetailPage.qml` 工具栏、`linkDialog`、`EmojiPopup`（数字、图标）、Ctrl+单击打开链接；`qml/common/Icon.qml` 新增 `link`）：补单元测试（格式的读写与合并、旧的 4 元素区段只留链接、`segments` 截断越界区段、`drop_format_markers`、`normalize_url`、编辑器里链接的设置/移除与撤销、无选区时的链接范围、`format_at`、BMP 之外的表情前后链接区段的下标一致、`notes_rich_text` 的链接、存储迁移与 `update` 保留、模型 `save` 有/无 `notesFormat`、复制/顺延保留格式），放 `tests/common/test_notes.py`、`test_images.py`、`test_storage.py`、`test_model.py`；`get()` 多了 `notesFormat`，已失败的 `test_save_and_get_round_trip`、`test_set_reminder_changes_only_reminder_fields` 修复时一并加上；UI 脚本检查项（同 PLAT.md 的验证记录）。
- Web 版（`web_server.py`、`ctod/platform/web/`、`web/`、`README.md` / `ARCH.md` / `PLAT.md`）：补单元测试（`accounts` 的密码哈希 / 校验 / 会话 / 登录限速 / 用户设置，`api` 的认证 / CSRF / 多用户隔离 / 任务 CRUD / 图片上传 / 垃圾箱 / 设置 / 导入 zip 校验与替换 / 错误处理，`serialize` 的 DTO 字段（locked、expanded、startTime、modifiedAt 等），`import_data` 的路径安全和只保留引用图片，`amap_client` 的链接构造，`translations` 的 `.ts` + `i18n-web.json` 合并）和 UI 自动化脚本（登录 / 退出 / 改密、日期视图日历 / 农历 / 隐藏日历与已完成记忆 / 行展开折叠 / 长按拖动 / 左滑 / 隐藏已完成约 0.7 秒消失 / 测试模式、详细信息页与校验、备注链接 / 数字 / 图标 / 图片 / 撤销 / 复制 / 查看器、地址列表导航、日记列表排序、垃圾箱 / 复制、桌面数据导入有效与无效 zip、地图选点与导航、快捷键、中英文界面、窄屏与桌面布局）；未验证或未实现：系统提醒 / 推送（本版不实现）、真实手机浏览器 / Safari / Firefox、HTTPS 反向代理实际部署、浏览器粘贴图片、Ctrl+单击打开备注链接与链接删除、带 Key 的高德搜索 / 逆地理成功路径、定位失败分支、`user add` / `user passwd` 的交互式命令行、`pagehide` 自动保存、并发修改；`web/i18n-web.json` 修改后需要重启 `web_server.py`（已记录在 ARCH.md）。
- Web 版密码取消最少 8 位限制（`ctod/platform/web/accounts.py` 的 `validate_password`、`web/js/main-view.js`、`web/i18n-web.json`、`README.md`）：改密校验只保留不能为空，简单密码（1 位也可）可以使用；补单元测试（短密码可创建 / 改密、空密码拒绝、`user add` / `passwd`）；UI 脚本检查项（修改为 1 位密码成功，空密码提示“密码不能为空”）。
- Web 版部署到树莓派 4B（`README.md` / `ARCH.md` / `PLAT.md`，新增 Linux / 树莓派无桌面部署说明；Raspberry Pi OS Lite Debian 13 aarch64、Python 3.13、`PySide6-Essentials`、systemd 单元 `ctod-web.service` 监听 `0.0.0.0:8080`）：只验证了启动、systemd 重启恢复、Windows 上用真实 Edge 登录 / 日期视图 / 新建并清理任务；**未验证**树莓派重启后的自动启动（只确认 `systemctl is-enabled`）、HTTPS 反向代理、Wi-Fi 断电恢复；未新增部署脚本或 systemd 单元模板到仓库（文档用占位路径），也没有自动化测试。
- `./deploy.sh web` 部署目标（`deploy.sh`、`README.md` / `ARCH.md` / `PLAT.md`，支持 `web|pi|raspberrypi`、`--web-host/--web-user/--web-ssh-port/--web-dir/--web-service` 和 `.deploy.local` 的 `WEB_HOST`/`WEB_USER` 等，打包同步 Web 文件并重启 systemd 服务）：未新增自动化测试；已在 Windows Git Bash 上对树莓派实际验证（`--dry-run`、参数校验、打包上传、替换 `app/`、重启 `ctod-web`、`sudo` 密码提示、部署后 HTTP 登录）；**未验证** Linux / macOS 宿主机、非默认 SSH 端口/绝对 `WEB_DIR`/服务名、`pi`/`raspberrypi` 别名、未配置 SSH 密钥时的密码交互；`.deploy.local` 是机器本地配置，不提交。
- 备注复制包含图片和链接、保存时复制其它任务的图片文件（`web/js/util.js` 的 `copyRich`、`web/js/notes.js` 的 `notesToHtml`、`web/js/notes-editor.js` 的 copy/paste 与 `insertContentAt`、`web/js/main-view.js` 的 `_openNotesMenu`；`ctod/common/notes.py` 的 `copy_notes`/`clipboard_notes`/`slice_notes`/`clipboard_html` 和 `NotesEditor.copySelection`/`copyText`/`pasteNotes`；`qml/common/TodoDelegate.qml` 的 `copyNotes` 与 `todoModel`/`notesEditor` 属性、`qml/common/TodoDetailPage.qml` 的 `Keys.onPressed`；`ctod/common/model.py` 的 `_store_images(urls, keep_names)`）：补单元测试（`copy_notes` 的纯文字/HTML/自定义格式与选区切片、`clipboard_html` 的转义与图片/链接、`NotesEditor.copySelection`/`pasteNotes` 含图片与链接及替换选区、`slice_notes` 越界回退、`save` 把其它任务的已存图片复制成新文件并清理失败时的副本、编辑自身图片保留原文件）；Web 的 HTML 剪贴板解析粘贴（列表/编辑器、选区与全部复制）需自动化浏览器测试；UI 脚本检查项（列表与详细信息页中 Ctrl+C / 右键“复制”“全部复制”包含图片和链接、粘贴到另一个任务保留图片和链接、保存后两个任务的图片文件互相独立）；**未验证**：QML 真实窗口里的按键与列表选区偏移、Android/iOS 的 `QClipboard` 自定义 MIME 行为；本机 `pyside6-qmllint.exe` 被 Application Control 策略阻止未运行。
- 地址列表 / 日记列表的 ✕ 移到右上角并加圆形底色（`qml/common/TodoListPage.qml` 的 `addressListCloseButton`：`anchors.right`、40×40、`Material.background: "white"`；`web/css/app.css` 的 `.round-icon-button`：右上角、`margin-left: auto`、圆形浅灰底色；`web/js/main-view.js`）：UI 脚本检查项（中英文、窄屏/桌面、地址列表与日记列表的 ✕ 都在右上角且为圆形底色、标题居中、点击返回日期视图）；QML 端只确认启动无报错，未在真实窗口点击验证；未新增自动化测试。
- 图片查看器右键“复制”（`web/js/image-viewer.js` 右键菜单与 `copyViewerImage`/`toPngBlob`/`copyImageHtml`、`web/js/notes-editor.js` 粘贴 `data:image/` HTML、`web/js/detail-view.js` 的 `onPasteContent`/`dataUrlToBlob`、`web/css/app.css` 的 `.popover.image-viewer-menu`、`web/js/dialog.js` 的 `positionPopover`、`web/i18n-web.json`；`ctod/common/clipboard.py` 的 `ImagePaster.copyImage`、`qml/common/Main.qml` 的 `imageViewerRightClick`/`imageMenu`/`copyImageItem`）：补单元测试（`ImagePaster.copyImage` 的 MIME 图片/URL、无效路径，`NotesEditor` 粘贴含 data URL 图片的 HTML 与上传替换，`toPngBlob`/`dataUrlToBlob` 的转换——Web 部分需 JS 测试设施）；Web 自动化浏览器测试（右键菜单位置、Clipboard API 写入 image/png（HTTPS/localhost）、HTTP 回退并粘贴到备注、中文提示）；UI 脚本检查项（查看器内右键出现“复制”、复制后粘贴到另一任务备注保留图片，App 中 Windows 右键查看器复制图片）；**未验证**：QML 真实窗口右键弹出位置与点击、Android/iOS 右键/复制；本机 `pyside6-qmllint.exe` 被 Application Control 阻止未运行。
- ???????????????????????/??/????????`ctod/common/notes.py` ? `set_link` ??????`_common_edit`/`_mapped_runs`/`_normalize_links`/`_clear_extra_links`/`_LINK_STATES`/`_editing_links`?`NotesEditor.insertPlainText` ?? `insertImages`/`pasteNotes`/`content`/`format`?`qml/common/TodoDetailPage.qml` ? `notesAtLinkEnd` ? `notesArea` ? `Keys.onPressed`?`web/js/notes-editor.js` ? `beforeinput`/`insertText(text, typing)`?`setLink` ????`compositionend` ?????????`_linkAtCaretEnd`/`_leaveLinkAtCaret`????????`set_link` ??????/?????`_mapped_runs` ?????/??/????????`_normalize_links` ???? anchor ??????????????????/????????`NotesEditor.insertPlainText` ????????QML ???????????????UI ?????????????/???????????????????/Enter/????????? `notesFormat` ?????????????????Web ? QML ????**???**?Android / iOS ?????????????QML ??????????? `_normalize_links` ????????????? `pyside6-qmllint.exe` ? Application Control ????????
- ???????????🛜 ???? / 🔗 ??????`ctod/common/notes.py` ?? `is_network_address`/`normalize_link`/`link_icon`/`insert_link` ? `NotesEditor.insertLink`/`isNetworkAddress`/`copyPlainText`?`_clear_extra_links` ? UTF-16 ????????`web/js/notes.js` ? `isNetworkAddress`/`normalizeLink`/`linkIcon` ? `renderNotes` ? `onLinkClick`?`web/js/notes-editor.js` ? `insertLinkAt`/`insertLink` ? `insertContentAt` ?????????`web/js/dialog.js` ? `showLinkCopyDialog`/`openNoteLink`?`web/js/detail-view.js` ??????????`web/js/main-view.js` ?????`web/css/app.css`?`web/i18n-web.json`??? `qml/common/LinkCopyDialog.qml`?`qml/common/TodoDetailPage.qml` ????/???/?????`qml/common/TodoDelegate.qml` ? `linkCopyRequested` ??????`qml/common/TodoListPage.qml` ? `LinkCopyDialog`?`i18n/ctod_zh_CN.ts`/`.qm`/`translations_rc.py`????????`is_network_address`/`normalize_link`/`link_icon` ? http/https/www/??/??????`insert_link` ????/????/????/BMP ???????`_clear_extra_links` ?????? UTF-16 ???`notes_rich_text` ???????`NotesEditor.copyPlainText`??Web ? HTML/JS ???????????????????UI ????????????????????????? ?? ????????? ?? ??????????????????????? Ctrl+?????/?????????? notesFormat ????**???**?Android / iOS ??????????? App ?????????????QML ????? LinkCopyDialog?RichText ?????????????? `pyside6-qmllint.exe` ? Application Control ????????`pyside6-lupdate.exe`/`pyside6-rcc.exe` ???????????????? `PySide6/lupdate.exe` ? `PySide6/rcc.exe -g python`?
- ????????????????????????????????? `ctod/common/note_links.py`?parse_format/dump_format/segments/normalize_url/is_network_address/normalize_link/link_icon/migrate_links?`ctod/common/notes.py` ??? note_links ???`_set_link` ?? anchor?`set_content` ?????`ctod/common/storage.py` ?????? `add`/`update` ???????`ctod/common/model.py` ? `notes_rich_text` ?????????????`web/js/notes.js` ? `migrateLinks` ? `renderNotes`/`notesToHtml`?`web/js/notes-editor.js` ? `load`?`web/css/app.css` ? `.notes-link` ? `.notes-editor .notes-link` ???????????????????`migrate_links` ???/???/???/??/???/???????????? `add`/`update` ???`notes_rich_text` ??????????`NotesEditor.load` ???????????????`tests/common/test_images.py::test_notes_rich_text_keeps_whitespace_and_links` ??? `style="color:#007AFF;"`???????????????????UI ?????????????????????? ??/???????????????????????????????????????????**???**?Android / iOS ???Web ???????????????????? API??????? CSS???? `pyside6-qmllint.exe` ? Application Control ????????
