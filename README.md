# CToD (PySide6 + QML)

CToD 是一个用 PySide6 + QtQuick/QML 编写的待办事项应用，界面参考 iOS 提醒事项，数据存放在本地 SQLite。
当前在 Windows 上开发和打包；代码按 iOS/Android 可移植的方式编写，Android 版本的系统提醒由 `android/` 中的 Java 代码配合 `AlarmManager` 实现（详见文末）。

本文件是本项目功能与实现的说明文档（另有 [AGENTS.md](AGENTS.md) 只规定改动流程）：功能、架构、平台约束和构建方式都以这里为准，改动代码时必须同步更新这里。

## 功能

- 三种视图，在 “•••” 菜单中切换（启动时为列表视图）：
  - **列表视图**：显示全部未完成的任务，不分日期（包括没有日期的；不包括重复任务“已顺延”的往日记录；日记只显示今天的；地址条目不在这个视图里，它们有单独的地址视图）。此视图不显示已完成任务，菜单中也没有“显示已完成”。列表最上方（座右铭下面）显示**当天**的完成情况：“已完成 3 / 8”、百分比和一条进度条（只统计日期是今天的任务，日记和地址条目不算；今天没有任务时不显示）。设置了座右铭时，以居中的金色大字固定显示在列表上方（仅列表视图；列表上下滚动时座右铭不动）。座右铭可以是多行（设置窗口中按 Enter 换行），每一行都居中显示，行数不限，单行太长时自动折行；首尾的空行和空格会被去掉。
  - **日期视图**：上方为月历，有任务的日期下方有小圆点：当天的任务全部完成为绿色，否则为红色；有日记的日期在它旁边多一个蓝色小点（日记不算任务，不影响红/绿）。切换月份：点 ‹ ›，或在月历上左右滑动（鼠标/手指按住拖动，或触控板双指左右滑；向左为下个月，向右为上个月，日期跟随拖动，新月份从对应一侧滑入；日期视图和“复制”窗口中的日历都支持）。‹ 左边的“今天”按钮回到当前月份并选中今天（已在今天时变灰）。单击某天后，下方列出当天的全部任务（已完成和未完成），**按时间排序**，像 iOS 日历里一天的事件：每行完成圆点的左边有一列时间，上面是开始时间、下面（灰色、小一号）是结束时间（与开始相同时只显示开始时间）；没有设置时间的任务按创建时间排在对应的位置；时间相同的按手工顺序。改了时间的任务会移到新的位置。因为按时间排序，**日期视图里不能长按拖动排序**（列表视图和地址视图仍可以）。**长按日历上的某一天**（约 0.5 秒）即新建当天的任务（同 “+”：只能是今天或之后的日期，测试模式下任意日期）。可以在菜单“筛选”中按“未完成 / 拖延 / 日记”筛选（见下面的“•••”菜单）。选中日期的标题下面显示这一天的完成情况（“已完成 3 / 8”、百分比和进度条，同列表视图；当天没有任务时不显示）。此视图中点 “+” 新建的任务，日期默认为选中的那天；选中今天之前的日期时不显示 “+”（不能在往日新建任务）。
    - 农历（任何界面语言下都用中文）：每天的数字下方显示农历日（初一显示月份，如“冬月”“闰六月”），节日（春节、元宵、端午、七夕、中秋、重阳、腊八、除夕，闰月中的同一天不算）显示为红色，二十四节气显示为橙色；选中日期的标题右侧显示完整农历，如“农历丙午马年十月廿六”。支持 1901-02-19 至 2100-12-31，数据来自香港天文台的公历与农历日期对照表（`todo/lunar_data.py`），范围外不显示。
  - **地址视图**：列出全部地址条目，不分日期（地址不是任务，别的视图里都不显示，日历上也不显示圆点；菜单里的筛选对它不起作用）。这里点 “+” 新建的记录都是地址条目（类型已经确定，新建页里不显示日记/地址开关，“位置”默认打开，填好地址即可），其他视图里的 “+” 仍然新建普通任务。
  - 新建的任务日期默认为今天（日期视图中为选中的那天，或长按的那天），可以在详细信息页的“日期与时间”中修改（见下）。旧版本留下的没有日期的任务在详细信息页显示“无日期”，选了日期后才有日期；它们完成后不会出现在任何视图中。
  - 已完成的任务只能在日期视图中逐条左滑删除（不再提供“清除已完成”）。
  - **往日已完成的任务**（日期早于今天且已完成，包括重复任务留下的已完成副本）作为记录保留，不能再取消完成或修改：圆点、旗子和重复图标不可点；左滑显示“详情”（只读打开详细信息页，顶部提示不能修改，没有 ✓；备注中的图片仍可点击全屏查看）、“复制”和“删除”。“复制”可选“今天”或“其他日期”（日历中选今天或之后的日期，选了之前的日期时提示并且不能复制），复制出一个新的未完成任务：标题、备注（图片另存一份）、位置、优先级和重复规则保持不变，闹钟时间在所选日期仍未过时保留。
- 删除：左滑后点“删除”，确认后任务移到垃圾箱（不会立即永久删除，其图片也保留；提醒会取消）。
- 垃圾箱（“•••” → “垃圾箱”）：按删除时间倒序列出任务。点击某个任务可选择“恢复到 <原日期>”（没有日期的任务为“恢复”）或“恢复到今天”（保留时间和完成状态，恢复后重新预约提醒）。右上角“全部清除”在确认后永久删除垃圾箱中的全部任务及其图片。左上角 “✕” 或 Esc 返回。
- 点击任务前的圆点标记完成（日记是笔记本图标、地址条目是大头针图标，两者都不能标记完成）。任务所在视图会因此不再显示它时（列表视图，或日期视图按“未完成”“拖延”等条件筛选时），约 0.7 秒后该任务从视图中隐藏。
- 自动记录时间（不可修改），单击任务展开时在备注下方显示一行（年/月/日 时:分）：
  - 已完成：“完成于 …”（旧版本完成的任务只显示日期；重复任务留下的已完成副本保留原完成时间）。
  - 完成后又被取消完成（重新打开）：“重新打开于 …”；重复任务进入新的周期时会清除此时间。
  - 其他（新任务）：“创建于 …”。
