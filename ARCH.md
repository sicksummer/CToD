# CToD 架构

使用说明见 [README.md](README.md)；平台相关的实现、约束、打包和验证状态见 [PLAT.md](PLAT.md)。

## 总体结构

- 源码按 **common / platform** 组织：`ctod/common/` 是 Windows 桌面版和 Web 服务端共用的代码，`qml/common/` 是 Windows 桌面版的界面；`ctod/platform/` 下按 `windows/`、`web/` 分开放平台相关的代码，`qml/platform/windows/` 放 Windows 的 QML（托盘图标）。测试同样分为 `tests/common/` 和 `tests/platform/`。
- 浏览器版：`web_server.py`（启动服务、管理账号的命令行）→ `ctod/platform/web/`（服务端）→ `web/`（原生 HTML/CSS/ES 模块前端，不需要 Node.js 或构建步骤）。服务端直接复用 `ctod/common/` 的 `TodoRepository`、`TodoListModel`、`ImageStore`、`amap`、`lunar`、`notes` 等模型和逻辑；每个账号有独立的 `UserContext`。没有使用 QtHttpServer：PySide6 6.10 的 QtHttpServer 绑定无法按预期调用 `bind(host, port)`、无法把路径参数传给回调、返回的响应对象也会报转换错误，所以 HTTP 层改用 Python 标准库 `http.server.HTTPServer`（单线程顺序处理请求），进程内创建 `QCoreApplication` 提供 Qt 环境但不进入 `exec()`。服务端只依赖 `PySide6-Essentials`（QtCore / QtGui / QtNetwork / QtQuick），在 Linux / 树莓派无桌面环境上不需要完整 PySide6 或 Addons，部署步骤见 README「部署到 Linux / 树莓派（无桌面）」。改完 Web 代码后用 `./deploy.sh web` 同步到服务器并重启 systemd 服务（见 README「更新部署」；连接参数来自 `.deploy.local` 的 `WEB_HOST` / `WEB_USER` 等，`.deploy.local` 不提交）。前端图片查看器（`web/js/image-viewer.js`）右键弹出“复制”：HTTPS / `localhost` 等安全上下文用 Clipboard API 把图片转成 PNG 写入剪贴板；HTTP 下浏览器不允许写位图，退回到把图片作为 data URL 的 HTML 放入剪贴板，`web/js/notes-editor.js` 粘贴 HTML 时识别 `data:image/...` 图片，`web/js/detail-view.js` 的 `onPasteContent` 把它们转成 Blob 上传为 `/api/v1/pasted/...` 后插入备注。Web 备注编辑器（`web/js/notes-editor.js`）在 `beforeinput` 里统一用 `insertText` 插入普通输入（链接末尾输入的空格、换行和文字不进入链接；`compositionend` 把链接末尾由输入法合成的文字移出链接），`setLink` 去掉选区首尾空白，并把光标移到链接之后。Web 备注的链接按钮（`web/js/detail-view.js`、`web/js/notes.js`、`web/js/dialog.js`）直接在光标处（替换选区）插入 🔗 图标，不再区分地址类型，输入内容去掉首尾空白后原样保存；`NotesEditor.insertLinkAt` 经 `insertContentAt` 插入单个图标并保留/拆分原链接区段（`detail-view.js` 中选中已有的链接图标时改为打开 `showLinkCopyDialog` 显示详情，只有 Copy、没有 Goto；没有选中链接时打开“Add link”输入框新建）；列表和只读详情单击链接由 `openNoteLink` 弹出 `showLinkCopyDialog`（显示内容、Copy、Goto、Close；Goto 用 `gotoUrl` 补 `https://` 后 `window.open`），编辑时 Ctrl+单击只显示 Copy（`showGoto: false`）。`web/js/notes.js` 的 `migrateLinks`（`renderNotes`、`notesToHtml`、`NotesEditor.load` 中调用）在前端也会把旧版文字链接转成文字后加 🔗，并把旧的 🛜 换成 🔗（服务端存储已先转换）；`web/css/app.css` 的 `.notes-link` 与 `.notes-editor .notes-link` 不再设蓝色和下划线（`color: inherit; text-decoration: none`）。Web 主界面列表行的备注右键不再弹出任何菜单（`main-view.js` 的 `notesEl` 的 `contextmenu` 监听只 `preventDefault()`/`stopPropagation()`）；触屏长按仍调用 `_openNotesMenu` 显示“复制 / 全部复制”。`web/js/detail-view.js` 的标题卡里也有数字、图标和固定文字工具栏（没有链接按钮）：`insertTitleText()` 把内容插入标题光标处（替换选区，标题没有焦点时插在末尾，固定文字里的换行变成空格），`updateSaveButton()` 保持保存按钮状态；`web/js/dialog.js` 的 `openPatternPopover` 条目和 Add 阻止 `mousedown` 默认行为，保持标题/备注输入框的焦点和选区；`web/css/app.css` 的 `.title-card .separator` / `.title-card .notes-toolbar` 调整标题工具栏间距。Web 端 “•••” 菜单的 “Search…” 打开 `web/js/search-view.js` 的搜索页面（`web/js/search.js` 按标题和备注不区分大小写匹配，备注片段同上）；输入框下方列出匹配事件、备注片段以及和展开行相同的历史属性（`web/js/history.js` 的 `historyLines` / `historyLabel`，搜索结果用 `.search-result-history` 显示，主界面行的 `.history-label` 也用它：Created、只有实际修改过才显示的 Modified、已完成时的 Completed、顺延次数大于 0 时的 Delayed N times，各占一行；`ctod/platform/web/serialize.py` 的 todo DTO 带 `hasModified` 与 `delayTimes`），点击结果关闭搜索并打开详细信息，`store` 刷新时重新渲染结果。Web 页面顶部标题栏最左侧（与 “•••” 同一行）只在主页面（日期视图）显示手动同步按钮（`web/js/main-view.js` 的 `button.topbar-status` / `.day-status`：`sync` 图标 + `Sync`，本地执行事件修改后加 `dirty` 类显示红色、否则蓝色，同步中蓝色 `Syncing…`，请求失败时红色；点击调用 `refreshFromServer()` → `store.refreshNow()`：先切到 `syncing` 并重绘，重新请求 todos/trash/patterns、检查连接并刷新页面，至少保持 600ms 让 Syncing… 可见，完成后切回 `connected`，网络失败时切到 `disconnected` 并显示网络错误提示；`_manualSyncing` 期间忽略 `api.js` 连接回调的中间状态；`render()` 每次刷新都会更新，日历下面的标题行只保留隐藏已完成/隐藏日历按钮；原来的 `.day-title` 和 `.day-lunar` 已移除）。同步成功后 `main-view.js` 的 `_showSyncResult` 在按钮右侧的 `.sync-result` 中显示约 5 秒的摘要：`add` / `edit` / `delete` 图标配 `arrowUp` / `arrowDown` 小箭头和数量表示到服务器/来自服务器的新增、更新、删除，`swapVert` 图标和 `Order changed` 表示顺序变化，`warning` 图标表示冲突数量，空结果显示 `check` 图标和 `Up to date`；每个条目用 `title` / `aria-label`（桌面版用 `ToolTip`）显示完整说明；`store._syncSummary` 在 `refresh()` 中对比刷新前后的 `todos`（忽略本机的 `expanded` 和 `sortIndex`）得到计数，`refreshNow` 开始时清空旧结果，`_hideSyncResult` 在再次同步或 5 秒后隐藏；Web 端自动保存状态由 `web/js/api.js` 的 `setSaveActivityHandler` 对所有非 GET、非 `/api/v1/auth/` 的 `/api/v1/` 请求发出 `start` / `success` / `error`，`store._onSaveActivity` 维护 `_pendingSaves` 和 `saveStatus`（`saving` / `saved` / `error`）并 `emit({kind:"saveStatus"})`，`store.saveTodoOnPageHide` 跟踪 `detail-view.js` 的 keepalive 保存；`main-view.renderSaveStatus` 在 Sync 按钮右侧的 `.save-status` 显示旋转 `sync` 图标 + `Saving…`（蓝色）、`check` + `Saved`（绿色，2.5 秒后隐藏）、`warning` + `Save failed`（红色，4 秒后隐藏），`app.js` 收到 `saveStatus` 事件只调用 `mainView.renderSaveStatus()` 避免重绘列表；`web/js/api.js` 的 `setConnectionHandler` 在每次 HTTP 请求成功/网络失败时通知 `store._setConnection` 更新 `state.connection` 并发出 `connection` 事件，`store` 刷新时重绘；`store.refreshNow()` 调用 `refresh()`，开始时标记 syncing，成功后标记 connected、网络错误时标记 disconnected。Web 列表折叠行（`main-view.js` 的 `.row-wrap.collapsed`）在 `web/css/app.css` 中把 `.row-card` 上下 padding 从 10px 收紧到 7px，展开的行保持原间距。Web 日历（`web/js/calendar.js` 的 `_applySize`）把列宽 `cellWidth` 按容器可用宽度铺满（限制 34–64px，`--block-width` 由它计算，网格左右各留 8px），而行高/圆形/字体仍按 `heightBudget` 限制的 `cellSize` 计算；日历标题行宽度跟随到 `width - 8`，高度预算变小时不再在右侧留下空白。Web 端整个页面禁用缩放：`web/css/app.css` 的 `html, body` 设置 `touch-action: pan-y`（只保留上下滚动），`web/index.html` 的 viewport 设置 `maximum-scale=1, user-scalable=no`，`web/js/app.js` 在 `document` 上监听 `gesturestart` / `gesturechange` 并 `preventDefault()`（登录页、主界面、所有子页面和弹窗都生效）；地图选点（`.map-area`）和图片查看器（`.image-viewer`）保持 `touch-action: none`，它们自己的指针捏合缩放仍可用。Web 端所有页面的返回 “✕” 都在右上角：搜索、垃圾箱、详细信息、地图选点的 `.overlay-header` 最后一个按钮都是 ✕（详细信息/地图选点的 ✓ 在左侧，垃圾箱的“全部清除”在左侧）。Web 端触屏返回手势在 `web/js/app.js`：`document` 监听 `touchstart` / `touchmove` / `touchend` / `touchcancel`，单指从屏幕左侧 72 像素宽的边缘区域（任意高度）开始、向右滑至少 60 像素且以横向为主（dx ≥ 60 且 dx ≥ |dy| × 1.2）时调用 `handleBack()`：先 `handleEsc()` 关闭最上层弹窗/页面（搜索、垃圾箱、详细信息、地图选点、图片查看器、对话框）（主页没有子列表，`mainView.goBack()` 总是返回 false）；在已左滑打开行操作按钮的行上不触发；没有视觉反馈。Web 端新建：`web/js/main-view.js` 的 `.fab`（选中往日时也显示）和日期长按 `_handleDayHold` 都调用 `onOpenDetail(-1, { defaultDate })`；`web/js/detail-view.js` 的 `openDetailView` 把 `defaultDate` 归一化（为空、今天或更早 → `store.state.today`，将来的日期保持），`syncAll()` 在 `state.todoId < 0` 时隐藏 `.date-section`（编辑已有事件才显示），保存时 `dueDate` 用归一化后的日期，`createdAt` 是服务端新建时的实际时间。Web 列表行（`web/js/main-view.js` 的 `_buildDoneButton`）对已顺延的旧记录（`carried`）行首显示灰色的 `repeat` 循环图标（表示顺延，不是垃圾箱）；标题后面不再显示 `Carried over` 标签（`.tag` 样式已移除）。Web 列表行在标题行 `.row-title-line` 右侧显示状态图标容器 `.status-icons`（位置、可完成且设置了重复规则时的循环图标 `.repeat-indicator.status-icon`、闹钟，均为蓝色，`title` 为悬停说明，只显示已设置的项，折叠/展开都显示）；展开行 `.row-details` 只保留历史时间属性 `.history-label`，不再放状态图标。Web 端自动保存冲突处理（`web/js/conflict-view.js`、`web/js/store.js`、`web/js/main-view.js`、`web/js/app.js`、`web/js/api.js`）：DTO 的 `hash` 由服务端 `row_hash` 计算；`saveTodo`（PUT 已有事件）、`setDone`、`deleteTodo` 携带 `X-Base-Hash`（上次 bootstrap/refresh/修改响应保存的哈希，`store._rowHashes`），服务端 `_conflict_for` 发现当前活动行哈希不同则返回 `409` `{error:"conflict", server, serverHash}` 不修改数据；`ApiError.data` 带响应体，`api.js` 将冲突保存活动标记为 `conflict`（不显示 `Save failed`）。`store._registerConflict` 把本地修改/待删除项和服务端快照存入 `this.conflicts` 及 `localStorage`（`ctod.conflicts.<用户名>`），把本地修改后的行（`conflict: true`；删除冲突显示服务器行加图标）应用到 `state.todos`，`emit({kind:"conflict", autoOpen:true})`；`app.js` 收到后渲染并打开 `conflict-view.js` 的模态框，`main-view._buildRow` 在行最左侧渲染 `.row-conflict` 红色圆形 `!` 按钮，点击重新打开。对话框显示本地/服务器版本及标题、备注、日期、时间（完成冲突显示 Completed/Not completed；删除或服务器已删除显示对应提示），提供使用本地版本、使用服务器版本、保存合并结果（可编辑标题、备注、日期、时间）、删除冲突时删除服务器事件；确定后 `store.resolveConflict` 用 `serverHash` 重新 PUT/POST `/done`/DELETE 推送最终版本（服务器已删除且选本地时 POST 新建），成功后清除冲突和图标；关闭只保留本地冲突和图标。带冲突行左滑编辑/完成/删除只更新本地待解决内容（不弹框）；`applyBootstrap` / `refresh` 用服务器最新行更新每个冲突的 `server` / `serverHash` 并重新套用本地覆盖，有冲突时 `hasLocalChanges` 保持 true；登出清空内存中的冲突列表但保留本浏览器各用户的 `localStorage` 记录。
- 分层：`ctod/common/storage.py`（`TodoRepository`，sqlite3，不依赖 Qt）→ `ctod/common/model.py`（Qt 模型：`TodoListModel`、`TodoFilterModel`、`TrashModel`）→ `qml/common/`（界面）。
- `main.py` 创建数据库、模型和各个服务（提醒、定位、高德、图片、语言、偏好、农历），作为初始属性交给 `qml/common/Main.qml`；QML 只通过属性、信号和槽使用它们。
- 主页（`TodoListPage.qml`）只有日期视图，列表是 `TodoFilterModel` 的 `dayFilter`（`beginDrag` / `endDrag` 转发到 `TodoListModel.begin_drag` / `end_drag`，拖动期间 SyncService 不同步，放下后才按最终顺序同步）：选中那天显示的事件（`shown_until`：可完成的事件从它的日期显示到完成那天，未完成时到今天；不可完成的事件、每 N 分钟/小时的重复、旧版本的“已顺延”记录只在自己的日期）、默认含已完成（日期标题行的“隐藏已完成”按钮切换 `showCompleted`）、手工顺序，可以长按拖动排序。地址列表和日记列表（以及 `addressView`/`diaryView`/`hideDiary`/`subList`）已移除。
- 平台相关的服务（提醒、托盘）由 `ctod/platform/__init__.py` 选择实现，`main.py` 把 `create_notifier()` 交给 `ReminderScheduler`；`ctod/common/` 只通过 `ctod.platform` 使用平台代码（Web 服务端运行在 Linux 上时 `create_notifier()` 返回空实现）。没有的服务在 QML 里为 `null`。见 [PLAT.md](PLAT.md)。
- 登录与手动同步（Windows 桌面版和 Web 服务端，共用代码）：`ctod/common/sync.py` 的 `SyncService` 用 `QNetworkAccessManager` 登录 Web 服务器的账号（`POST /api/v1/auth/token`，请求带 `X-Requested-With: CToD` 和 Bearer token）。**没有自动同步**：启动（`_resume` 已移除）、登录成功、修改事件/拖动排序/固定文字/高德凭据、定时器都不会调用 `syncNow()`；没有心跳定时器、离线自动重连或编辑锁定（服务端也不再有 `/api/v1/sync/lock`、`/release`、`/heartbeat` 和 `locks.py`）。只在用户点击主界面左上角的**同步按钮**（`TodoListPage` 的 `serverStatus`，显示同步图标 + `Sync`/`同步`，同步中显示 `Syncing…`，已登录时 `refreshFromServer()` 调用 `syncNow()`，未登录时打开登录窗口）或登录窗口的“Sync now / 立即同步”时同步；`resolveConflict` 在合并视图点“Save & push”时也会调用一次 `syncNow()` 推送最终版本。点击同步时 `syncNow()` 读取全部本地行和 `sync_baseline.json` 中上次同步的哈希，用 `_changed_events()` 只挑出**本机发生改变的事件**（当前行哈希与基线不同，或基线中没有的新行；基线中有而本地已不存在的 id 作为 `{id, hash, deleted: true}` 删除项），请求体为 `{sync: true, changed: [{uuid, id, hash, row} | {id, hash, deleted}], baseline, order: 当前活动行顺序, baselineOrder: 上次同步的活动行顺序}`（再加上已确定的 `resolved` / `resolvedDeleted`）；未改变的本地事件不发送。服务端 `_sync` 兼容旧的整表 `rows` 模式，但桌面端实际使用 `changed` 模式：先以服务端当前行（含垃圾箱）为基础构造本地视图，再按 UUID 用 `changed` 里的行替换或删除对应事件，然后调用 `ctod/common/sync_merge.py` 的 `merge_rows_report` 按 UUID 配对并与基线哈希比较：一端修改直接采用该侧，双方都改过（或没有基线且内容不同）不自动解决也不另存副本，而是在响应的 `conflicts` 里返回 `{uuid, id, kind, local, server, baseHash}`（`kind` 为 `both` / `local_only` / `server_only`，缺失侧为 null），服务端保留自己的行；一端删除另一端修改同样是冲突；服务端没有改动的事件原样保留。随后 `apply_manual_order` 按客户端发来的当前顺序、`baselineOrder` 和服务端原顺序重新编号合并后的活动行 `sort_index` 1..n（只有本机改顺序用本机顺序，只有服务器改顺序用服务器顺序，两边都改用本机的，都没改用服务器的）。服务端返回全部合并后的行、`conflicts`、`missingImages` 和 `revision`；客户端上传缺失图片、下载缺失图片，然后用 `replace_sync_rows()` 和 `TodoListModel.reload()` 应用没有冲突的服务器改动（`_rows_differ` 相同时不替换、不 `reload()`，列表不会跳回顶部）。同步请求在途时本机又改过的行不被较早的返回覆盖：保留本地行、以返回行更新基线（冲突事件的旧基线继续保留），不再自动发起下一次同步，下次点击同步按钮时这些本地改动会作为 `changed` 事件推送。备注的展开/折叠状态（`expanded` 列）仍不同步（不在 `SYNC_FIELDS`，`coerce_row` 忽略，`replace_sync_rows` 按 id 保留本机值）。开始/结束时间已移除：`SYNC_FIELDS` 不再包含 `start_time` / `end_time`。**冲突图标与合并视图（类似 git）**：客户端把冲突保存在数据目录的 `sync_conflicts.json`（按账号目标区分），本地保留冲突事件的本地版本；如果本机已删除而服务器改过（`server_only`），把服务器行放进本地列表并标记冲突，让事件显示红色感叹号直到解决；其他非冲突服务器改动照常应用。`_apply_sync` 把冲突 UUID 集合通过 `TodoListModel.set_conflict_uuids()` 写入模型（`ConflictRole` / QML 角色 `conflict`），`TodoDelegate` 在最左侧（完成圆点左边）显示红色圆形感叹号按钮 `conflictButton`；带图标的事件左滑“编辑/删除”仍然可用，本地编辑照常保存。每次同步返回冲突（包括此前已有的未解决冲突）时 `SyncService` 发出 `conflictsDetected(count)`，`Main.qml` 的 `onConflictsDetected` 直接取第一个冲突 uuid 调用 `openConflictUuid` → `prepareConflict(uuid)` → 打开 `syncConflictDialog`；不再有“发现冲突”提示框。`syncConflictDialog` 布局与 Web 端一致：顶部说明，左右并排的本地版本 / 服务器版本卡片（标题、备注、日期，完成状态不同时显示状态；本地已删除或服务器已删除时显示 `Deleted locally` / `Deleted on server`），下方合并版本可编辑标题、备注、日期、时间，底部按钮为 `Use server version` / `Use local version` / `Save merged` / `Close`（删除冲突为 `Use server version` / `Delete on server` / `Close`）；关闭视图只保留冲突和左侧红色感叹号图标，之后点击图标 `TodoListPage.conflictRequested(todoId)` → `Main.openConflict(todoId)` 或再次点击 Sync 都会重新直接打开。保存时 `resolveConflict(uuid, merged)` 先把合并后的行（或删除）写回本地数据库并更新模型，移除冲突记录（红色感叹号消失），把最终版本/待删除 UUID 记入 `sync_resolved.json`，然后调用 `syncNow()`；服务端 `_sync` 先按 UUID 强制写入 `resolved` 最终行（缺 id 时分配）或按 `resolvedDeleted` 删除，再对其余 `changed` 事件做冲突比较，成功后客户端清空强制队列并按服务器返回的行更新基线。冲突事件的旧基线哈希在解决前由 `_save_baseline` 保留，重启后冲突和红色感叹号从 `sync_conflicts.json` 恢复。顺延不再生成副本（只按 `shown_until` 显示，不改数据）；每天跨天时 App 和服务器会各自执行 `roll_repeats`，重复任务完成后留下的副本（以及旧版本的顺延副本）在 `copied_from` 列保存原始任务的根 id；`_collapse_generated_copies` 在合并前把两边 `copied_from` 和 `due_date` 相同的行认作同一个事件，只保留服务器 id 的一份（`_pick_copy` 优先保留有修改/完成/删除记录或来源被修改过的那份）；如果本机副本和服务器副本 id 相同且这个 id 已在基线里（已经同步过的同一行），不调用 `_pick_copy`，留给逐行基线比较决定，避免同一分钟内再次修改 notes 时被旧行覆盖。`row_hash` 在 `copied_from` 为空、`delay_times` 为 0、`uuid` 等于旧版派生值、`achievable` 为真时不计入这些项，旧的同步基线仍然有效；手工顺序 `sort_index` 不计入 `row_hash`，顺序单独合并；没有 `order` / `baselineOrder` 的旧基线用 `_legacy_row_hash`（含 `sort_index`）判断行是否改过。拖动排序只改本地并保存，不会触发同步；拖动中点击同步按钮会等拖动结束（`model.drag_active()` 时 `syncNow()` 直接返回），`_apply_sync` 遇到拖动中的响应不替换/重载模型。每次手动同步在任务和图片之后仍会同步账号的备注固定文字（Pattern）：`PatternStore` 通过 `GET /api/v1/patterns` 取服务器列表，和本机列表、`sync_baseline.json` 的 `patterns` 基线做三方合并（`ctod/common/patterns.py` 的 `merge_synced_patterns`）：只有本机改过或删过就 `PUT /api/v1/patterns` 上传；只有服务器改过就采用服务器列表；两边都改过（或旧基线没有 `patterns`）则合并两边并去重（相同文字只留一条，限制最多 200 条）；应用结果时用 `replace_patterns()`。`SyncService._adopt_final_url` 会在请求跟随 HTTP→HTTPS 重定向后，把最终地址的协议、主机和端口作为新的 `_base_url` 并写回 `sync/host` / `sync/port`（例如填 `IP` + 端口 `80`、登录后保存为 `https://IP` + `443`），之后的请求直接走 HTTPS，不会再把 Bearer token 发到明文 HTTP。同步任务、图片和固定文字后还会同步账号的高德地图 Key 和签名密钥：`SyncService` 用 `GET /api/v1/settings` 读取账号设置，用 `PATCH /api/v1/settings` 上传本机修改，并和 `sync_baseline.json` 的 `amapKeyHash` / `amapSecretHash`（只存 SHA-256 哈希，不存明文）比较做合并：只有本机改过就上传；只有服务器改过就应用服务器值；两边同时改过时以账号（服务器）为准；旧基线没有哈希时，服务器为空且本机有值就上传本机，服务器有值则采用服务器值。`PatternStore.changed` 和 `AmapService.credentialsChanged` 不再触发自动同步。QSettings 的 `sync/host`、`sync/port`、`sync/username`、`sync/token` 保存登录信息，**密码从不保存**，退出登录时只清空 token 并通知服务器注销，服务器地址、端口和用户名保留。
- 版本号和作者只在 `ctod/__init__.py` 中修改，“关于”和打包时写入的文件属性都从这里读取。