- 列表行：标题下方单行显示备注的开头部分（其中的图片显示为小图）；点击该行展开，显示全部备注，图片按原位置嵌在文字中，再点一次收起。点击行内的圆点和图标（包括不能点的，如已完成任务的闹钟）不会展开。展开后的备注保留 Tab、缩进、连续空格和换行，与编辑页中的格式一致。
- 点击图片全屏查看：滚轮、双指捏合或双击缩放（最大 8 倍），放大后可拖动查看；右上角 “✕” 或 Esc 关闭。
- 备注中的网址（`http://`、`https://`、`www.`）显示为链接，点击后用系统浏览器打开。
- **手工排序（长按拖动）**：在列表视图和地址视图里（日期视图按时间排序，不能拖动）长按某一行 0.5 秒（手指或鼠标按住不动；先移动过再停住不算，避免左滑按钮或滚动后误拿起），这一行会变蓝并被“拿起”，接着上下拖动即可移动位置，其他行平滑让开，松手后顺序立即保存（数据库里的 `sort_index`），重启后保持。一次拖动可以连续经过任意多行；高度不同的行（如带备注、已展开的行）要拖过一定距离才交换，不会来回跳动；拖到最后一行下面的空白处即放到最后。拖动期间列表本身不滚动，把手指停在列表上下边缘附近，列表会持续滚动（越靠边越快），可以一直拖到屏幕外的位置。筛选（如“仅未完成”、“仅今天”、日期视图的某一天）下拖动只改变当前可见任务之间的相对顺序，被隐藏的任务位置不变。新任务排在最后。原来的 “•••” → “排序”菜单已移除。
- 在任务上向左滑动，出现“编辑”和“删除”两个圆角按钮（编辑在前），松手后按钮保持打开；按钮只显示在行移开后露出的那一段，往右拖着收起（从按钮上或行上拖都行）的过程中不会和行上的旗子/重复/闹钟图标叠在一起。Windows 上触控板双指左右滑动与鼠标按住左右拖动效果相同：向左滑打开这些按钮，向右滑收起（鼠标的水平滚轮同样有效）；以上下为主的滑动仍滚动列表。
- 点右下角 “+” 新增任务，或左滑后点“编辑”，都会打开“详细信息”页：
  - 左上角 “✕” 取消（有未保存的修改时会先确认“放弃更改？”，Esc 键同样）；右上角 “✓” 保存（标题为空时不可点）。
  - 内容：标题；日记事件类型 / 地址事件类型（开关，见下；地址条目和从地址视图新建的记录不显示这些开关）；备注（图片与文字混排，见“图片”一节）；日期与时间（见下）；闹钟（开关 + 时间滚轮，日期就是任务的日期）；重复（单独一栏）；优先级（紧急 / 普通 / 不着急，新任务默认普通）；位置（文字）。
  - “日期与时间”（在备注下面、闹钟上面；地址条目没有这一栏）：
    - “日期”：点一下展开日历选日期，**只能选今天或之后的日期**（之前的日期是灰色的，点不动；测试模式下可以选任意日期）。没有选日期的新任务就是当天。改了日期后闹钟也跟着到新的日期。
    - “时间”开关：打开后出现“开始”和“结束”两行，点哪一行就展开对应的时间滚轮。打开时默认从下一个整点开始、持续一小时（不跨过当天 23:59）；改开始时间时持续时间保持不变。**只能选现在之后的时间**（选的日期是今天时，早于当前这一分钟的开始/结束时间会提示“该时间已过，不能设置”，不能保存；测试模式下可以选之前的时间），结束时间不能早于开始时间。只检查改过的部分：以前的任务原有的时间不影响保存，但改了日期等于重新选了时间。
    - 不打开“时间”时，开始和结束时间都是任务的**创建时间**（日期视图按这个时间排序和显示）。
  - “日记事件类型”（`Diary Event Type`）：打开后这条记录是日记。日记不能标记完成（列表行左侧不显示完成圆点，而是一个灰色的笔记本图标），也没有闹钟、重复和优先级（这三栏在详细信息页中隐藏，保存时一律清空，原有的值在应用启动时会被清掉；列表行上也不显示旗子、重复和闹钟图标）。日记也**没有“拖延 N 天”和“今天/之前/未来”标签**（它不算任务，永远不会“延期”）。列表视图里只显示**今天**的日记（以前日期的日记不会堆在列表里），要看其它日期就在日期视图中点开那一天，或用筛选“仅日记”列出全部日记。其他（日期、备注与图片、位置）和普通任务相同；日历上有日记的日期会多一个蓝色小点。
  - “地址事件类型”（`Address Event Type`）：打开后这条记录是地址条目（一个地点，比如常去的地方）。和日记一样不能标记完成（列表行左侧是灰色大头针图标而不是完成圆点），也没有闹钟、重复和优先级（这三栏隐藏，保存时清空；列表行上只剩导航图标，也没有“拖延 N 天”和“今天/之前/未来”标签）。地址条目代表一个地点，所以**地址条目的“位置”永远是打开的，而且不显示“位置”开关**：打开“地址”（或在地址视图新建）时位置输入框直接出现并拿到焦点，填好地址（可以点地图图标选）后行上就有导航图标（点它出发去那里）。地址条目只在**地址视图**中出现（见上面“地址视图”）。**地址类型是永久的**：地址条目创建之后不能再改回普通任务，所以一旦打开“地址”（新建普通任务时也一样），这个开关立刻消失，编辑地址条目时详细信息页里也没有“日记/地址”这两个开关（数据层也不会把标记改掉）。普通任务两个开关都显示，可以变成日记或地址；日记条目只显示“日记”开关（可以关掉变回普通任务，关掉后才能再打开“地址”）。
  - 位置输入框右侧有地图图标（Windows 和 iOS 都显示），点击打开“选择位置”地图（高德地图，见“地图服务”一节）：
    - 顶部搜索框输入地名后回车，或点右侧的“搜索”按钮（手机上没有回车键时用），地图移到搜索结果；也可以直接拖动地图、用右侧的 “＋”/“−” 按钮（或双指捏合、桌面滚轮、双击）缩放，把中心的红色大头针对准目标。地图停下约 0.8 秒后查询大头针处的地址，显示在底部。位置里已有经纬度时，打开地图会直接查询该处地址。
    - 在手机上这一页铺满整个窗口，所以顶部一行会避开系统状态栏、底部一行避开导航栏（用 Qt 的 `SafeArea.margins`），不会被系统图标压住。
    - 右上角 “✓” 把该地址填入位置；查不到地址时填入经纬度。左上角 “✕” 或 Esc 取消。
    - 底部“在地图中打开”：在高德地图（Windows 为浏览器网页，手机上为高德 App）中打开当前搜索词、地址或坐标。外部地图无法把选中的地址传回应用，如需使用请手动复制。
    - 右下角定位按钮把地图移到当前位置并查询地址（Windows 使用系统定位服务，需在“设置 → 隐私和安全性 → 位置”中开启；iOS 使用 GPS；Android 需要系统的“位置信息”开关打开并已授予定位权限）。定位失败时底部按原因提示：“请先在系统设置中打开‘位置信息’，然后重试”（系统定位关闭）、“CToD 没有定位权限，请在系统设置中允许”、“还没有定位结果，请到能看到天空的地方重试”（超时），其他原因是“无法获取当前位置”。
    - 搜索和大头针处地址需要高德 Key；没有 Key 时地图仍可拖动选点（✓ 填入经纬度），底部提示先在 “•••” 菜单中设置 Key。
    - 地图图块和地址查询需要联网，使用系统代理设置（含 PAC）。
  - “闹钟”：打开后默认为该任务上次设置的闹钟时间（关闭闹钟后仍会记住），从未设置过则为当前时间（下一分钟）；展开时间滚轮设置时间。新设置或修改的闹钟时间已过时，下方提示“该时间已过，不能设置”，此时不能保存。关闭后不提醒（任务仍在原来的日期）。不再提供“紧急”。
  - “重复”：打开后选择类型并设置数值：每 N 分钟（1–59）、每 N 小时（1–23）、每 N 天（1–365），或每年（无数值）；分钟和小时不能组合。旧版本的重复任务为每 1 天。应用运行时每分钟检查一次，启动时也检查：
    - 每 N 天 / 每年（与闹钟时间互不影响）：有日期的任务在日期过去后移到下一次（今天或之后的第一个周期日，如每 3 天：12-04 → 12-07；每年为明年同月同日，2 月 29 日在平年为 2 月 28 日），并恢复为未完成，闹钟（时间和开关）、优先级等设置保持不变。原日期留下一条副本（不重复，图片另存一份）：
      - 当天已完成：副本为已完成，拖延次数清零。
      - 当天未完成：副本标为“已顺延”（日期视图中显示橙色箭头、灰色标题和“已顺延”标签，不能再标记完成，也不提醒），任务的拖延次数加上错过的周期数（每天重复时即经过的天数）。
    - 没有日期的每 N 天 / 每年任务：完成后过了一个周期（完成那天起 N 天 / 一年）恢复为未完成（重新出现在列表里），并在完成那天留下一条已完成的副本；未完成的保持不变。
    - 每 N 分钟 / 小时：按固定时间表重复，选择这两种类型时必须设置**开始时间**（时间滚轮；日期为任务当天，任务日期已过时为今天），且必须晚于当前时间，否则提示“该时间已过，不能设置”，不能完成/保存；已有时间表时默认显示其下一个时间点。从开始时间起每隔 N 分钟/小时为一个时间点；每到一个时间点，任务恢复为未完成，开着的闹钟移到下一个时间点（开着闹钟时闹钟时间就是时间点，每个时间点都提醒；没有闹钟就不响铃）。上一个周期没有完成时拖延次数 +1（应用关闭期间错过的时间点也计入），完成了则清零；不留副本。修改类型/数值/开始时间或重新设置闹钟时间时时间表重新开始，改其他内容不影响。应用关闭时只预约了下一个时间点的提醒。
    - 应用关闭期间跨过多个周期时，下次启动直接处理到当前，中间的周期不补记录；移到新的周期后才会预约新的提醒。
  - 手机上的输入法：详细信息页可以上下滑动。键盘弹出时页面会多出键盘占用的高度（`Qt.inputMethod.keyboardRectangle`，Android 报的是物理像素，要除以 `Screen.devicePixelRatio` 换算；另外多留 80 逻辑像素，因为 Qt 报的矩形不含输入法自己那行工具栏），所以下半部分（备注的加图片按钮、位置、地图按钮等）都能滑到键盘上方；正在输入的输入框（标题 / 备注 / 位置）会自动滚到键盘上方，行展开或备注变高后会再滚一次。键盘收起后一切恢复原样。
  - 详细信息页打开时直接关闭窗口，标题不为空就会保存修改。