## 目录结构

```
CToD/
├── main.py                       # 入口：数据目录与改名迁移、创建模型、PatternStore 和平台服务、加载 qml/common/Main.qml
├── web_server.py                 # Web 版入口：启动 HTTP 服务（默认 127.0.0.1:8080）、账号管理命令行（user add/passwd/list）
├── ctod/
│   ├── __init__.py               # 版本号 __version__ 和作者 __author__（“关于”和 exe 文件属性使用）
│   ├── common/                   # 桌面版和 Web 服务端共用的代码（不导入平台专属包）
│   │   ├── __init__.py           # 说明：桌面版和 Web 服务端共用的代码
│   │   ├── storage.py            # TodoRepository：sqlite3 增删改查、完成状态、日期/时间（due_date/due_time，闹钟）/修改时间（modified_at）/旧版本的已顺延记录（carried，set_carried）/创建时间改写（set_created，同时清空修改时间）/列表行展开状态（expanded，set_expanded）/备注链接（notes_format，update 不传时保留；打开数据库和 add/update 时用 note_links.migrate_links 把旧版文字链接转成文字后加 🔗 图标（旧的 🛜 也换成 🔗），区块只指向图标）/重复/位置/图片/日记/地址/手工排序（sort_index）、垃圾箱（不依赖 Qt）；export_rows / next_id_hint / replace_sync_rows 供登录同步导出全部行（含垃圾箱）、分配新 id 和替换全部行（同步行不含 expanded，replace_sync_rows 按 id 保留本机原来的 expanded）；copied_from 列记录跨天顺延副本的原始根 id（供同步去重）；delay_times 列记录未完成事件已顺延的次数（旧数据库自动补上，默认 0，`set_done(..., True)` 完成时清零）；uuid（add 时 new_uuid，旧行由 _migrate_event_types 填 legacy_uuid）与 achievable（可完成；旧的 diary/address 行打开数据库时转为 achievable=0 并清掉 diary/address，没有日期的行以创建日为日期；add/update 仍接受 diary/address 参数，视为 achievable=False）
│   │   ├── sync.py               # SyncService：登录 CToD 服务器账号（/api/v1/auth/token，Bearer token）；完全手动同步（没有自动同步、心跳、离线重连或编辑锁定）；syncNow 用 _changed_events 只发送上次同步（sync_baseline.json）之后改变/新增/删除的事件（含 hash 和 row；带当前 order 与 baselineOrder）、上传/下载缺失图片、应用服务器行、处理冲突（conflicts 属性与 conflictsChanged / conflictsDetected，保存 sync_conflicts.json，model.set_conflict_uuids 标出红色感叹号）；prepareConflict 用最新本地内容刷新冲突快照；resolveConflict 把合并/删除写回本地、移除冲突并把最终版本记入 sync_resolved.json 后调用 syncNow 以 resolved / resolvedDeleted 强制推送；每次手动同步还同步账号的固定文字（GET/PUT /api/v1/patterns 与 baseline 三方合并）和高德 Key/签名密钥（GET/PATCH /api/v1/settings 与 amapKeyHash/amapSecretHash 哈希基线比较）；QSettings 保存地址/端口/用户名/token（密码不保存）和退出登录；成功同步后用 syncResult(new_from_server, new_to_server, updated_from_server, updated_to_server, deleted_local_to_server, deleted_server_to_local, conflicts, order_changed) 发出本次移动的事件计数及顺序是否变化（_sync_result_counts 根据发送前后的行、_last_changed、基线和冲突计算，冲突事件不计入已同步的更新/删除；_order_has_changed 比较最终活动行顺序与基线 order，忽略纯新增/删除，但新增事件被放到已有事件之前算顺序变化）；hasLocalChanges 属性（notify localChangesChanged）在登录后比较当前行与基线的 _changed_events 以及活动行顺序与基线 order，监听模型 dataChanged / rowsInserted / rowsRemoved / rowsMoved / modelReset / layoutChanged / dragFinished 以及基线保存、登录、退出和同步结束后刷新；拖动进行中（model.drag_active()）保持拖动前的状态不变，放下后（dragFinished）再按最终顺序计算，供同步按钮在有未同步本地改动时显示红色
│   │   ├── sync_merge.py         # 登录同步的纯 Python 部分（不依赖 Qt）：SYNC_FIELDS、coerce_row、row_hash、row_matches_baseline、referenced_images、image_kind；merge_rows（旧的按 id 合并）与 merge_rows_report（服务端实际使用：按 UUID 配对，两端都改或无基线不同返回 conflict 详情而不自动另存副本，缺失侧为 null；同 UUID 不同 id 以服务器 id 为准）；apply_manual_order 按客户端当前顺序、baselineOrder 和服务器顺序决定手动同步后的活动行顺序并重编号 sort_index；_collapse_generated_copies 在合并前把两端 copied_from 和 due_date 相同的跨天顺延/重复日期副本合并成服务器 id 的一份（保留被修改或完成的那份，并按来源内容/基线避免误合并恰好同 id 的无关任务）；SYNC_FIELDS 含 uuid、achievable，coerce_row 为缺 uuid 的行补 legacy_uuid、把旧版本的 diary/address 行转为不可完成并补日期；row_hash 在 uuid 等于 legacy_uuid、achievable 为真时不计入这些项，升级前的同步基线仍然有效
│   │   ├── model.py              # TodoListModel：任务列表模型（含备注链接化、只改提醒的 setReminder）；move_row 手工拖动排序（beginMoveRows + 存库）；begin_drag / end_drag 拖动时记录并清空完整的 (id, sort_index) 起始顺序，restore_drag_order 在当前视图的可见顺序与拖动前相同时恢复完整起始顺序（避免其他日期隐藏行被临时拖移穿插后，可见位置没变却改写了全局排序）；TodoFilterModel.beginDrag / endDrag 记录和比较当前视图可见 todo id，顺序未变时调用 restore_drag_order；shown_until / shows_on / delayed_days：顺延不复制，可完成的事件从它的日期显示到完成那天（未完成时到今天），顺延天数 = 这段天数 + 旧版本记下的 delay_times；roll_repeats 按周期（分钟/小时/天/年）刷新重复任务（每 N 天/每年的只处理已完成且完成那天已过的：留一条已完成副本（_add_day_copy，从原日期到完成那天），按 period_anchor（repeat_from 中存的周期起始日 "YYYY-MM-DD 00:00"，_with_schedule 在规则和日期不变时保留）移到完成那天之后的第一个周期日；未完成的不动）；carry_over 已移除（main.py 和 Web 服务端每分钟只运行 roll_repeats；_set_today 在日期变化时对所有行发出 LastDay/DelayTimes 的 dataChanged，日期视图随之重新筛选）；_locked：已完成且完成那天（done_date）早于今天，或旧版本的已顺延记录；save 的 _store_images 只复用该任务自己的图片文件名（keep_names），其他任务已存图片（如复制粘贴备注得到的图片 URL）会复制成新文件，避免删除/修改一个任务影响另一个；save 的 achievable 不传时保留原值（新事件为真）；remove/restore/emptyTrash 垃圾箱（恢复到今天时 set_created 为现在并取消已顺延）；reload 在同步替换行后重读全部任务并发出 trashChanged；TrashModel：垃圾箱列表；TodoFilterModel：按日期筛选（date，按 DueDate ≤ 选中日 ≤ LastDay）、showCompleted 隐藏已完成任务（日期视图的“隐藏已完成”按钮）、moveTodoToRow 把拖动落到源模型；它是自己维护行映射的平铺代理（QAbstractProxyModel，不用 QSortFilterProxyModel：后者把移动行转成 layoutChanged，QML 列表会重建所有行、正在拖的行随之丢失），源模型的移动原样转发为 rowsMoved；AchievableRole 为可完成，LastDayRole 为最后显示的一天；ModifiedAtRole 为修改时间（save 真的改了内容时、用户 setDone 标记完成或取消完成（重新打开）时用 set_modified 记录；顺延、拖动排序、展开/折叠不更新；没改过时该角色回退为创建时间，另有 HasModifiedRole 表示 modified_at 是否真的记录过，界面据此决定是否显示 Modified）；DelayTimesRole 为顺延天数（delayed_days）；ExpandedRole / setExpanded 为列表行的展开状态（存 `expanded` 列，为空时按有没有备注决定，锁定的记录也能改这个状态；只在本机保存、不同步，也不触发同步）；dueDays 供日历圆点使用（每个可完成事件显示的每一天），dayCounts 供完成度进度条使用（同样按显示的天数）；search(query) 按标题和备注查找事件（不区分大小写，返回 todoId/title/notesSnippet/dueDate/done，以及 createdAt 和实际的 modifiedAt（没有则为空）、已完成时的 doneAt、delayTimes，供搜索结果显示与展开行相同的历史属性）；ConflictRole / set_conflict_uuids 标记未解决的手动同步冲突事件（QML 角色 conflict，只用于红色感叹号图标，不写数据库）
│   │   ├── reminders.py          # 提醒的共用部分：reminder_time、Notifier 基类、通知文字，ReminderScheduler 按模型变化同步系统提醒
│   │   ├── note_links.py         # 备注链接的纯 Python 部分（不依赖 Qt）：[start, end, href] 区段的 parse_format/dump_format/segments（旧的带字号的 [start, end, size, href] 也能读、字号忽略）、normalize_url/goto_url（Goto 时没有协议加 https://）、is_network_address（保留的旧判断，界面不再使用）、normalize_link（只去掉首尾空白）、link_icon（所有链接都返回 🔗）、migrate_links（旧版文字链接保留文字并在后面加 🔗 图标链接；把旧的 🛜 图标换成 🔗；已是 🔗 的区段不动）
│   │   ├── notes.py              # NotesEditor：备注编辑器中图文混排的读写（图片位置用 U+FFFC 标记；链接区段来自 note_links，编辑器里链接只设 anchor，不再设蓝色前景色和下划线；insert_link 在光标处插入 🔗 图标链接（不再区分类型，替换选区，内容原样保存）并返回图标；set_content 先用 migrate_links 转换旧链接（旧的 🛜 也换成 🔗）；NotesEditor.insertLink/gotoUrl/copyPlainText 供 QML 工具栏和链接详情窗口使用；旧的 set_link/formatAt/linkAt 仍保留；set_link 去掉选区首尾空白；NotesEditor.content/format 按上次干净的区段（_LINK_STATES，按文档 C++ 地址）和文字差异（_common_edit/_mapped_runs）清掉 Qt 在链接末尾/开头新输入文字上继承的 anchor（_normalize_links/_clear_extra_links，区段按 Python 下标转成文档 UTF-16 位置再清格式），链接内部输入仍留在链接里，只有格式变化（链接编辑、撤销/重做）按文档读取；本模块自己的 load/setLink/insertLink/pasteNotes/insertImages/insertPlainText 用 _editing_links 跳过归一化；insertPlainText 以无格式插入文字，QML 在链接末尾按键时调用；drop_format_markers 在去掉图片标记时移动区段）；复制/粘贴（copy_notes/clipboard_notes/slice_notes：剪贴板同时放纯文字、带链接和图片的 HTML 和自定义格式 application/x-ctod-notes（JSON notes/images/format），NotesEditor.copySelection/copyText/pasteNotes 供列表和编辑框使用，粘贴回 CToD 备注时连同图片和链接一起插入）
│   │   ├── patterns.py           # PatternStore：备注工具栏固定文字（pattern）+ QSettings（notes/patterns，JSON 列表）读写；normalize_pattern/normalize_patterns 校验非空、长度（20000）和数量（200），并用 dedupe_patterns 去重（相同文字只保留第一次出现）；merge_synced_patterns 做本机/服务器/基线三方合并并返回是否需要上传；replace_patterns 供登录同步应用服务器结果；Web 服务端 accounts.py 复用同一校验和去重
│   │   ├── search.py             # 搜索匹配（标题和备注，不区分大小写；备注里的图片标记 U+FFFC 忽略）和匹配片段 make_snippet；供 TodoListModel.search 使用，Web 端 web/js/search.js 保持同样的匹配规则
│   │   ├── images.py             # ImageStore：把图片复制到数据目录并管理其文件
│   │   ├── clipboard.py          # ImagePaster：从剪贴板取图片（备注中 Ctrl+V）；copyImage 把全屏查看的图片（图像数据和文件 URL）复制到剪贴板
│   │   ├── location.py           # LocationService：定位权限、当前位置（地图选点的定位按钮，Windows 系统定位服务）
│   │   ├── amap.py               # AmapService：高德 Web服务（搜索、逆地理编码、导航链接）、WGS-84 ↔ GCJ-02 坐标转换；navigate/openInMaps 打开高德地图网页版；setCredentials 保存 Key/secret 并在变化时发出 credentialsChanged（供 SyncService 同步账号）
│   │   ├── i18n.py               # LanguageManager：选择语言、加载翻译、切换后实时刷新界面
│   │   ├── view_state.py         # ViewState：日期视图的日历 / 已完成任务的显示开关，存在 QSettings 里
│   │   ├── lunar.py              # 农历：农历日期、节气、节日（LunarCalendar 供日期视图使用）
│   │   ├── lunar_data.py         # 1901–2100 农历月份与节气数据（由香港天文台对照表生成）
│   │   └── translations_rc.py    # 由 i18n/translations.qrc 生成，内嵌 .qm 翻译（不要手动修改）
│   └── platform/                 # 平台相关的代码，按平台分包
│       ├── __init__.py           # create_notifier()（按平台选提醒实现，非 Windows 返回空实现）；common 只通过这里使用平台代码
│       ├── web/                  # Web 版服务端（浏览器访问，见 PLAT.md「Web」）
│       │   ├── server.py         # 标准库 HTTPServer 封装、静态文件与 API 分发、CSP 等安全响应头
│       │   ├── api.py            # /api/v1/* 路由：认证、bootstrap（含 patterns）、todos、trash、settings、patterns（GET / PUT，PUT 递增 revision）、images、lunar、amap、i18n，以及供 App 手动同步的 POST /api/v1/sync（新的 changed 模式只接收本机改变的事件与基线/顺序，按 UUID 合并返回 rows、conflicts、支持 resolved / resolvedDeleted 最终版本推送；兼容旧的整表 rows 模式）、PUT /api/v1/sync/images/<文件名>（Bearer token、CSRF 头）；没有测试模式、用户自助改密和导入桌面数据的接口
│       │   ├── accounts.py       # 账号（PBKDF2-HMAC-SHA256 200000 次）、会话（哈希 token、Cookie / Bearer）、登录限速、每用户设置、每用户固定文字（note_patterns 表；get_patterns / set_patterns，校验和去重复用 ctod/common/patterns.py，相同文字只保留一条）
│       │   ├── contexts.py       # UserContext（每用户 TodoRepository / TodoListModel / ImageStore / pasted）和 ContextManager（按分钟 tick）
│       │   ├── serialize.py      # 任务 / 垃圾箱 / 状态 DTO（含 locked、hasNotes 等派生字段和图片 URL；不含只在本机保存的 expanded，也不含已移除的 startTime / endTime / chosenStartTime / chosenEndTime）
│       │   ├── amap_client.py    # 服务端调用高德 Web 服务（搜索、逆地理、链接构造）
│       │   └── translations.py   # 合并 i18n/ctod_zh_CN.ts 与 web/i18n-web.json，供 /api/v1/i18n/<lang>
│       └── windows/              # Windows
│           ├── app_id.py         # AppUserModelID：通知来源名称和图标（注册表）、独立的任务栏按钮、改名前通知的清理
│           ├── notifier.py       # WindowsNotifier：windows-toasts 预约的系统通知
│           └── window_size.py    # 主窗口大小记忆：saved_size() 读出初始大小，WindowSizeKeeper 退出时保存
├── qml/
│   ├── common/                   # 桌面版界面（web/ 是另外的浏览器前端）
│   │   ├── Main.qml              # 主窗口：StackView 在主页、详细信息页和垃圾箱页之间切换；图片全屏查看（Popup，Esc 关闭，右键“复制”）；冲突对比/合并对话框 syncConflictDialog（布局同 Web：本地/服务器版本并排卡片含标题、备注、日期、状态，合并版本可编辑标题/备注/日期/时间，底部使用服务器版本/使用本地版本/保存合并结果/删除服务器上的事件/关闭；Sync 返回冲突时 onConflictsDetected 直接打开第一个冲突，由 openConflictUuid / openConflict(todoId) 按 uuid 打开；关闭后保留红色感叹号图标）；关闭时询问最小化/退出；快捷键 Ctrl+M/A/D/T 切换视图、Ctrl+Q/W 在日期视图显示/隐藏日历/已完成、Ctrl+E 编辑鼠标指向的行；syncService 传给主页和冲突对话框
│   │   ├── TodoListPage.qml      # 主页：左上方与 “•••” 同一行的手动同步按钮 serverStatus（同步图标 + Sync/同步，同步中 Syncing…；点击 refreshFromServer 已登录时 syncNow 手动同步，未登录打开 LoginDialog；仅主页面显示）；按钮右侧 syncResult Row 显示成功同步后约 5 秒的图标 + 数量摘要（ToolTip 完整说明、5 秒 Timer 自动隐藏、下次同步隐藏；顺序变化时显示 swapVert 图标和 Order changed / 顺序已更改）；dayList 的 displaced 过渡只在拖动排序期间（draggingId >= 0）启用，避免隐藏/显示已完成重插展开的行时 ListView 把可变高度行和其后的行放到错误位置；“•••” 菜单（垃圾箱 / 高德 Key / 语言 / 登录… / 搜索… / 关于）；日期视图（日历、农历、前一天/今天/后一天、隐藏已完成/隐藏日历、当天任务和完成度、同步重载后恢复滚动位置）；右下角 “+” 新建；行委托 TodoDelegate 的 conflictRequested(todoId) 信号交给 Main.openConflict
│   │   ├── TodoDelegate.qml      # 列表行：最左侧的红色圆形感叹号冲突按钮 conflictButton（模型 ConflictRole / 角色 conflict 为真时显示，点击发出 conflictRequested，左滑编辑/删除仍可用）、完成圆点（不可完成是笔记本 recordIcon、已顺延记录是灰色循环图标 carriedIcon，locked 按完成当天判断）、标题和状态图标（位置/循环/闹钟在标题右侧）、展开的只读备注和历史时间（Created / Modified / 已完成 / Delayed N times），折叠行间距 6、展开 8；左滑编辑/复制/删除；长按拖动排序（beginDrag/endDrag 只改本地顺序，不触发自动同步）
│   │   ├── TodoDetailPage.qml    # 详细信息页：左上角 ✓ 保存、右上角 ✕ 取消、标题（标题卡里也有数字、图标、固定文字工具栏，没有链接按钮：insertTitleText 插入到标题光标处（替换选区，标题没有焦点时插在末尾），固定文字换行变成空格）、“可完成”开关（achievableRow / setAchievable：关闭时清掉闹钟、重复，日期可选任意一天）、图文混排的备注（编辑时上方有工具栏：点链接按钮 linkDialog 直接在光标处（或替换选区）用 notesEditor.insertLink 插入 🔗 图标；选中已有的链接图标（选区在该链接区段内）时 openLinkTool 改为打开 LinkCopyDialog 显示详情，只有 Copy、没有 Goto；选区包含链接外文字或无选区时仍为“Add link”新建；0️⃣–9️⃣ 数字和内置图标两个 EmojiPopup；固定文字 PatternPopup（notesPatternButton：列出 patternStore.patterns，点击把固定文字经 insertNotesText 插入备注光标处，长按打开 patternDialog 编辑/删除，底部 Add 新建）；Ctrl+单击图标（编辑时）也打开 LinkCopyDialog（只有 Copy）；只读详情里单击链接打开 LinkCopyDialog（Copy 和 Goto）；光标在链接末尾时 Keys.onPressed 经 notesEditor.insertPlainText 插入普通文字（notesAtLinkEnd），避免继续链接格式；Ctrl+C 经 notesEditor.copySelection 复制选中的文字/图片/链接，Ctrl+V 先尝试 notesEditor.pasteNotes 粘贴 CToD 备注（含图片/链接），否则再试 pasteImages 粘贴图片文件/剪贴板图片，最后是普通文字粘贴）、日期（只有日期一行和日历；只在编辑已有事件（`todoId >= 0`）时显示，新建时整栏隐藏；新建的日期在 `load()` 里按 `defaultDate` 归一化——为空、今天或更早时为今天，将来的日期为那天（到那天才显示，`created_at` 仍是实际新建时间）；没有开始/结束时间的设置，不可完成的事件可选任意一天）、闹钟、重复、位置；输入法弹出时自动滚动；标题和备注的 Backspace / Delete 由 `deleteEmojiCluster()` 处理，一次删除完整的多码点 emoji（如 1️⃣ = 数字 + U+FE0F + U+20E3、❤️、肤色和 ZWJ 序列），普通字符和单码点 emoji 仍走 Qt 默认编辑
│   │   ├── LinkCopyDialog.qml    # 链接（🔗）详情窗口：显示链接的具体内容（可选中），有“复制”（notesEditor.copyPlainText）、“前往”（showGoto 为真时显示，Qt.openUrlExternally 打开 notesEditor.gotoUrl 后的地址）和“关闭”按钮；列表页（showGoto=true）和详细信息页（只读时 true，编辑时 false）共用
│   │   ├── LoginDialog.qml       # 登录与同步窗口：服务器 IP 地址 / 端口 / 用户名 / 密码（从 SyncService 预填，密码不预填），登录中/失败提示（中英文），已登录时显示账号、服务器、上次同步时间和“立即同步”/“退出登录”按钮；退出后回到登录表单，密码为空
│   │   ├── RepeatEditor.qml      # 重复类型和数值（详细信息页的“重复”栏）
│   │   ├── MapPicker.qml         # 地图选点（Qt Location + 高德地图；左上角 ✓ 确认、右上角 ✕ 取消、搜索框 + 搜索按钮，右下角定位按钮用 Windows 系统定位）
│   │   ├── CalendarPicker.qml    # 日历（日期视图、详细信息页的日期、复制窗口；可显示任务圆点和农历；左右滑动切换月份；长按某天发出 held；minimumDay 之前的日期变灰不可选；每周之间画一条浅灰色横线（第二行起每个格子的 weekSeparator，画在行间距的中间并伸进列间距，连成一条线；格子高度 cellHeight 按圆圈 + 圆点实际所需计算，月历高度包括 5 个行间距，圆点不会压到横线））；responsive 时格子随窗口在 34–64 像素之间缩放（由宽度和 heightBudget 共同决定），日期格子、圆点、字体和星期行一起缩放，整块靠左（月份标题一行与日期块同宽），对话框里的日历保持固定大小
│   │   ├── SideWheelArea.qml     # 触控板双指左右滑动（水平滚轮）识别，列表行和日历共用
│   │   ├── TimePicker.qml        # 时间滚轮（同上）
│   │   ├── Icon.qml              # 单色矢量图标（Material Design 图标路径，Apache 2.0）
│   │   └── maps.js               # 解析位置中的“纬度, 经度”文字
│   └── platform/
│       └── windows/
│           └── TrayIcon.qml      # Windows 通知区域（托盘）图标和右键菜单（Main.qml 只在 Windows 上加载）
├── i18n/                         # 翻译：ctod_zh_CN.ts（源文件）、ctod_zh_CN.qm（编译结果）、translations.qrc
├── web/                          # Web 版前端静态资源（由 web_server.py 提供）
│   ├── index.html                # 入口页面（登录页 + 应用容器）
│   ├── css/app.css               # 全部样式（窄屏 / 桌面响应式布局）
│   ├── i18n-web.json             # Web 专用词条（en / zh_CN）
│   └── js/                       # 原生 ES 模块：api / store / app / main-view / detail-view / trash-view / search-view / search / calendar / map / notes / notes-editor / image-viewer / dialog / i18n / icons / lunar / maplink / geo / util
├── res/                          # 应用图标：wawaj.png（原图）、wawaj.ico（Windows）、make_icons.py
├── tests/                        # pytest 单元测试，与源码对应
│   ├── common/                   # ctod/common 和 main.py 的测试
│   └── platform/                 # test_platform.py（提醒实现的选择）
│       └── windows/              # test_windows_app_id.py
├── deploy.sh                     # 打包与部署脚本：Windows（默认）打包，web（Linux / 树莓派）部署
├── .deploy.local                 # 可选的本机配置（WEB_HOST、WEB_USER 等），gitignore，不提交
├── pysidedeploy.spec             # pyside6-deploy 配置
├── README.md                     # 使用说明
├── ARCH.md                       # 架构、目录结构、数据存储、开发环境与测试、多语言流程（本文件）
├── PLAT.md                       # 平台相关的实现、约束、打包步骤和验证状态
├── AGENTS.md                     # 仓库约定：工作模式（快速模式 / 全流程模式）、文档随代码更新、成对修改的文件、跨平台不变量、验证方法、快速模式待补清单
└── requirements.txt
```

## 数据存储

- 数据目录：`QStandardPaths.AppDataLocation`，Windows 上为 `%APPDATA%\CToD\CToD\`，其中有数据库 `todos.db`、图片目录 `images\` 和粘贴图片的临时目录 `pasted\`。旧版本创建的数据库在启动时会自动补上新增的列。
- **从 TodoApp 改名为 CToD**：首次以 CToD 启动时，如果新目录中还没有数据库，会把 `%APPDATA%\TodoApp\TodoApp\todos.db` 复制过来，并迁移语言设置。旧目录保留作为备份，确认无误后可以手动删除。
- 修改时间保存在 `modified_at` 列（"YYYY-MM-DD HH:MM"，旧数据启动时自动补上该列，为空表示没修改过）。
- 手工顺序保存在 `sort_index` 列（列表按手工顺序排列）。`sort_index` 是同步字段但不算行内容（`row_hash` 忽略它），顺序按客户端手动同步时发来的当前 `order`、`sync_baseline.json` 中的 `baselineOrder` 和服务端原顺序由 `apply_manual_order`（整表兼容模式仍用 `merge_rows(..., baseline_order=...)` / `_apply_order`）单独合并：本机拖动后本机顺序优先并写回服务器，只有服务器顺序变化时采用服务器顺序，两边都改时本机这次拖动的顺序为准，不会产生重复行；给合并后的活动行重新编号 `sort_index` 1..n，垃圾箱行不参与；拖动只改本地，只有点击同步按钮才同步顺序。事件不再有开始/结束时间：旧的 `start_time` / `end_time` 列不再读写（旧数据库里保留但不再使用，新数据库不再创建这两列，同步行也不包含）。
- 列表行的展开状态保存在 `expanded` 列（1 展开、0 折叠；为空表示用户还没选过，此时按有没有备注决定：有备注展开、没备注只显示标题。`TodoListModel.ExpandedRole` / `setExpanded`，仓库里的 `set_expanded`）。它只保存在本机：不在同步行里，服务器和其他设备不会收到或改动它。Web 端的展开/折叠状态保存在浏览器的 `localStorage`（键 `ctod.expanded`，按事件 uuid 记录 true / false），不在服务端保存也不随账号同步；没有记录时按有没有备注决定（有备注展开），`/api/v1/todos` 等 DTO 不再包含 `expanded`，原来的 `POST /api/v1/todos/<id>/expanded` 接口已移除。
- 登录同步的状态保存在本机：数据目录的 `sync_baseline.json` 记录上次同步时服务器每个任务行的内容哈希（不含 `sort_index`；存在未解决冲突时这些事件的旧哈希会保留，直到合并解决）、活动行按顺序排列的 `order`（行 id 列表，用于拖动排序合并；旧基线没有此项时用含 `sort_index` 的旧哈希兼容判断）、固定文字列表和 `amapKeyHash` / `amapSecretHash`（高德 Key 和签名密钥的 SHA-256 哈希，不存明文；按 `用户名@主机:端口` 区分，目标改变或文件损坏时忽略）；`sync_conflicts.json` 保存未解决的冲突（本地/服务器行快照），`sync_resolved.json` 保存在合并视图里确定、尚未成功推送的最终版本和待删除 UUID；QSettings 的 `sync/host`、`sync/port`、`sync/username`、`sync/token` 保存服务器地址、端口、用户名和会话 token；密码不保存。没有心跳、编辑锁定或本机设备标识；每次手动同步用客户端当前的 `order` 和 `sync_baseline.json` 的 `order` 作为 `baselineOrder` 合并顺序。同步行的字段与 `todos` 表一致（包括垃圾箱、图片文件名、`notes_format`、`copied_from` 等；不含只在本机保存的 `expanded`），服务器端 `replace_sync_rows` 替换该账号的 `todos` 表并递增 `revision`，图片按原文件名存入该用户的 `images/`。
- `copied_from` 列（`INTEGER`，旧数据库启动时自动补上）保存副本的原始任务根 id：重复任务完成后留下的副本（`_add_day_copy`）设置它（旧版本的 `carry_over` 顺延副本也有）；用户新建的任务为空。它只用于同步时配对两边各自生成的副本，界面上不显示也不可编辑。
- `uuid` 列（`TEXT`）：事件创建时生成的 uuid4；升级前的行打开数据库时补上 `legacy_uuid(id, created_at)`（uuid5，本机和服务器对同一行算出相同的值）。`achievable` 列（`INTEGER`，默认 1）：是否可完成；升级时 `diary = 1` 或 `address = 1` 的行改为 `achievable = 0` 并把这两列清零（这两列保留但始终为 0），没有日期的行以创建日期为日期。两列都参与同步（见 `sync_merge`）。
- 农历数据 `ctod/common/lunar_data.py` 由香港天文台的公历与农历日期对照表生成，覆盖 1901-02-19 至 2100-12-31。
- 图片：备注文字中每张图片的位置是一个 U+FFFC（对象替换字符），图片文件名按相同顺序保存在 `images` 列。旧版本中单独保存的图片在打开时显示在文字之后。
- 备注的链接保存在 `notes_format` 列（JSON：`[[start, end, href], ...]`，按 Python 字符串下标指向 `notes` 文字；没有链接时为空字符串，旧数据启动时自动补上该列；曾经有过字号功能，那时存的 `[start, end, size, href]` 仍能读出，字号忽略）。链接是一个 🔗 图标字符的区段，href 为原样输入的内容（不再区分网络地址和普通内容）。旧版选中文字生成的链接会在打开数据库时（以及 `add`/`update` 时）由 `note_links.migrate_links` 自动转换：保留原来的文字，并在其后加上 🔗 图标（该图标才是链接）；旧的 🛜 图标也自动换成 🔗。列表/只读显示和编辑器里都不再给链接加蓝色和下划线（QML 编辑器只设 anchor；`notes_rich_text` 的列表链接用与备注相同的灰色、无下划线；Web 的 `.notes-link` 为 `color: inherit; text-decoration: none`）。`notes` 列本身仍是纯文字，提醒、复制、顺延不用解析格式；`update` 不传 `notes_format` 时保留原值（如只改提醒、重复的 `_change`），`TodoListModel.save` 的数据里没有 `notesFormat` 时同样保留。列表行的 `NotesRichRole`（`notes_rich_text`）把区段转成 `<a>`（点击后由 QML/Web 统一弹出链接详情：列表和只读详情有 Copy 和 Goto，编辑界面只有 Copy），也会把可能残留的旧链接转成 🔗 图标。
- 选中的图片会复制到应用数据目录下的 `images/`，文件名随机生成；原文件可以移动或删除，不影响任务。
- 从任务中移除图片、在垃圾箱中“全部清除”时，对应的图片文件会一并删除（删除到垃圾箱时保留）。
- 粘贴的截图类图片先保存为数据目录下 `pasted/` 中的 PNG，保存任务时复制到 `images/`；`pasted/` 在每次启动时清空。
- 日期视图的显示选项（是否显示日历 `view/calendarShown`、是否显示当天已完成的任务 `view/showCompleted`）保存在 QSettings（`ctod/common/view_state.py` 的 `ViewState`，Windows 上在注册表 `HKCU\Software\CToD\CToD\view`），`main.py` 启动时用保存的值初始化日期视图的筛选（`dayFilter.showCompleted`）。
- 备注固定文字（Pattern）：桌面版保存在 QSettings（`ctod/common/patterns.py` 的 `PatternStore`，键 `notes/patterns`，JSON 数组），`main.py` 创建后传给主窗口和 `SyncService`；Web 版保存在 `accounts.db` 的 `note_patterns` 表（每个账号一份，按 position 排序，读取和保存都用 `dedupe_patterns`/`normalize_patterns` 去掉相同文字，只留一条），通过 `/api/v1/bootstrap` 的 `patterns` 字段和 `GET/PUT /api/v1/patterns` 提供给前端（`PUT` 递增 `revision`；其他浏览器只在首次进入/重新打开页面（`bootstrap`）或点击主界面左上角 Sync 按钮时更新 `patterns`，本机修改固定文字不再触发整表拉取）。桌面版登录账号后通过 `SyncService` 同步固定文字，上一次同步的列表保存在 `sync_baseline.json` 的 `patterns` 键，用于和本机、服务器做三方合并。
- **Web 版数据**：`web_server.py` 默认使用 `QStandardPaths.AppDataLocation/server`（Windows 为 `%APPDATA%\CToD\CToD\server`），可用 `--data-dir` 指定。`accounts.db` 保存 `users`（用户名、PBKDF2-HMAC-SHA256 200000 次迭代的密码哈希与盐）、`sessions`（只保存会话 token 的 SHA-256 和到期时间，默认 30 天）和 `user_settings`（`calendar_shown`、`show_completed`、`amap_key`、`amap_secret`；旧数据库里遗留的 `language` 列不再读取）。每个账号在 `users/<id>/` 下有独立的 `todos.db`、`images/`、`pasted/`，目录结构及数据库格式与 App 数据目录相同（复用 `TodoRepository`、`ImageStore`）。`UserContext` 打开时运行 `roll_repeats()`（日期变化时也递增 `revision`，让前端下次刷新时按新的“今天”显示顺延），`ContextManager` 在每个 API 请求时按分钟检查所有已加载用户；浏览器端操作通过接口立即写入服务端，数据或派生状态变化会递增 `revision`；服务端不主动推送，前端已移除每 15 秒轮询和从后台恢复时的自动检查（原 `store.startPolling` / `stopPolling` / `pollRevision` / `pollRevisionIfStale` 和 `app.js` 的 `visibilitychange` / `pageshow` / `focus` / `online` / `resume` / `pointerdown` 监听已删除，打开垃圾箱时也不再自动检查）：只在首次进入/重新打开页面（`boot` → `loadBootstrap`；未登录时首次为 401，登录成功后 `store.login` 再 `loadBootstrap` 一次）或点击主界面左上角 Sync 按钮（`refreshNow` → `refresh`，拉取 `/api/v1/todos`、`/api/v1/trash`、`/api/v1/patterns`）时拉取最新数据；本机修改（`saveTodo` / `setDone` / `moveTodo` / `copyTodo` / `deleteTodo` / `restoreTodo` / `emptyTrash` 等）不调用 `refresh`，只用修改接口响应里的 `todo` / `order` 更新 `state.todos` / `state.trash` 并 `emit({kind:"todos"})`，由 `main-view`、`trash-view`、`search-view` 重新渲染；`getTodo` 直接返回本地 `findTodo` 的结果，打开详细信息页也不再请求 `GET /api/v1/todos/<id>`。点击 Sync 后 `store.refresh()` 用 `_syncSummary` 对比刷新前后的 `todos`（忽略本机的 `expanded` 和 `sortIndex`）得到 `newFromServer` / `updatedFromServer` / `deletedServerToLocal`，存入 `lastSyncResult`；`main-view._showSyncResult` 在按钮右侧 `.sync-result` 显示对应图标 + 数量（完整英文说明在 `title` / `aria-label`），5 秒后或下一次同步时隐藏，无变化显示 `Up to date`。`store.hasLocalChanges` 只在存在未解决冲突时为 true：`_registerConflict` 设为 true，`_commitTodos`（Web 事件自动保存成功，包括 `moveTodo`）设为 `this.conflicts.length > 0`，`_removeConflict` 和 `applyBootstrap` / `refresh` 也按未解决冲突数量更新；因此自动保存成功、右侧状态显示 `Saved` 后 Sync 按钮保持蓝色，不会变红，只有未解决冲突时由 `main-view.render` 切换 `.day-status.dirty` 显示红色；Sync 进行中为蓝色，完成后恢复蓝色。Web 另用 `_syncedOrder` 保存上次 bootstrap / Sync 时的活动事件 id 顺序，`_orderChanged(oldOrder, newOrder)` 按同样规则（忽略纯新增/删除、新增事件放到已有事件之前算变化）在 `_syncSummary` 中给出 `orderChanged`（本机拖动后、或服务器顺序变化后点击 Sync 都为 true），`_syncResultTokens` 显示 `swapVert` 图标 + `Order changed`，有顺序变化时不再显示 `Up to date`。`api.js` 的保存活动回调覆盖所有自动写入请求（保存任务、完成、排序、复制、删除、恢复、清空垃圾箱、设置、固定文字、上传图片），登录/退出和 GET 的 Sync 不触发；`detail-view.js` 的 `onPageHide` 改为调用 `store.saveTodoOnPageHide`，keepalive fetch 同样计入 `saveStatus`。Web 端展开/收起备注只保存在浏览器本地：`store.setExpanded` 修改当前状态并把选择写入 `localStorage` 的 `ctod.expanded`（按事件 uuid 记录布尔值），不向服务器发送请求；`applyBootstrap` / `refresh()` 拿到任务后由 `_applyExpanded()` 套用本机记住的选择，没有记录时按 `hasNotes` 默认展开，所以刷新或其他设备的修改都不会改变本机各行的展开/收起状态。Web 端未解决的自动保存冲突保存在同一浏览器的 `localStorage`（按用户 `ctod.conflicts.<用户名>`，含动作 `save`/`done`/`delete`、本地行、服务器快照及 `serverHash`），不属于账号数据也不同步到其他浏览器；刷新/重新打开页面时由 `applyBootstrap` 恢复并以最新服务器行刷新服务器快照。排序、复制、恢复、清空垃圾箱和设置/固定文字不发送 `X-Base-Hash`，按原有直接提交。App 端完全手动同步：启动、登录成功和本机修改都不自动同步，只有点击主界面左上方“同步”按钮或登录窗口的立即同步才同步（没有心跳、编辑锁定和周期轮询）。浏览器上传的图片先写入该用户的 `pasted/`，保存任务时转存到 `images/`；超过 24 小时的临时文件在加载用户时清理。

## 地图服务（高德地图）

- Key（“•••” → “高德地图 Key…”，Web服务类型）桌面版保存在 QSettings（Windows 注册表 `HKCU\Software\CToD\CToD\amap`），登录账号后通过 `SyncService` 与服务器账号 `user_settings` 中的 `amap_key` / `amap_secret` 双向同步（两边同时改以账号为准）；Web 版直接按账号保存在服务端 `user_settings`。环境变量 `CTOD_AMAP_KEY` / `CTOD_AMAP_SECRET` 优先。开启数字签名时请求附带 `sig` 参数。Key 不要写进源码或提交到仓库。
- 使用的高德服务：
  - 地图图块：`webrd0x.is.autonavi.com`（不需要 Key，通过 Qt Location 的通用图块插件显示，该插件名为 `osm`，但不访问 OpenStreetMap；图块缓存在应用缓存目录的 `QtLocation/amap`）。这个图块地址不是高德面向第三方公开授权的接口，自用没问题；公开发布或上架前应评估合规性。
  - 搜索：`/v3/place/text`（地点/POI），没有结果时再用 `/v3/geocode/geo`（结构化地址）；结果显示为“名称, 城市区县”。
  - 大头针处地址：`/v3/geocode/regeo`（省名在地级市地址前会去掉）。
  - 导航/打开：`uri.amap.com` 链接，由系统浏览器打开高德地图网页版。
- 坐标系：高德使用 GCJ-02，GPS 使用 WGS-84（国内两者相差几百米）。应用里保存的“纬度, 经度”文字始终是 **WGS-84**，因此旧版本（OpenStreetMap）保存的坐标无需迁移；只在显示到高德地图、发给高德接口时转换（`ctod/common/amap.py`，境外坐标不转换）。
- Web 版（`ctod/platform/web/amap_client.py`、`web/js/geo.js`、`web/js/map.js`）：Key 和签名密钥按账号保存在服务端 `user_settings`，不会发给浏览器；搜索、逆地理和导航/搜索链接由服务端接口 `/api/v1/amap/search|regeo|url` 调用高德 Web 服务；浏览器端负责 WGS-84 ↔ GCJ-02 转换；地图图块由浏览器直接向 `webrd0x.is.autonavi.com` 请求（CSP 允许这些域名），不需要 Key。浏览器的定位按钮使用 `navigator.geolocation`（需要 HTTPS 或 `localhost`）。

## 多语言

- QML 里的界面文字用英文写在 `qsTr()` 中，中文来自 `i18n/ctod_zh_CN.qm`。`.qm` 通过 `translations_rc.py` 内嵌在 Python 代码里，这样打包产物不需要额外的数据文件。
- 默认“跟随系统”：按系统首选语言列表（Windows 显示语言）依次查找第一个支持的语言。任何中文都显示简体中文；列表里都不支持时显示英文。日期格式和日历的星期名称也随所选语言变化。
- 在 “•••” → “语言” 中选择后立即生效，并通过 `QSettings` 保存（Windows 上保存在注册表 `HKCU\Software\CToD\CToD`）。

修改或新增界面文字后，在 `CToD` 目录下：

```powershell
# 1. 提取新文字到 .ts
..\.venv\Scripts\pyside6-lupdate.exe (Get-ChildItem qml -Recurse -Filter *.qml).FullName -ts i18n\ctod_zh_CN.ts -no-obsolete
# 2. 翻译（图形界面，或直接编辑 .ts 中的 <translation>）
..\.venv\Scripts\pyside6-linguist.exe i18n\ctod_zh_CN.ts
# 3. 编译为 .qm 并生成内嵌模块（deploy.sh 打包前也会自动执行这两步）
..\.venv\Scripts\pyside6-lrelease.exe i18n\ctod_zh_CN.ts
..\.venv\Scripts\pyside6-rcc.exe i18n\translations.qrc -o ctod\common\translations_rc.py
```

`tests/common/test_i18n.py` 会检查 .ts 中是否还有未翻译的条目，以及 `translations_rc.py` 是否与 .qm 一致。新增语言时，在 `ctod/common/i18n.py` 的 `LANGUAGES` 里加一项，创建对应的 `i18n/ctod_<code>.ts`，并把 `.qm` 加进 `translations.qrc`。

Web 版另外使用 `web/i18n-web.json` 保存 Web 专用词条（登录、账号、错误提示等；键为英文原文，`%1` 等占位符与 `t()` 共用）。`web_server.py` 启动时把 `i18n/ctod_zh_CN.ts` 和 `web/i18n-web.json` 合并，通过 `GET /api/v1/i18n/<lang>` 提供给前端；修改 `web/i18n-web.json` 后需要重启服务。Web 前端固定使用英文（只加载 `/api/v1/i18n/en`），不再提供语言设置，账号设置里也不再保存语言（`web/i18n-web.json` 中残留的中文词条前端不会使用）。

## 开发环境

- Windows 64 位，Python 3.9 及以上
- 依赖：`pip install -r requirements.txt`（PySide6、windows-toasts、pytest）

文档里的 `..\.venv\Scripts\...` 指**仓库外**自己创建的虚拟环境（仓库根目录是 `CToD`，所以它在 `CToD` 的上一级）。虚拟环境不提交到仓库；没有的话先用 `python -m venv ..\.venv` 建一个，或把命令里的 `..\.venv\Scripts\python.exe` 换成任意已安装依赖的 Python（再把 `..\.venv\Scripts\pyside6-*.exe` 换成该 Python 的 Scripts 目录里的同名工具）。下面的命令都在 `CToD` 目录下执行：

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 运行

```powershell
..\.venv\Scripts\python.exe main.py
```

或在 Git Bash 中用 `start.sh` 在后台启动（输出写到 `CToD/log`，可在任意目录执行）：

```bash
./CToD/start.sh            # 检查依赖，缺少的先安装，然后启动
./CToD/start.sh --check    # 只检查 / 安装依赖，不启动
PYTHON=/path/to/python.exe ./CToD/start.sh   # 指定 Python（默认为 PATH 中的 python）
PIP_INDEX=https://mirrors.aliyun.com/pypi/simple ./CToD/start.sh   # 换 pip 源
```

- 依赖按 `requirements.txt` 检查（按平台标记筛选，如 `windows-toasts` 只在 Windows 上需要；`pytest` 只用于测试，不检查）：未安装或版本低于要求的才用该 Python 的 pip 安装，然后启动；安装失败时不启动。需要 Python 3.9 或更高版本。
- 安装默认用清华镜像（`https://pypi.tuna.tsinghua.edu.cn/simple`，PySide6 包很大，官方源在国内很慢）；用 `PIP_INDEX` 换别的源，`PIP_INDEX= ./CToD/start.sh` 用官方 PyPI，已设置的 `PIP_INDEX_URL` 优先。