- 列表中每行右侧只显示图标（不再显示文字标签，图片也不显示标记）：
  - 每行都有旗子图标表示优先级：紧急红色、普通蓝色、不着急灰色；点击后在菜单中选择优先级。
  - 有日期的任务在标题后显示时间标签：日期早于今天为“之前”（灰色），今天为“今天”（绿色），晚于今天为“未来”（蓝色）。
  - 未完成的任务被拖延时，标题后显示拖延标签，数值越大颜色越深：普通任务为“拖延 N 天”（按其日期以来的天数），每 N 天 / 每年重复的任务为连续错过的周期数，每 N 分钟 / 小时重复的任务为“拖延 N 次”。
  - 每行都有“重复”图标，颜色表示类型：每 N 分钟紫色、每 N 小时橙色、每 N 天蓝色、每年绿色，关闭为浅灰；鼠标悬停显示规则（如“重复: 每 2 小时”）。点击图标弹出“重复”窗口，可开关重复、选择类型和数值，“完成”后生效。
  - 每行都有闹钟图标：闹钟开启且未到时间为绿色，关闭或已过时间为浅灰；鼠标悬停显示日期和时间。点击开启的闹钟即关闭；点击关闭的闹钟弹出时间选择窗口（默认为上次的闹钟时间，没有则为当前时间），“完成”后在任务当天（没有日期的任务为今天）的该时间开启闹钟；所选时间已过时（包括日期在今天之前的任务）提示“该时间已过，不能设置”，“完成”不可点。
  - 任务标记完成后闹钟即取消（即使还没到时间），图标显示为带斜杠的闹钟，且不能点击；“已顺延”的往日记录同样不能设置闹钟。
  - 有位置时在时间标签（今天/之前/未来）前显示导航图标，点击后发起到该位置的驾车导航：打开高德地图路线（Windows 为浏览器网页，Android 上直接打开高德 App 的路线规划）。位置是地址时先通过高德搜索得到坐标；搜不到或没有 Key 时改为打开高德搜索。日记和地址条目的行上没有旗子、重复和闹钟图标，地址条目就只有这个导航图标（整行只剩：大头针、标题、导航）。
- 到时间弹出系统提醒（见“提醒”一节）。
- 右上角 “•••” 菜单：列表视图 / 日期视图 / 地址视图；筛选（列表视图和日期视图；地址视图中不可用）：
  - 筛选作用于当前视图，列表视图和日期视图**各自记住自己的筛选**，互不影响。
  - 没有“全部”菜单项：有筛选时列表上方会显示筛选条，点它右边的 “✕” 就回到全部（“多选…”窗口里“清除”后再点“筛选”也一样）。
  - “仅” → 仅今天 / 仅之前 / 仅未来 / 仅拖延 / 仅日记：**只按这一个条件**筛选，替换掉之前的条件。日期视图里是“仅未完成 / 仅拖延 / 仅日记”（那一天已经由日历选定，今天/之前/未来对它没有意义；“仅未完成”只在日期视图中有，列表视图本来就不显示已完成任务）。原来日期视图菜单里的“隐藏/显示已完成”就是现在的“仅未完成”。
  - “多选…”：弹出筛选窗口，勾选任意几个条件（列表视图：今天、之前、未来、拖延、日记；日期视图：未完成、拖延、日记），再选“显示满足以下条件的任务”：**任一条件**（默认，满足其中一个就显示，比如“今天 或 拖延”= 今天要做的加上拖着没做的）或**全部条件**（同时满足才显示，比如“今天 且 日记”= 今天的日记）。点“筛选”生效，“取消”不改变当前筛选，“清除”取消全部勾选。
  - 有条件筛选时，列表上方（列表视图在完成度进度条下面，日期视图在当天完成度下面）显示一行蓝色的“筛选：今天 或 拖延”，点它重新打开筛选窗口修改，点右边的 “✕” 回到全部。
  - 条件按任务日期判断，没有日期的任务只满足“拖延”；“未完成”是还没标记完成的（日记不能完成，所以算未完成）；“日记”只看日记，日记永远不算“拖延”；列表视图里以前日期的日记只在勾了“日记”时出现（不会因为“之前”就出现）。筛选里不能挑某一天，要看某一天的任务用日期视图。筛选不保存，重启后为全部（日期视图显示已完成）。

  “更多”：座右铭（设置… / 显示或隐藏）、垃圾箱、高德地图 Key…、语言（跟随系统 / 简体中文 / English）、关于。不再有“排序”菜单。

## 关于与测试模式

- “••• → 更多 → 关于”显示版本（当前 1.0.0）和作者（Cil）。版本号和作者只在 `todo/__init__.py` 中修改；`deploy.sh` 打包时也写入 exe 的文件属性（右键 → 属性 → 详细信息）。
- **测试模式**：在“关于”窗口中连续快速点击版本号 5 次（每两次之间不超过 1.5 秒）开启，“关于”中显示说明，主页左上角显示橙色“测试模式”标签。测试模式下：
  - 日期视图中选中今天之前的日期也显示 “+”，可在往日添加任务；
  - 往日已完成的任务不再锁定：可以编辑（详细信息页不是只读）、取消完成、改优先级和重复，左滑显示“编辑”和“删除”（没有“复制”）。
  - 闹钟和按分钟/小时重复的开始时间仍必须晚于当前时间。
- 测试模式不保存，也不能手动关闭：每次启动都是正常模式。

## 地图服务（高德地图）

- 在 “•••” → “高德地图 Key…” 中填入高德开放平台的 **Web服务** 类型 Key（“Web端(JS API)” 类型的 Key 不能用于这些接口）后，地图选点中的地点搜索和大头针处地址查询才能使用；导航到地址时也用它把地址转换为坐标。地图图块、导航链接和“在地图中打开”不需要 Key。
  - 如果在控制台为该 Key 开启了数字签名，同时填写“数字签名私钥”，请求会附带 `sig` 参数。
  - Key 保存在 QSettings（Windows 注册表 `HKCU\Software\CToD\CToD\amap`）。也可以用环境变量 `CTOD_AMAP_KEY` / `CTOD_AMAP_SECRET` 提供，环境变量优先。Key 不要写进源码或提交到仓库。
- 使用的高德服务：
  - 地图图块：`webrd0x.is.autonavi.com`（不需要 Key，通过 Qt Location 的通用图块插件显示，该插件名为 `osm`，但不访问 OpenStreetMap；图块缓存在应用缓存目录的 `QtLocation/amap`）。这个图块地址不是高德面向第三方公开授权的接口，自用没问题；公开发布或上架前应评估合规性。
  - 搜索：`/v3/place/text`（地点/POI），没有结果时再用 `/v3/geocode/geo`（结构化地址）；结果显示为“名称, 城市区县”。
  - 大头针处地址：`/v3/geocode/regeo`（省名在地级市地址前会去掉）。
  - 导航/打开：`uri.amap.com` 链接，手机上已安装高德地图 App 时会直接打开 App。
- 坐标系：高德使用 GCJ-02，GPS 使用 WGS-84（国内两者相差几百米）。应用里保存的“纬度, 经度”文字始终是 **WGS-84**，因此旧版本（OpenStreetMap）保存的坐标无需迁移；只在显示到高德地图、发给高德接口时转换（`todo/amap.py`，境外坐标不转换）。
- 高德的境外数据很少，境外地点可能搜不到，可以直接拖动地图选点（保存为经纬度）。Web服务 Key 有每日调用量和并发限制，以控制台为准。

## 图片

- 图片是备注内容的一部分，和文字按顺序排列：每张图片就像一个字，可以插在文字中间，一行可以放多张（按比例缩放到最大 120×90 显示）。
- 备注下方的图片按钮在光标处插入图片（备注没有焦点时插在末尾）；用退格/删除键像删字一样删除图片；点击图片全屏查看。
- 存储：备注文字中每张图片的位置是一个 U+FFFC（对象替换字符），图片文件名按相同顺序保存在 `images` 列。旧版本中单独保存的图片在打开时显示在文字之后。
- 选中的图片会复制到应用数据目录下的 `images/`，文件名随机生成；原文件可以移动或删除，不影响任务。
- 从任务中移除图片、在垃圾箱中“全部清除”时，对应的图片文件会一并删除（删除到垃圾箱时保留）。
- 支持 png、jpg/jpeg、gif、bmp、webp。选择图片使用系统文件对话框；在 iOS 上对应系统的文件或照片选择器，这一点未在 iOS 上验证。Android 上用自带的 `ImagePickActivity` 打开系统图片选择器（可多选），见“以后构建 Android 版”。
- 粘贴：在备注中按 Ctrl+V（macOS 为 ⌘V），如果剪贴板里是图片（截图、浏览器“复制图片”）或复制的图片文件，就在光标处插入这些图片；剪贴板里有文字时照常粘贴文字（Office 复制文字时附带的图片会被忽略）。截图类图片先保存为数据目录下 `pasted/` 中的 PNG，保存任务时复制到 `images/`；`pasted/` 在每次启动时清空。iOS 上通过系统编辑菜单“粘贴”是否同样生效**未验证**。

## 提醒

- 开启了闹钟（有时间）的未完成任务在“日期 + 时间”提醒；只有日期、没有时间的任务不提醒。已完成或已过期的任务不提醒。
- 保存、标记完成/取消完成、删除时自动更新；启动时会按数据库重新同步全部提醒。
- **Windows**：通过 `windows-toasts` 向系统预约通知，应用完全退出后也会按时弹出。旧版本中标为紧急的任务仍使用闹钟样式（通知停留在屏幕上、循环响铃，直到点“关闭”），在详细信息页保存或在列表中重设闹钟后变为普通提醒。每次启动时会在注册表 `HKCU\Software\Classes\AppUserModelId\CToD.CToD` 写入通知来源名称“CToD”和图标（数据目录中的 `icon.png`，从 `res/wawaj.png` 复制，单文件版退出后也能找到；无需管理员权限）；改名前的 `TodoApp.TodoApp` 及其中预约的提醒会被移除，并按新名称重新预约。
  - 用源码运行时，所用 Python 必须安装 `windows-toasts`（`pip install -r requirements.txt`），否则提醒功能静默关闭，其他功能不受影响。
- **iOS**：通过 `rubicon-objc` 调用 `UNUserNotificationCenter` 预约本地通知；首次启动时系统会请求通知权限。这部分代码**未在 iOS 上验证**，部署步骤见文末。
- 位置只作为文字保存（地图选点也只保存地址文字），不做“到达地点时提醒”。

## 系统托盘（Windows）

- 在 Windows 上运行时（打包的 exe 和 `python main.py` 都是），任务栏右下角通知区域显示应用图标（`res/wawaj.png`，鼠标悬停显示“CToD”）。单击或双击图标显示并激活窗口（窗口已隐藏或最小化时恢复）；右键菜单有“打开 CToD”和“退出”。
- 点击窗口的关闭按钮（或 Alt+F4）时弹出“关闭 CToD”窗口，每次都询问：
  - “最小化”：隐藏窗口，应用继续在托盘中运行（重复任务照常按时滚动），点托盘图标恢复；
  - “退出”：退出应用（详细信息页打开时，标题不为空就先保存修改）；托盘菜单中的“退出”同样处理；
  - “取消”：不关闭。
- 托盘使用 `Qt.labs.platform`（Windows 原生托盘和菜单，不需要 Qt Widgets），代码在 `qml/TrayIcon.qml`，只在 Windows 上加载；托盘不可用时关闭窗口直接退出，不再询问。iOS 上没有托盘，也不询问。

## 应用图标

图标原图为 `res/wawaj.png`（350×350）。修改后执行 `..\.venv\Scripts\python.exe res\make_icons.py` 重新生成：

- `res/wawaj.ico`：Windows 可执行文件图标（16–256 像素多个尺寸），在 `pysidedeploy.spec` 的 `icon` 中引用。
- `res/ios/Assets.xcassets`：iOS 应用图标（单张 1024×1024，无透明通道；由 350×350 放大，换成更高分辨率的原图效果更好），需在 Xcode 中加入工程（见“以后构建 iOS 版”）。
- `res/android/icon.png`：Android 启动图标（512×512），由 `./deploy.sh android` 临时填入 `pysidedeploy.spec` 的 `icon`。

运行时窗口图标直接使用 `res/wawaj.png`。在 Windows 上应用还设置了自己的 AppUserModelID，所以用 `python main.py` 运行时任务栏也显示该图标（而不是 Python 的图标）；系统通知也显示该图标（见“提醒”）。

## 目录结构