Web 版（依赖与 App 相同，不需要 Node.js）：

```powershell
..\.venv\Scripts\python.exe web_server.py --host 127.0.0.1 --port 8080
..\.venv\Scripts\python.exe web_server.py --data-dir D:\data\ctod-web user add alice
..\.venv\Scripts\python.exe web_server.py --data-dir D:\data\ctod-web user list
```

- `user add` / `user passwd` 会交互式提示输入密码；`user passwd` 成功后注销该账号已有会话。公网部署用 `--behind-proxy` / `--secure-cookies` 配合 HTTPS 反向代理，说明见 README「Web 版」和 PLAT.md「Web」。

## 测试与检查

```powershell
..\.venv\Scripts\python.exe -m pytest
..\.venv\Scripts\pyside6-qmllint.exe (Get-ChildItem qml -Recurse -Filter *.qml).FullName
```

测试覆盖：`tests/common/`（模型、存储、备注/链接、图片、剪贴板、提醒、同步、视图状态、高德地图）、`tests/platform/windows/`（窗口大小、AppUserModelID）、`tests/platform/web/`（账号与 CLI、API、同步、序列化、地图客户端、翻译、前端静态检查）；`python -m pytest` 全部通过（基线见 AGENTS.md 第 4 节）。

自动化 UI 脚本（独立脚本，不被 pytest 收集）：