```
todo_app/
├── main.py                  # 入口：数据目录与改名迁移、创建模型和 QML 引擎
├── todo/
│   ├── __init__.py          # 版本号 __version__ 和作者 __author__（“关于”和 exe 文件属性使用）
│   ├── storage.py           # TodoRepository：sqlite3 增删改查、完成状态、日期/时间/开始结束时间（start_time/end_time）/优先级/重复/位置/图片/日记/地址/手工排序（sort_index）、垃圾箱（不依赖 Qt）；旧版的“紧急”在升级时转为紧急优先级
│   ├── model.py             # TodoListModel：任务列表模型（含备注链接化、只改提醒的 setReminder）；move_row 手工拖动排序（beginMoveRows + 存库）；roll_repeats 按周期（分钟/小时/天/年）刷新重复任务；remove/restore/emptyTrash 垃圾箱；TrashModel：垃圾箱列表；TodoFilterModel：按日期筛选（filters 为 today/earlier/future/uncompleted/delayed/diary 的任意组合，matchAll 决定满足任一/全部，filterOnly 只留一个条件）、隐藏已完成任务、addressView 只留地址条目（其余视图隐藏它们）、byTime 按开始时间排序（日期视图；时间相同按手工顺序，时间改了用 rowsMoved 移到新位置）、moveTodoToRow 把拖动落到源模型；它是自己维护行映射的平铺代理（QAbstractProxyModel，不用 QSortFilterProxyModel：后者把移动行转成 layoutChanged，QML 列表会重建所有行、正在拖的行随之丢失），源模型的移动原样转发为 rowsMoved；StartTimeRole/EndTimeRole 为开始/结束时间（没选时间时为创建时间）；dueDays 供日历圆点使用，dayCounts 供完成度进度条使用
│   ├── images.py            # ImageStore：把图片（含 Android content:// URI）复制到数据目录并管理其文件
│   ├── picker.py            # ImagePicker：Android 选择图片（监视 picked/ 目录，见“以后构建 Android 版”）
│   ├── clipboard.py         # ImagePaster：从剪贴板取图片（备注中 Ctrl+V）
│   ├── notes.py             # NotesEditor：备注编辑器中图文混排的读写（图片位置用 U+FFFC 标记）
│   ├── location.py          # LocationService：定位权限、当前位置、反向地理编码（地图选点的定位按钮）
│   ├── amap.py              # AmapService：高德 Web服务（搜索、逆地理编码、导航链接）、WGS-84 ↔ GCJ-02 坐标转换
│   ├── reminders.py         # 提醒：按模型变化同步系统提醒；Windows / iOS 通知实现、Android 提醒表（reminders.json）
│   ├── i18n.py              # LanguageManager：选择语言、加载翻译、切换后实时刷新界面
│   ├── prefs.py             # Preferences：座右铭（保存在 QSettings）
│   ├── lunar.py             # 农历：农历日期、节气、节日（LunarCalendar 供日期视图使用）
│   ├── lunar_data.py        # 1901–2100 农历月份与节气数据（由香港天文台对照表生成）
│   └── translations_rc.py   # 由 i18n/translations.qrc 生成，内嵌 .qm 翻译（不要手动修改）
├── qml/
│   ├── Main.qml             # 主窗口：StackView 在主页、详细信息页和垃圾箱页之间切换；图片全屏查看；关闭时询问最小化/退出
│   ├── TrayIcon.qml         # Windows 通知区域（托盘）图标和右键菜单
│   ├── TodoListPage.qml     # 主页：“•••” 菜单、列表视图 / 日期视图（日历 + 当日任务）/ 地址视图、当天完成度（已完成/总数 + 进度条）、右下角 “+”
│   ├── TodoDelegate.qml     # 列表行：日期视图中左边的开始/结束时间列、完成圆点（日记是笔记本、地址是大头针）、闹钟/导航图标、备注（单行/展开，图文混排）、左滑编辑/删除
│   ├── TodoDetailPage.qml   # 详细信息页：✕ / ✓、标题、日记/地址开关、图文混排的备注、日期与时间（开始/结束）、闹钟、重复、位置；输入法弹出时自动滚动
│   ├── RepeatEditor.qml     # 重复类型和数值（详细信息页和列表行的“重复”窗口共用）
│   ├── ReminderPopup.qml    # 点击（关闭的）闹钟图标弹出的时间选择窗口
│   ├── MapPicker.qml        # 地图选点（Qt Location + 高德地图；搜索框 + 搜索按钮，顶部/底部避开系统状态栏）
│   ├── CalendarPicker.qml   # 日历（日期视图、详细信息页的日期；可显示任务圆点和农历；左右滑动切换月份；长按某天发出 held；minimumDay 之前的日期变灰不可选）
│   ├── SideWheelArea.qml    # 触控板双指左右滑动（水平滚轮）识别，列表行和日历共用
│   ├── TimePicker.qml       # 时间滚轮（同上）
│   ├── Icon.qml             # 单色矢量图标（Material Design 图标路径，Apache 2.0）
│   └── maps.js              # 解析位置中的“纬度, 经度”文字
├── i18n/                    # 翻译：todo_zh_CN.ts（源文件）、todo_zh_CN.qm（编译结果）、translations.qrc
├── res/                     # 应用图标：wawaj.png（原图）、wawaj.ico（Windows）、ios/（iOS）、android/（Android）、make_icons.py
├── android/src/org/ctod/ctod/  # Android 提醒（CtodActivity、ReminderScheduler、ReminderReceiver、ReminderRingService、ReminderAlarmActivity）、地图跳转（MapLinkActivity）和图片选择（ImagePickActivity）
├── tests/                   # pytest 单元测试
├── deploy.sh                # 打包脚本：Windows（默认）/ Android / iOS
├── pysidedeploy.spec        # pyside6-deploy / pyside6-android-deploy / pyside6-ios-deploy 配置
├── AGENTS.md                # 仓库约定：README 必须随代码更新、成对修改的文件、架构不变量、验证方法
└── requirements.txt
```

数据目录：`QStandardPaths.AppDataLocation`，Windows 上为 `%APPDATA%\CToD\CToD\`，其中有数据库 `todos.db`、图片目录 `images\` 和粘贴图片的临时目录 `pasted\`。
旧版本创建的数据库在启动时会自动补上新增的列。

**从 TodoApp 改名为 CToD**：首次以 CToD 启动时，如果新目录中还没有数据库，会把 `%APPDATA%\TodoApp\TodoApp\todos.db` 复制过来，并迁移语言设置。旧目录保留作为备份，确认无误后可以手动删除。

## 多语言

- QML 里的界面文字用英文写在 `qsTr()` 中，中文来自 `i18n/todo_zh_CN.qm`。`.qm` 通过 `translations_rc.py` 内嵌在 Python 代码里，因为 iOS 打包只复制 `.py` 和 QML 文件。
- 默认“跟随系统”：按系统首选语言列表（Windows 显示语言 / iOS 首选语言）依次查找第一个支持的语言。任何中文都显示简体中文；列表里都不支持时显示英文。日期格式和日历的星期名称也随所选语言变化。
- 在 “•••” → “语言” 中选择后立即生效，并通过 `QSettings` 保存（Windows 上保存在注册表 `HKCU\Software\CToD\CToD`）。

修改或新增界面文字后，在 `todo_app` 目录下：

```powershell
# 1. 提取新文字到 .ts
..\.venv\Scripts\pyside6-lupdate.exe (Get-ChildItem qml\*.qml) -ts i18n\todo_zh_CN.ts -no-obsolete
# 2. 翻译（图形界面，或直接编辑 .ts 中的 <translation>）
..\.venv\Scripts\pyside6-linguist.exe i18n\todo_zh_CN.ts
# 3. 编译为 .qm 并生成内嵌模块（deploy.sh 打包前也会自动执行这两步）
..\.venv\Scripts\pyside6-lrelease.exe i18n\todo_zh_CN.ts
..\.venv\Scripts\pyside6-rcc.exe i18n\translations.qrc -o todo\translations_rc.py
```

`tests/test_i18n.py` 会检查 .ts 中是否还有未翻译的条目，以及 `translations_rc.py` 是否与 .qm 一致。新增语言时，在 `todo/i18n.py` 的 `LANGUAGES` 里加一项，创建对应的 `i18n/todo_<code>.ts`，并把 `.qm` 加进 `translations.qrc`。

## 环境

- Windows 64 位，Python 3.9 及以上
- 依赖：`pip install -r requirements.txt`（PySide6、windows-toasts、pytest）

文档里的 `..\.venv\Scripts\...` 指**仓库外**自己创建的虚拟环境（仓库根目录是 `todo_app`，所以它在 `todo_app` 的上一级，即 `D:\dev\projects\.venv`）。虚拟环境不提交到仓库；没有的话先用 `python -m venv ..\.venv` 建一个，或把命令里的 `..\.venv\Scripts\python.exe` 换成任意已安装依赖的 Python（再把 `..\.venv\Scripts\pyside6-*.exe` 换成该 Python 的 Scripts 目录里的同名工具）。下面的命令都在 `todo_app` 目录下执行：

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 运行

```powershell
..\.venv\Scripts\python.exe main.py
```

或在 Git Bash 中用 `start.sh` 在后台启动（输出写到 `todo_app/log`，可在任意目录执行）：

```bash
./todo_app/start.sh            # 检查依赖，缺少的先安装，然后启动
./todo_app/start.sh --check    # 只检查 / 安装依赖，不启动
PYTHON=/c/python/3.9.4/python.exe ./todo_app/start.sh   # 指定 Python（默认为 PATH 中的 python）
PIP_INDEX=https://mirrors.aliyun.com/pypi/simple ./todo_app/start.sh   # 换 pip 源
```

- 依赖按 `requirements.txt` 检查（按平台标记筛选，如 `windows-toasts` 只在 Windows 上需要；`pytest` 只用于测试，不检查）：未安装或版本低于要求的才用该 Python 的 pip 安装，然后启动；安装失败时不启动。需要 Python 3.9 或更高版本。
- 安装默认用清华镜像（`https://pypi.tuna.tsinghua.edu.cn/simple`，PySide6 包很大，官方源在国内很慢）；用 `PIP_INDEX` 换别的源，`PIP_INDEX= ./todo_app/start.sh` 用官方 PyPI，已设置的 `PIP_INDEX_URL` 优先。

## 测试与检查

```powershell
..\.venv\Scripts\python.exe -m pytest
..\.venv\Scripts\pyside6-qmllint.exe (Get-ChildItem qml\*.qml)
```

## 打包 Windows 可执行程序

`deploy.sh` 用一个参数选择目标平台：`windows`（默认）、`android`、`ios`，后面跟该平台的选项。在 Git Bash 中执行（会先编译翻译、跑测试，再清理缓存并打包）：

```bash
./deploy.sh                       # 文件夹版 CToD.dist/CToD.exe，无黑框（默认）
./deploy.sh --onefile             # 单文件 CToD.exe
./deploy.sh --console             # 显示命令行黑框（可与 --dist / --onefile 组合）
./deploy.sh --skip-tests          # 跳过测试
./deploy.sh windows --onefile     # 目标平台也可以显式写出（同 ./deploy.sh --onefile）
PYTHON=/path/to/python.exe ./deploy.sh   # 指定 Python；不指定时依次找 ../.venv 和仓库内的 .venv
```

脚本会按选项临时修改 `pysidedeploy.spec`，打包完恢复原样，避免把本机绝对路径写进去。也可以手动执行：

```powershell
..\.venv\Scripts\pyside6-deploy.exe main.py -c pysidedeploy.spec -f
```

默认输出为 `todo_app\CToD.dist\` 文件夹（standalone 模式），双击其中的 `CToD.exe` 运行，分发时要拷贝整个文件夹。

- 默认加 `--windows-console-mode=disable`，启动时不会弹出命令行黑框。Nuitka 默认会创建控制台窗口，pyside6-deploy 不会改这个默认值。
- 默认不用单文件（onefile）模式：单文件 exe 运行时要先解压自身，且没有控制台窗口，这类程序容易被杀毒/终端安全软件误报。在本机测试时，单文件版刚生成就被删除，文件夹版不会。
- 因为不显示控制台，启动出错时看不到报错。排查问题时可以用 `./deploy.sh --console` 打包，查看输出。

- 必须显式传入 `main.py`。如果只传 `-c pysidedeploy.spec`，当前版本的 PySide6（6.10）不会把 QML 文件打进包里，运行时会报 `Main.qml: No such file or directory`。
- 首次运行会安装 Nuitka；如果没有 C 编译器，Nuitka 会自动下载 MinGW（spec 中已加 `--assume-yes-for-downloads`）。
- pyside6-deploy 会把项目下的所有子目录作为数据打包，所以不要在 `todo_app` 下放无关目录（`tests`、`deployment` 会被自动排除；pytest 缓存已通过 `pytest.ini` 关闭）。之前的打包输出（`*.dist`，包括改名前的 `TodoApp.dist`）也会被打进去：`deploy.sh` 会先删掉它们，手动打包时要自己先删。
- 手动运行后，工具会把 `python_path`、`icon` 写成本机绝对路径；提交时把 `python_path` 清空、`icon` 改回 `res/wawaj.ico`（`deploy.sh` 会自动恢复）。

## 以后构建 iOS 版

在 Windows 上无法构建 iOS 版。需要一台 macOS 机器（或 CI 上的 macOS runner），并准备：

1. 完整的 Xcode（包含 iOS SDK 和模拟器）
2. Python 3 + 桌面版 PySide6，用来运行 `pyside6-ios-deploy`
3. PySide6/shiboken6 的 **iOS wheel**（真机用 `ios_arm64`，Apple Silicon 模拟器用 `ios_arm64_simulator`），从
   <https://download.qt.io/official_releases/QtForPython/pyside6/> 下载，或用 `qtpip download PySide6 --ios --arch arm64 --platform device` 获取
4. 装到真机需要 Apple Developer Team ID；只跑模拟器不需要

然后执行（`deploy.sh ios` 会先编译翻译、跑测试，再生成工程；`pysidedeploy.spec` 在生成期间被临时修改，结束后恢复）：

```bash
cd /path/to/todo_app
WHEEL_PYSIDE=~/wheels/PySide6-*-ios_arm64.whl \
WHEEL_SHIBOKEN=~/wheels/shiboken6-*-ios_arm64.whl \
./deploy.sh ios --team-id=<TEAM_ID>     # 只跑模拟器时省略 --team-id