```powershell
..\.venv\Scripts\python.exe tests\ui\ui_full_test.py zh_CN
..\.venv\Scripts\python.exe tests\ui\ui_full_test.py en
..\.venv\Scripts\python.exe tests\ui\web_full_test.py
```

- 桌面版脚本用真实 `QQmlApplicationEngine` 窗口和临时数据库/设置，覆盖日期视图与日历、隐藏日历/已完成、地址列表与日记列表、新增/编辑/校验、备注链接详情与复制、图片查看器右键复制、展开折叠与复制、顺延与锁定行、左滑删除/复制、垃圾箱恢复与清空、长按拖动、快捷键 Ctrl+M/A/D/T/E、菜单、语言切换、测试模式、地图 Key 设置等；截图写到 `.pytest_cache/ui_full_test/<lang>/`（已忽略）。
- Web 版脚本用本地 `web_server.py`、真实 Edge/Chrome 无头模式和 `tests/ui/web_cdp.py`（标准库 WebSocket 实现 CDP，不需要第三方包），覆盖固定英文界面、登录/退出、日历蓝色选中与农历、隐藏日历/已完成记忆、行展开折叠、详细信息页校验、备注链接/数字图标/图片上传、图片查看器右键复制、地址导航、日记排序、锁定复制、左滑删除与垃圾箱、长按拖动、桌面与窄屏布局、已移除接口等（脚本中旧的快捷键检查项待全流程模式清理，见 AGENTS.md 第 5 节）；截图写到 `.pytest_cache/web_full_test/`（已忽略）。需要安装 Edge 或 Chrome。
- 手工验证记录见 PLAT.md「验证状态」。