./deploy.sh ios --skip-tests            # 跳过 pytest
./deploy.sh ios --no-rubicon            # 不自动下载 rubicon-objc（没有提醒）
./deploy.sh ios --dry-run               # 只显示会生成的文件，不写工程
```

工具只生成 Xcode 工程（`deployment/<platform tag>/CToD.xcodeproj`），不会打包、签名，之后在 Xcode 里构建、签名并运行。目标平台由 wheel 的平台标记决定，不能在命令行选择：用 `ios_arm64_simulator` 的 wheel 生成的就是模拟器工程。

应用图标：pyside6-ios-deploy 没有设置图标的选项，而且每次运行都会重新生成工程，所以每次生成后在 Xcode 中：

1. 把 `res/ios/Assets.xcassets` 拖进工程（勾选 “Copy items if needed” 和应用的 target）；
2. 在 target 的 *General → App Icons and Launch Screen* 中把 *App Icon* 设为 `AppIcon`（即 build setting `ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon`）。

这一步未在 iOS 上验证。

iOS 通知需要纯 Python 的 `rubicon-objc`：`deploy.sh ios` 会先检查项目目录下有没有 `rubicon/objc`，没有就用 pip 下载并解压（`--no-rubicon` 可跳过）。pyside6-ios-deploy 没有声明第三方依赖的配置项，但会把项目目录下的所有 `.py` 文件复制进 bundle，所以这个目录要一直留着（Xcode 每次构建都会重新复制；已加入 `.gitignore`）。手动执行时：

```bash
pip download rubicon-objc --no-deps -d /tmp/rubicon
unzip -o /tmp/rubicon/rubicon_objc-*.whl 'rubicon/*' -d .   # 得到 todo_app/rubicon/objc/*.py
```

复制后的 rubicon 没有包元数据，会在导入时读取版本号失败；`todo/reminders.py` 已对此做了处理。若没有复制 rubicon，应用仍可运行，只是没有提醒。

为了能移植到 iOS，代码遵循以下约定：

- 只使用标准库和 QtQuick，以及纯 Python 的第三方包；不要引入带 C 扩展的第三方包
- 数据路径通过 `QStandardPaths` 获取，不写死路径
- 使用 Material 样式，iOS 上同样可用
- 翻译内嵌在 `todo/translations_rc.py` 中，不依赖 `i18n/` 目录被复制
- 多语言：建议在生成的 `Info.plist` 中加入 `CFBundleLocalizations`（`en`、`zh-Hans`）。这样 iOS 才知道应用支持哪些语言，“设置”中按应用选择语言的选项才会出现。这一点尚未在 iOS 上验证。
- 紧急提醒在 iOS 上使用“时间敏感”级别，需要在 Xcode 中为应用开启 *Time Sensitive Notifications* 能力，否则按普通通知处理。另外，应用在前台时 iOS 默认不显示通知横幅。
- 地图选点的定位按钮：通过 Qt 的权限接口申请“使用期间”定位权限，用 Qt Positioning 获取位置后移动地图（先转换为 GCJ-02）；地址由高德查询。pyside6-ios-deploy 生成的 `Info.plist` 已包含通用的定位用途说明（`NSLocationWhenInUseUsageDescription`），上架前应改成具体说明。`LocationService.locate()` 仍可用 Apple 的 `CLGeocoder`（经 rubicon-objc）把当前位置转换为地址。这部分**未在 iOS 上验证**。
- 地图使用 Qt Location 的 `osm` 插件；pyside6-ios-deploy 是否自动带上 QtLocation 及 `geoservices` 插件**未验证**，如地图空白请检查生成的 Xcode 工程。导航/“在地图中打开”使用 `https://uri.amap.com/` 链接，已安装高德地图 App 时会直接打开 App（未验证）。
- `pysidedeploy.spec` 中 `[qt] modules` 故意留空，每次按代码中的 import 自动计算（例如 Qt Positioning）；写死的列表会漏掉新用到的模块。`[qt] plugins` 显式列出 `geoservices`（地图）、`position`、`networkinformation`、`tls`，因为 pyside6-deploy 不会从 QML 中推断出这些 Qt 插件。

详见官方文档 <https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-ios-deploy.html>。

## 以后构建 Android 版

`pyside6-android-deploy` 只能在 Linux 或 macOS 主机上运行；Windows 上需要 WSL2（推荐 Ubuntu 22.04）或 Linux 虚拟机。构建需要：

1. Python 3.10–3.13（推荐 3.12；PySide6 6.10 及更早只支持到 3.11；虚拟环境放在项目目录之外）
2. JDK 17+
3. Android SDK：`platform-tools`、`platforms;android-35`、`build-tools;35.0.0`
4. Android NDK r28c（`28.2.13676358`，Android 15+ 的 16 KB 页对齐要求；PySide6 6.12+ 使用该版本）
5. PySide6 / shiboken6 的 Android wheel：真机用 `android_aarch64`，模拟器用 `android_x86_64`，版本与构建环境中的 PySide6 一致
6. Linux 编译依赖：`build-essential`、`git`、`zip`/`unzip`、`autoconf`、`automake`、`libtool`、`pkg-config`、`zlib1g-dev`、`libffi-dev`、`libssl-dev`、`cmake`、`libncurses5-dev`、`libncursesw5-dev`、`libtinfo5`（Ubuntu 22.04）

一次性准备（WSL / Linux）：

```bash
sudo apt update
sudo apt install -y build-essential git zip unzip openjdk-17-jdk \
  autoconf automake libtool pkg-config zlib1g-dev libffi-dev libssl-dev \
  cmake libncurses5-dev libncursesw5-dev libtinfo5 python3-venv

# Ubuntu 24.04 没有 libtinfo5；可改用 libtinfo6 并创建兼容链接：
# sudo apt install -y libtinfo6
# sudo ln -s /lib/x86_64-linux-gnu/libtinfo.so.6 /usr/lib/x86_64-linux-gnu/libtinfo.so.5

# Android SDK / NDK 下载到 ~/.pyside6_android_deploy
git clone https://code.qt.io/pyside/pyside-setup
cd pyside-setup
git checkout 6.12
python3 tools/cross_compile_android/main.py --download-only --skip-update --auto-accept-license

python3 -m venv ~/venvs/ctod-android
source ~/venvs/ctod-android/bin/activate
pip install "PySide6>=6.12" jinja2 pkginfo tqdm "packaging==24.1"

mkdir -p ~/wheels
cd ~/wheels
qtpip download PySide6 --android --arch aarch64
# 若只下载了 PySide6，再执行：qtpip download shiboken6 --android --arch aarch64
```

在项目目录构建（首次执行前给脚本可执行权限：`chmod +x deploy.sh`）：

```bash
cd /mnt/d/dev/projects/todo_app
WHEEL_PYSIDE=~/wheels/PySide6-*-android_aarch64.whl \
WHEEL_SHIBOKEN=~/wheels/shiboken6-*-android_aarch64.whl \
./deploy.sh android

# 其他选项
./deploy.sh android --release           # release AAB
./deploy.sh android --arch x86_64       # x86_64 模拟器
./deploy.sh android --skip-tests        # 跳过 pytest
./deploy.sh android --keep-deployment-files  # 保留 buildozer.spec 和构建目录，便于排查
./deploy.sh android --dry-run           # 只打印部署命令，不构建
```

脚本会先编译翻译、跑测试、清理缓存，然后调用 `pyside6-android-deploy`；打包期间临时修改 `[buildozer] mode/arch` 和 `[app] icon`，结束后恢复 `pysidedeploy.spec`。生成物在项目根目录：

- `CToD-<版本>-arm64-v8a-debug.apk`（debug）
- `CToD-<版本>-arm64-v8a-release.aab`（release）

安装：

```bash
adb install -r CToD-*-arm64-v8a-debug.apk
```

注意：

- 不要把 `[qt] modules` 写死：`pyside6-android-deploy` 会根据 Python import 和 QML 自动计算；显式填写会覆盖自动结果。`[android] plugins` 里的 geoservices / tls / networkinformation / imageformats 需要显式列出（它们在依赖 XML 里是 `<bundled>`，工具不会展开），platforms、position 会自动加上；定位权限也由工具根据 QtPositioning 的依赖信息加入 AndroidManifest。
- 生成的 `buildozer.spec`、`.buildozer/`、`*.apk`、`*.aab` 已在 `.gitignore` 中，不要提交。
- APK/AAB 的版本号取自 `todo/__init__.py` 的 `__version__`：脚本会把它写进生成的 `buildozer.spec` 的 `[app] version`，覆盖 `pyside6-android-deploy` 写入的默认值 0.1。
- 应用图标由 `res/make_icons.py` 生成 `res/android/icon.png`（512×512）。
- Android 返回键通过 `Main.qml` 中的 `"Back"` 快捷键处理：先关闭图片查看或详细信息页，再退出应用。
- 选择图片（详细信息页备注下方的按钮）在 Android 上**不用** Qt 的 `FileDialog`：在 MIUI/HyperOS 上系统投递 activity result 时会出错（logcat 里是 `ActivityThread: fail in deliverResultsIfNeeded`），选好的文件传不回 Qt 的活动（`accepted` 从不触发）。改用 `ImagePickActivity`：Python 发 `ctod-pick://images` 把它拉起，它自己启动系统文档选择器（`ACTION_OPEN_DOCUMENT`，可多选），把选中的图片复制到数据目录的 `picked/`，最后写一个 `ready.txt` 标记再把主界面调回前台；`todo/picker.py` 的 `ImagePicker` 用 `QFileSystemWatcher` 监视这个目录，读到标记后把文件交给备注插入。`picked/` 不保存任何东西，每次启动和每次重新选择时都会清空，不需要存储权限。
- 提醒（闹钟）由 `android/src/org/ctod/ctod` 中的 Java 代码实现，不经过 Python：
  - `AndroidNotifier`（`todo/reminders.py`）把提醒表写到数据目录下的 `reminders.json`，`CtodActivity` 在启动、回到前台和这个文件变化时（`FileObserver`）调用 `ReminderScheduler.sync()`，用 `AlarmManager.setAlarmClock` 建立精确闹钟。
  - 闹钟到点后发送广播给 `ReminderReceiver`，它启动 `ReminderRingService`（`mediaPlayback` 类型的前台服务）**循环播放系统闹钟铃声 + 持续震动**，并挂上全屏提醒界面 `ReminderAlarmActivity`（`setFullScreenIntent`，锁屏上显示、点亮屏幕）。停止方式：全屏界面或通知上的「停止」、打开 CToD；「稍后提醒 5 分钟」会停铃、撤掉通知并在 5 分钟后重响。无人处理时最多响 10 分钟（安全上限），停下后保留一条可关闭的静音通知。
  - 用广播 + 前台服务而不是直接用通知：Android 8+ 不允许后台应用启动普通服务，通知渠道的声音只响一次（不能循环），而前台服务才能保证后台进程不被冻结、铃声持续。闹钟用的是 `setAlarmClock`，系统允许它在后台启动前台服务；万一被系统拒绝，`ReminderReceiver` 会退回发一条使用闹钟铃声渠道的通知（响一次）。
  - `python-for-android` 无法在清单里声明 `<receiver>`/`<service>`/`<activity>`（`extra_manifest_xml` 落在 `<manifest>` 里，`extra_manifest_application_arguments` 只能加属性），且它在每次构建时会 `git reset --hard`，所以 `deploy.sh` 在 buildozer 生成完清单后插入需要的组件，再用 gradle 增量重新打包一次（`add_reminder_receiver`）。同一个脚本还给主 `<activity>` 补上 `android:windowSoftInputMode="adjustResize"`：默认的 adjustPan 会把整个窗口上推，键盘弹出时页头（✕ / 标题 / ✓）会被顶到状态栏下面，详细信息页里的控件也会和系统栏重叠。
  - 需要的权限：`POST_NOTIFICATIONS`（Android 13+）、`SCHEDULE_EXACT_ALARM`/`USE_EXACT_ALARM`、`FOREGROUND_SERVICE` + `FOREGROUND_SERVICE_MEDIA_PLAYBACK`、`USE_FULL_SCREEN_INTENT`、`VIBRATE`。Android 14+ 的全屏通知是一项“特殊权限”，没有授予时系统只弹横幅（不会全屏），`CtodActivity` 会在首次启动时跳转该设置页一次。没有精确闹钟权限时退化为 `setAndAllowWhileIdle`（可能不准时）。
  - 与系统闹钟的区别：它走的是系统闹钟 API，所以状态栏有闹钟图标、出现在“下一个闹钟”里、Doze 下也准点；但**不会**出现在「时钟」App 的闹钟列表里（那是时钟 App 私有数据，没有公开写入 API）。铃声用的是系统的闹钟提示音，音量取“闹钟”音量；静音/DND 下要穿透需另行授予免打扰例外。
  - 国内 ROM（MIUI/HyperOS 等）会冻结后台应用并缓存普通闹钟（logcat 里是 `GreezeManager: cached alarm!`），所以用 `setAlarmClock`；若仍收不到，请在系统设置中给 CToD 打开“自启动”、把省电策略设为“无限制”，并允许通知。
- 导航图标 / “在地图中打开”在 Android 上用 `MapLinkActivity` 把高德 App 直接拉起来（`androidamap://route/plan`、`androidamap://viewMap`、`androidamap://keywordNavi`，并 `setPackage("com.autonavi.minimap")`）；没装高德时回退到高德的网页。之所以要 Java 中转：Qt 只能把 URL 交给系统（于是进了浏览器 Edge/Chrome），而 `QUrl` 会把 host 小写化，高德的端点 `viewMap`/`keywordNavi` 又是大小写敏感的，`openUrl` 也没法指定包名。Python 只发 `ctod-map://navigate|show|search?...`。
- 验证方式：日常改动只在 Windows 上验证（`python -m pytest` + `python main.py` + 启动真实窗口做渲染检查），Android 用 `./deploy.sh android` 打包后 `adb install -r` 装到真机即可，不再逐项在真机上点验。手工排序（长按拖动）、接着的左右滑动动作、单击展开都已用模拟的长按 + 拖动在 Windows 上验证过（真实窗口：一次拖动连续经过多行、隐藏了已完成任务的列表、停在下边缘持续滚动到底、拖到最后一行下方、短行拖过高行不来回跳、左滑松手后按钮保持打开、打开后再右拖到一半时按钮与行上图标不重叠（截图核对））；Android/iOS 真机上的手感（长按时长、边缘滚动速度）**未验证**。筛选菜单（“仅”单选、“多选…”窗口的任一/全部条件、取消/清除、列表上方的筛选条及 “✕”；日期视图中的筛选（仅未完成 / 仅拖延 / 仅日记，未完成筛选下完成任务后约 0.7 秒隐藏），两个视图的筛选互不影响）已在 Windows 真实窗口里用模拟点击验证过（中英文界面）；手机上的筛选窗口布局**未验证**。日期与时间（详细信息页的日期日历里今天之前变灰不可选、时间开关与开始/结束滚轮、已过的时间和结束早于开始时提示且不能保存、测试模式下可选之前的日期和时间、保存后日期视图按时间排序并在左边显示开始/结束时间、长按日历上今天之后的某天新建当天任务而长按之前的日期无反应）已在 Windows 真实窗口里验证过（中英文界面）；手机上长按日历日期和时间滚轮的手感**未验证**。
- 已在 Redmi K50（HyperOS / Android 14）真机上验证过的功能（历史记录，之后不再逐项重复点验）：启动、增删改查、地图选点（拖动 + 右侧 ＋/－ 缩放、搜索框右侧的“搜索”按钮、顶部一行避开系统状态栏）与定位、导航图标打开高德 App、提醒（闹钟准时响铃 + 全屏提醒界面）、多行座右铭（设置窗口里按 Enter 换行后，列表上方每行都居中）、日记（新建时打开开关、行首显示笔记本图标且点不动、筛选“仅日记”、日历上的蓝色小点）、地址条目/地址视图（菜单切换到地址视图、行首是大头针且行内只剩导航图标、地址视图里 “+” 新建时不显示类型开关、位置输入框直接出现、“位置”开关不显示、保存后只出现在地址视图；已存在的地址条目再编辑时同样不显示类型开关和“位置”开关；普通任务里打开“地址”后类型开关立刻消失、位置输入框直接出现）、列表与日期视图上方的完成度（“已完成 1 / 13”、百分比和进度条）、详细信息页在输入法弹出时能上下滑动且正在输入的输入框会自动滚到键盘上方、菜单里选过的项目再次打开时不再带灰色高亮、备注中插入图片（选择器多选后插入并保存）。尚未验证：返回键、全屏提醒在锁屏上的自动弹出（依赖 MIUI 的“后台弹出界面”权限）。如果地图空白，先检查生成工程的 `libs` 中是否包含 `geoservices` 插件。
- WSL2 内无法直接访问 Windows 的 USB 设备：可在 Windows 侧执行 `adb install`（把 APK 从 WSL 拷贝出来），或用 usbipd-win / Wi-Fi adb。

详见官方文档 <https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-android-deploy.html>。
