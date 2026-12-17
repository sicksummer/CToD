# 平台说明与约束

使用说明见 [README.md](README.md)，架构见 [ARCH.md](ARCH.md)。平台相关的源码在 `ctod/platform/<windows|ios|android|web>/` 和 `qml/platform/windows/`，测试在 `tests/platform/`（目录见 ARCH.md「目录结构」）。CToD 在 Windows 上开发和打包；代码按 Android / iOS 可移植的方式编写（约定见 [AGENTS.md](AGENTS.md) 第 3 节）；浏览器版的服务端和前端在 `ctod/platform/web/`、`web/`，入口为 `web_server.py`，说明见下面的「Web」。

## 跨平台约定

- 只使用标准库、QtQuick 和纯 Python 的第三方包（iOS 打包不能处理 C 扩展）；数据路径通过 `QStandardPaths` 获取；使用 Material 样式；翻译内嵌在 `ctod/common/translations_rc.py`。
- Python 侧用 `sys.platform`（Android 用 `ctod/platform/__init__.py` 的 `is_android()`）、QML 侧用 `Qt.platform.os` 区分平台；平台专属包只在对应平台导入。共用代码（`ctod/common/`）只通过 `ctod.platform` 使用平台代码：`create_notifier()` 选提醒实现，`reverse_geocoder()` 选地址查询。
- 手机上的页面铺满整个窗口：地图选点页用 Qt 的 `SafeArea.margins` 让顶部一行避开系统状态栏、底部一行避开导航栏。主页的 “•••” 菜单把条目直接列在自己里面（没有“更多”这一级）：Qt 会把超出窗口顶部的**子菜单**顶到窗口最上沿，而 Android 从 Qt 6.9 起把窗口画在状态栏下面，于是子菜单的第一项被状态栏盖住（而且子菜单的 `y` 赋值无效，事后挪不动它）；菜单本身由 `y: moreButton.height` 放在按钮下面，按钮所在页面已经在状态栏下面，所以整个菜单都在状态栏下面。“语言”仍是子菜单（位置够低，不受影响）。
- 手机上的输入法：详细信息页可以上下滑动。键盘弹出时页面会多出键盘占用的高度（`Qt.inputMethod.keyboardRectangle`，Android 报的是物理像素，要除以 `Screen.devicePixelRatio` 换算；另外多留 80 逻辑像素，因为 Qt 报的矩形不含输入法自己那行工具栏），所以下半部分（备注的加图片按钮、位置、地图按钮等）都能滑到键盘上方；正在输入的输入框（标题 / 备注 / 位置）会自动滚到键盘上方，行展开或备注变高后会再滚一次。键盘收起后一切恢复原样。
- 登录与同步（Windows / Android / iOS）：共用代码 `ctod/common/sync.py`（`QNetworkAccessManager`，QtNetwork 在三个平台都可用，`amap.py` 已经在用）和 `qml/common/LoginDialog.qml`；连接 Web 版服务器（`web_server.py`）的接口，服务器 IP（可填 `http://` 或 `https://`）和端口由用户填写。地址/端口/用户名保存在 QSettings，会话 token 保存在 QSettings 并自动续用，密码从不保存；退出登录清空 token，地址/端口/用户名保留。

## Windows

- 提醒：通过 `windows-toasts` 向系统预约通知，应用完全退出后也会按时弹出。旧版本中标为紧急的任务仍使用闹钟样式（通知停留在屏幕上、循环响铃，直到点“关闭”），在详细信息页保存后变为普通提醒。每次启动时会在注册表 `HKCU\Software\Classes\AppUserModelId\CToD.CToD` 写入通知来源名称“CToD”和图标（数据目录中的 `icon.png`，从 `res/wawaj.png` 复制，单文件版退出后也能找到；无需管理员权限）；改名前的 `TodoApp.TodoApp` 及其中预约的提醒会被移除，并按新名称重新预约。
  - 用源码运行时，所用 Python 必须安装 `windows-toasts`（`pip install -r requirements.txt`），否则提醒功能静默关闭，其他功能不受影响。
- 系统托盘：托盘使用 `Qt.labs.platform`（Windows 原生托盘和菜单，不需要 Qt Widgets），代码在 `qml/platform/windows/TrayIcon.qml`，只在 Windows 上加载；托盘不可用时关闭窗口直接退出，不再询问。iOS 上没有托盘，也不询问。
- 定位使用系统定位服务，需在“设置 → 隐私和安全性 → 位置”中开启。
- 设置（语言、高德 Key、窗口大小）通过 `QSettings` 保存在注册表 `HKCU\Software\CToD\CToD`。
- 日期视图的月历（`qml/common/CalendarPicker.qml` 的 `responsive`，只在 Windows 上打开，手机和对话框用固定大小）：格子大小由可用宽度和 `heightBudget`（页面高度的 55%）共同决定，限制在 34–64 像素之间，日期数字、农历、星期行和圆点都按同一比例缩放；日期块和月份标题（月份、今天、‹ ›）一起靠左显示，不会随窗口变宽而把日期摊开。在 Windows 上已验证：窗口 400×640 时格子 34 像素（列表仍能看到）、默认大小约 40、1000×800 时约 48、最大化（3072×1657）时 64 像素、日期块 464 宽且靠左（距窗口左边 8 像素），文字清晰可读；点日期切换当天任务、隐藏/显示日历都正常。
- 窗口大小（`ctod/platform/windows/window_size.py`）：`WindowSizeKeeper` 记录窗口在普通状态（不是最大化/最小化）下的宽高，应用退出时（`aboutToQuit`，窗口在托盘中隐藏时也一样）以 `宽x高` 写入 `QSettings` 的 `window/size`；下次启动 `main.py` 用 `saved_size()` 读出（限制在主屏幕可用区域内、不小于 320×480），作为 `Main.qml` 的初始 `width`/`height`。只在 Windows 上启用，手机上窗口总是全屏。
- 快捷键 Ctrl+M / Ctrl+A / Ctrl+D / Ctrl+T（`qml/common/Main.qml` 的四个 `Shortcut` 和 `showView()`）：只在 `Qt.platform.os === "windows"` 且当前页不是详细信息页时启用（详细信息页里输入框的 Ctrl+A 保持全选，也不会丢下未保存的修改）；切到主界面/地址列表/日记列表时先关掉垃圾箱页（`stack.pop()`）再设 `listPage.subList`，Ctrl+T 只在栈里没有其他页时压入垃圾箱页。模态菜单/对话框（包括全屏图片）打开时 Qt 不触发窗口外的快捷键。已在 Windows 真实窗口里用模拟按键验证：四个快捷键在主界面、地址列表、日记列表、垃圾箱之间任意切换（垃圾箱里再按 Ctrl+T 不重复打开）；详细信息页打开时快捷键无效，标题输入框里 Ctrl+A 为全选；“•••” 菜单打开时 Ctrl+D 无效；`qmllint` 通过。
- Ctrl+E 编辑鼠标指向的行（`qml/common/Main.qml` 的 `editShortcut`，只在 Windows、栈里只有主页时启用；`qml/common/TodoDelegate.qml` 用被动的 `HoverHandler` 给出 `pointerOver`（指向备注文字、按钮时也算），`qml/common/TodoListPage.qml` 记下 `hoveredRow`，`editHovered()` 检查这一行仍在鼠标下、它的列表可见、不是已顺延记录后发出 `openRequested`）。已在 Windows 真实窗口里用模拟鼠标移动 + 按键验证：指向标题行或备注按 Ctrl+E 打开对应任务（可编辑），指向另一行打开另一条；已顺延的行、鼠标在日历上、垃圾箱页里都不起作用；地址列表里的行可以打开；往日已完成的行只读打开；`qmllint` 通过。
- 备注里的 Tab（`qml/common/TodoDetailPage.qml` 中 `notesArea` 的 `Keys.onPressed`）：只在 `Qt.platform.os === "windows"` 时把不带修饰键的 Tab 换成 4 个空格（`insertNotesText`，替换选区），Ctrl+Tab 等组合键和其他平台不变。已在 Windows 真实窗口里用模拟按键验证：行首按 Tab 得到 4 个空格、光标在空格后；选中文字时被 4 个空格替换；焦点留在备注里；Ctrl+Tab 不插入空格；`qmllint` 通过。

### 打包 Windows 可执行程序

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

默认输出为 `CToD\CToD.dist\` 文件夹（standalone 模式），双击其中的 `CToD.exe` 运行，分发时要拷贝整个文件夹。

- 默认加 `--windows-console-mode=disable`，启动时不会弹出命令行黑框。Nuitka 默认会创建控制台窗口，pyside6-deploy 不会改这个默认值。
- 默认不用单文件（onefile）模式：单文件 exe 运行时要先解压自身，且没有控制台窗口，这类程序容易被杀毒/终端安全软件误报。在本机测试时，单文件版刚生成就被删除，文件夹版不会。
- 因为不显示控制台，启动出错时看不到报错。排查问题时可以用 `./deploy.sh --console` 打包，查看输出。

- 必须显式传入 `main.py`。如果只传 `-c pysidedeploy.spec`，当前版本的 PySide6（6.10）不会把 QML 文件打进包里，运行时会报 `Main.qml: No such file or directory`。
- 首次运行会安装 Nuitka；如果没有 C 编译器，Nuitka 会自动下载 MinGW（spec 中已加 `--assume-yes-for-downloads`）。
- pyside6-deploy 会把项目下的所有子目录作为数据打包，所以不要在 `CToD` 下放无关目录（`tests`、`deployment` 会被自动排除；pytest 缓存已通过 `pytest.ini` 关闭）。之前的打包输出（`*.dist`，包括改名前的 `TodoApp.dist`）也会被打进去：`deploy.sh` 会先删掉它们，手动打包时要自己先删。
- 手动运行后，工具会把 `python_path`、`icon` 写成本机绝对路径；提交时把 `python_path` 清空、`icon` 改回 `res/wawaj.ico`（`deploy.sh` 会自动恢复）。

## 应用图标

图标原图为 `res/wawaj.png`（350×350）。修改后执行 `..\.venv\Scripts\python.exe res\make_icons.py` 重新生成：

- `res/wawaj.ico`：Windows 可执行文件图标（16–256 像素多个尺寸），在 `pysidedeploy.spec` 的 `icon` 中引用。
- `res/ios/Assets.xcassets`：iOS 应用图标（单张 1024×1024，无透明通道；由 350×350 放大，换成更高分辨率的原图效果更好），需在 Xcode 中加入工程（见“构建 iOS 版”）。
- `res/android/icon.png`：Android 启动图标（512×512），由 `./deploy.sh android` 临时填入 `pysidedeploy.spec` 的 `icon`。

运行时窗口图标直接使用 `res/wawaj.png`。在 Windows 上应用还设置了自己的 AppUserModelID，所以用 `python main.py` 运行时任务栏也显示该图标（而不是 Python 的图标）；系统通知也显示该图标（见“提醒”）。

## iOS

- 提醒：通过 `rubicon-objc` 调用 `UNUserNotificationCenter` 预约本地通知；首次启动时系统会请求通知权限。这部分代码**未在 iOS 上验证**，构建步骤见下面的“构建 iOS 版”。
- 图片：选择图片使用系统文件对话框，在 iOS 上对应系统的文件或照片选择器，这一点**未验证**。
- 粘贴：iOS 上通过系统编辑菜单“粘贴”插入图片是否生效**未验证**。

### 构建 iOS 版

在 Windows 上无法构建 iOS 版。需要一台 macOS 机器（或 CI 上的 macOS runner），并准备：

1. 完整的 Xcode（包含 iOS SDK 和模拟器）
2. Python 3 + 桌面版 PySide6，用来运行 `pyside6-ios-deploy`
3. PySide6/shiboken6 的 **iOS wheel**（真机用 `ios_arm64`，Apple Silicon 模拟器用 `ios_arm64_simulator`），从
   <https://download.qt.io/official_releases/QtForPython/pyside6/> 下载，或用 `qtpip download PySide6 --ios --arch arm64 --platform device` 获取
4. 装到真机需要 Apple Developer Team ID；只跑模拟器不需要

然后执行（`deploy.sh ios` 会先编译翻译、跑测试，再生成工程；`pysidedeploy.spec` 在生成期间被临时修改，结束后恢复）：

```bash
cd /path/to/CToD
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
unzip -o /tmp/rubicon/rubicon_objc-*.whl 'rubicon/*' -d .   # 得到 CToD/rubicon/objc/*.py
```

复制后的 rubicon 没有包元数据，会在导入时读取版本号失败；`ctod/platform/ios/objc_bridge.py` 已对此做了处理。若没有复制 rubicon，应用仍可运行，只是没有提醒。

为了能移植到 iOS，代码遵循以下约定：

- 只使用标准库和 QtQuick，以及纯 Python 的第三方包；不要引入带 C 扩展的第三方包
- 数据路径通过 `QStandardPaths` 获取，不写死路径
- 使用 Material 样式，iOS 上同样可用
- 翻译内嵌在 `ctod/common/translations_rc.py` 中，不依赖 `i18n/` 目录被复制
- 多语言：建议在生成的 `Info.plist` 中加入 `CFBundleLocalizations`（`en`、`zh-Hans`）。这样 iOS 才知道应用支持哪些语言，“设置”中按应用选择语言的选项才会出现。这一点尚未在 iOS 上验证。
- 紧急提醒在 iOS 上使用“时间敏感”级别，需要在 Xcode 中为应用开启 *Time Sensitive Notifications* 能力，否则按普通通知处理。另外，应用在前台时 iOS 默认不显示通知横幅。
- 地图选点的定位按钮：通过 Qt 的权限接口申请“使用期间”定位权限，用 Qt Positioning 获取位置后移动地图（先转换为 GCJ-02）；地址由高德查询。pyside6-ios-deploy 生成的 `Info.plist` 已包含通用的定位用途说明（`NSLocationWhenInUseUsageDescription`），上架前应改成具体说明。`LocationService.locate()` 仍可用 Apple 的 `CLGeocoder`（经 rubicon-objc）把当前位置转换为地址。这部分**未在 iOS 上验证**。
- 登录与同步：使用共用的 QtNetwork 客户端，`pyside6-ios-deploy` 会自动按 import 带上 QtNetwork。iOS 默认禁止明文 HTTP 连接；如果登录的服务器是局域网 HTTP 地址，需要在生成的 Xcode 工程的 `Info.plist` 中加入 `NSAppTransportSecurity`（例如 `NSAllowsArbitraryLoads = YES`，或为服务器域名/IP 配置 `NSExceptionDomains`），或者给服务器配置 HTTPS。这一点**未在 iOS 上验证**。
- 地图使用 Qt Location 的 `osm` 插件；pyside6-ios-deploy 是否自动带上 QtLocation 及 `geoservices` 插件**未验证**，如地图空白请检查生成的 Xcode 工程。导航/“在地图中打开”先试高德地图 App 自己的 `iosamap://` 链接（`ctod/platform/ios/map_link.py` 用 rubicon-objc 直接交给 `UIApplication.openURL:`，因为 Qt 的 `QUrl` 会把 `viewMap` 当成 host 小写化；没用 `canOpenURL`，它需要把 scheme 写进 `Info.plist` 的 `LSApplicationQueriesSchemes`），App 没装或打不开时回退到 `https://uri.amap.com/` 网页。这一路径**未在 iOS 上验证**（没有 macOS / 真机）。
- `pysidedeploy.spec` 中 `[qt] modules` 故意留空，每次按代码中的 import 自动计算（例如 Qt Positioning）；写死的列表会漏掉新用到的模块。`[qt] plugins` 显式列出 `geoservices`（地图）、`position`、`networkinformation`、`tls`，因为 pyside6-deploy 不会从 QML 中推断出这些 Qt 插件。

详见官方文档 <https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-ios-deploy.html>。

## Android

### 构建 Android 版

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

在项目目录构建。最简单的做法是在 Windows 的 Git Bash / MSYS2 里直接执行——脚本发现目标平台是 android 时会把构建转给 WSL2，APK 仍然落在项目目录里：

```bash
cd /path/to/CToD                        # 例如 Git Bash 里的 /<盘符>/dev/projects/CToD
./deploy.sh android --install           # 打包 + 装到当前连着的真机
```

也可以在 WSL 里直接跑（首次执行前给脚本可执行权限：`chmod +x deploy.sh`）：

```bash
cd /mnt/<盘符>/dev/projects/CToD
source ~/venvs/ctod-android/bin/activate
./deploy.sh android

# 其他选项
./deploy.sh android --release           # release AAB
./deploy.sh android --arch x86_64       # x86_64 模拟器
./deploy.sh android --skip-tests        # 跳过 pytest
./deploy.sh android --keep-deployment-files  # 保留 buildozer.spec 和构建目录，便于排查
./deploy.sh android --dry-run           # 只打印部署命令，不构建
./deploy.sh android --install           # 打包后直接 adb install -r 装到当前连着的那台真机
./deploy.sh android --adb PATH          # 指定 adb（也可以用环境变量 ADB）
```

从 Windows 转给 WSL 时，脚本会：

- 用 `wsl.exe -l -q` 里的第一个发行版（可用 `WSL_DISTRO` 指定）；
- 用 WSL 里的 `~/venvs/ctod-android/bin/python`（可用 `WSL_VENV` 指定），并把它所在目录加到 `PATH`、设置 `VIRTUAL_ENV`——`pyside6-android-deploy` 会按名字调用 `pyside6-qmlimportscanner`，buildozer 则需要 `VIRTUAL_ENV` 才不会用 `pip install --user`（在 venv 里会失败）；
- 自动取 `~/wheels` 下最新的 `*pyside6*android*<arch>*.whl` 和 `*shiboken6*android*<arch>*.whl`，不用再传 `WHEEL_PYSIDE` / `WHEEL_SHIBOKEN`；
- 跳过 pytest（WSL 里 PySide6 缺 `libxkbcommon.so.0`，跑不起来），测试在 Windows 上用 `python -m pytest` 跑。

本机相关设置可以写在项目根目录的 `.deploy.local`（已在 `.gitignore` 里，不会提交），脚本启动时先 source 它，命令行选项仍然优先：

```bash
# .deploy.local（路径按本机情况填）
ADB=/mnt/<盘符>/AndroidTools/platform-tools/adb.exe
# WSL_DISTRO=Ubuntu-22.04
# WSL_VENV=~/venvs/ctod-android
```

脚本会先编译翻译、跑测试、清理缓存，然后调用 `pyside6-android-deploy`；打包期间临时修改 `[buildozer] mode/arch` 和 `[app] icon`，结束后恢复 `pysidedeploy.spec`。生成物在项目根目录：

- `CToD-<版本>-arm64-v8a-debug.apk`（debug）
- `CToD-<版本>-arm64-v8a-release.aab`（release）

安装：

```bash
./deploy.sh android --install                                    # 打包 + 安装一步完成（推荐）
adb install -r CToD-*-arm64-v8a-debug.apk                        # 已经打过包时单独安装
```

`--install` 只对 debug APK 有效（release 产物是 `.aab`，`adb` 装不了，脚本会直接报错）。安装时依次找 `--adb PATH` / 环境变量 `ADB` → `PATH` 里的 `adb`、`adb.exe` → `$ANDROID_HOME` / `$ANDROID_SDK_ROOT` / `~/Android/Sdk` 下的 `platform-tools` → `/mnt/<盘符>/AndroidTools|Android/Sdk|platform-tools` 这类 Windows 上常见的存放位置；都找不到就打印提示并退出。WSL 里的 `appendWindowsPath` 通常是 `false`，所以 WSL 下要么用上面这些路径（也可以写进 `.deploy.local`），要么把 `platform-tools` 加进 WSL 的 `PATH`。脚本会把 APK 路径转换成 Windows 路径再交给 `adb.exe`（走 WSL 的互操作）。没有可用设备（未连接、未授权、`offline`）时脚本会列出 `adb devices` 的结果并退出，不会假装安装成功。

### 运行与实现说明

- 不要把 `[qt] modules` 写死：`pyside6-android-deploy` 会根据 Python import 和 QML 自动计算；显式填写会覆盖自动结果。`[android] plugins` 里的 geoservices / tls / networkinformation / imageformats 需要显式列出（它们在依赖 XML 里是 `<bundled>`，工具不会展开），platforms、position 会自动加上；定位权限也由工具根据 QtPositioning 的依赖信息加入 AndroidManifest。
- 生成的 `buildozer.spec`、`.buildozer/`、`*.apk`、`*.aab` 已在 `.gitignore` 中，不要提交。
- APK/AAB 的版本号取自 `ctod/__init__.py` 的 `__version__`：脚本会把它写进生成的 `buildozer.spec` 的 `[app] version`，覆盖 `pyside6-android-deploy` 写入的默认值 0.1。
- 应用图标由 `res/make_icons.py` 生成 `res/android/icon.png`（512×512）。
- Android 返回键通过 `Main.qml` 中的 `"Back"` 快捷键处理：先关闭图片查看、详细信息页或地址列表，再退出应用。
- 选择图片（详细信息页备注下方的按钮）在 Android 上**不用** Qt 的 `FileDialog`：在 MIUI/HyperOS 上系统投递 activity result 时会出错（logcat 里是 `ActivityThread: fail in deliverResultsIfNeeded`），选好的文件传不回 Qt 的活动（`accepted` 从不触发）。改用 `ImagePickActivity`：Python 发 `ctod-pick://images` 把它拉起，它自己启动系统文档选择器（`ACTION_OPEN_DOCUMENT`，可多选），把选中的图片复制到数据目录的 `picked/`，最后写一个 `ready.txt` 标记再把主界面调回前台；`ctod/platform/android/picker.py` 的 `ImagePicker` 用 `QFileSystemWatcher` 监视这个目录，读到标记后把文件交给备注插入。`picked/` 不保存任何东西，每次启动和每次重新选择时都会清空，不需要存储权限。
- 提醒（闹钟）由 `ctod/platform/android/java/org/ctod/ctod` 中的 Java 代码实现（`deploy.sh` 通过 buildozer 的 `android.add_src` 加入 APK），不经过 Python：
  - `AndroidNotifier`（`ctod/platform/android/notifier.py`）把提醒表写到数据目录下的 `reminders.json`，`CtodActivity` 在启动、回到前台和这个文件变化时（`FileObserver`）调用 `ReminderScheduler.sync()`，用 `AlarmManager.setAlarmClock` 建立精确闹钟。
  - 闹钟到点后发送广播给 `ReminderReceiver`，它启动 `ReminderRingService`（`mediaPlayback` 类型的前台服务）**循环播放系统闹钟铃声 + 持续震动**，并挂上全屏提醒界面 `ReminderAlarmActivity`（`setFullScreenIntent`，锁屏上显示、点亮屏幕）。停止方式：全屏界面或通知上的「停止」、打开 CToD；「稍后提醒 5 分钟」会停铃、撤掉通知并在 5 分钟后重响。无人处理时最多响 10 分钟（安全上限），停下后保留一条可关闭的静音通知。
  - 用广播 + 前台服务而不是直接用通知：Android 8+ 不允许后台应用启动普通服务，通知渠道的声音只响一次（不能循环），而前台服务才能保证后台进程不被冻结、铃声持续。闹钟用的是 `setAlarmClock`，系统允许它在后台启动前台服务；万一被系统拒绝，`ReminderReceiver` 会退回发一条使用闹钟铃声渠道的通知（响一次）。
  - `python-for-android` 无法在清单里声明 `<receiver>`/`<service>`/`<activity>`（`extra_manifest_xml` 落在 `<manifest>` 里，`extra_manifest_application_arguments` 只能加属性），且它在每次构建时会 `git reset --hard`，所以 `deploy.sh` 在 buildozer 生成完清单后插入需要的组件，再用 gradle 增量重新打包一次（`add_reminder_receiver`）。同一个脚本还给主 `<activity>` 补上 `android:windowSoftInputMode="adjustResize"`：默认的 adjustPan 会把整个窗口上推，键盘弹出时页头（✕ / 标题 / ✓）会被顶到状态栏下面，详细信息页里的控件也会和系统栏重叠。
  - 需要的权限：`POST_NOTIFICATIONS`（Android 13+）、`SCHEDULE_EXACT_ALARM`/`USE_EXACT_ALARM`、`FOREGROUND_SERVICE` + `FOREGROUND_SERVICE_MEDIA_PLAYBACK`、`USE_FULL_SCREEN_INTENT`、`VIBRATE`。Android 14+ 的全屏通知是一项“特殊权限”，没有授予时系统只弹横幅（不会全屏），`CtodActivity` 会在首次启动时跳转该设置页一次。没有精确闹钟权限时退化为 `setAndAllowWhileIdle`（可能不准时）。
  - 与系统闹钟的区别：它走的是系统闹钟 API，所以状态栏有闹钟图标、出现在“下一个闹钟”里、Doze 下也准点；但**不会**出现在「时钟」App 的闹钟列表里（那是时钟 App 私有数据，没有公开写入 API）。铃声用的是系统的闹钟提示音，音量取“闹钟”音量；静音/DND 下要穿透需另行授予免打扰例外。
  - 国内 ROM（MIUI/HyperOS 等）会冻结后台应用并缓存普通闹钟（logcat 里是 `GreezeManager: cached alarm!`），所以用 `setAlarmClock`；若仍收不到，请在系统设置中给 CToD 打开“自启动”、把省电策略设为“无限制”，并允许通知。
- 登录与同步：`deploy.sh` 的 `patch_buildozer_spec` 在 `android.permissions` 里补上 `INTERNET` 和 `ACCESS_NETWORK_STATE`；`add_reminder_receiver` 在生成的 `<application>` 上补 `android:usesCleartextTraffic="true"`，否则 Android 9+ 默认禁止明文 HTTP，无法连接局域网里的 `http://服务器IP:端口`（也可以用 HTTPS 服务器）。QtNetwork 会按代码 import 自动打包。**未在 Android 真机上验证**。
- 地图选点的“在地图中打开”和地址列表行右侧的导航箭头（`AmapService.navigate` / `openInMaps`）在 Android 上用 `MapLinkActivity` 把高德 App 直接拉起来（`androidamap://route/plan`、`androidamap://viewMap`、`androidamap://keywordNavi`，并 `setPackage("com.autonavi.minimap")`）；没装高德时回退到高德的网页。之所以要 Java 中转：Qt 只能把 URL 交给系统（于是进了浏览器 Edge/Chrome），而 `QUrl` 会把 host 小写化，高德的端点 `viewMap`/`keywordNavi` 又是大小写敏感的，`openUrl` 也没法指定包名。Python 只发 `ctod-map://navigate|show|search?...`。iOS 见上面 iOS 一节的 `iosamap://`；Windows 上同一个按钮用浏览器打开高德网页。
- WSL2 内不能通过 USB 看到手机（设备属于 Windows），所以 `--install` 调的是 Windows 侧能用的 `adb`：脚本会自动找 `/mnt/<盘符>/AndroidTools`、`/mnt/<盘符>/Android/Sdk`、`/mnt/<盘符>/platform-tools`、`%LOCALAPPDATA%\Android\Sdk` 等常见位置，找不到时用 `--adb` / `ADB`（写进 `.deploy.local`）指定。其它方式：把 `platform-tools` 加进 WSL 的 `PATH`、在 Windows 侧直接 `adb install`、usbipd-win 或 Wi-Fi adb。

详见官方文档 <https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-android-deploy.html>。

## Web

- 入口 `web_server.py`：默认只监听 `127.0.0.1:8080`（`--host` / `--port` / `--data-dir`），用 Python 标准库 `http.server.HTTPServer` 单线程顺序处理请求，并在同一进程里创建 `QCoreApplication` 驱动 `TodoListModel` 等 Qt 对象（不进入 `exec()`）。没有使用 QtHttpServer：实测 PySide6 6.10 的绑定不能按预期调用 `bind(host, port)`、回调拿不到路径参数、返回 `QHttpServerResponse` 报转换错误，所以 HTTP 层改用标准库实现；服务端代码在 `ctod/platform/web/`，前端静态文件在 `web/`，目录见 ARCH.md。
- 服务端模块：`api.py` 提供 `/api/v1/*` 接口和静态文件服务（没有测试模式、用户自助改密和导入桌面数据的接口）；`accounts.py` 管理账号、会话、登录限速和每用户设置（管理员的 `web_server.py user passwd` 仍可改密）；`contexts.py` 为每个账号创建独立的 `TodoRepository` / `TodoListModel` / `ImageStore`，加载时和每分钟请求检查时执行 `roll_repeats()` + `carry_over()`；`serialize.py` 生成界面所需 DTO；`amap_client.py` 调用高德 Web 服务；`translations.py` 合并 `.ts` 和 `web/i18n-web.json`。前端全部是原生 ES 模块（`web/js/`），不需要 Node.js 或构建步骤，界面固定英文。
- 认证与安全：密码用 PBKDF2-HMAC-SHA256（200000 次迭代、16 字节随机盐）保存；会话 token 只在服务端保存 SHA-256，浏览器使用 `ctod_session` Cookie（HttpOnly、SameSite=Lax，HTTPS 时加 `Secure`），也支持 `Authorization: Bearer` 和 `POST /api/v1/auth/token` 供原生 App 客户端使用；会话默认 30 天。所有修改类请求要求 `X-Requested-With: CToD`，并在带 `Origin` 时要求与 `Host` 同源；登录失败按来源 IP 和 IP+用户名分别限速（5 分钟内最多 10 次失败）；响应带 CSP、`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: same-origin`。
- App 登录同步：App（Windows / Android / iOS）在 “••• → 登录…” 输入服务器地址、端口、用户名和密码，通过 `POST /api/v1/auth/token` 取得 Bearer token，再用 `POST /api/v1/sync` 发送全部任务行（含垃圾箱）和上次同步时的行哈希；服务端用 `ctod/common/sync_merge.py` 合并两边的数据并返回最终行和缺失图片，图片通过 `PUT /api/v1/sync/images/<文件名>` 上传、`GET /api/v1/images/<文件名>` 下载。同一个 id 两端都改过时，服务器行保留原 id，App 的版本另存为新 id 的新任务。App 和 Web 版共用同一个账号的数据，同步后递增 `revision`，浏览器端下一次轮询会刷新。
- 反向代理：只有加 `--behind-proxy` 才信任 `X-Forwarded-For` / `X-Forwarded-Proto`（代理提供 HTTPS 时 Cookie 自动带 `Secure`）；`--secure-cookies` 强制 Cookie 带 `Secure`。默认不信任转发头，避免客户端伪造 IP。公网部署必须放在 HTTPS 反向代理后面；浏览器的 geolocation、剪贴板 API 也要求 HTTPS 或 `localhost`。
- 每用户数据：`<数据目录>/users/<id>/` 下是独立的 `todos.db`、`images/`、`pasted/`，结构与 App 数据目录相同。Web 端已移除导入桌面数据（`import_data.py` 和 `/api/v1/import/desktop`）和用户自助修改密码（`/api/v1/auth/password`），管理员的 `web_server.py user passwd` 仍可用。
- 功能范围与限制：支持当前 App 的主要功能（日期视图、日记、地址列表、详细信息页、备注编辑、高德地图选点/导航、垃圾箱、复制、长按拖动、快捷键 Ctrl+M/A/D/T/E），并支持 App 通过“登录…”与该账号同步；界面固定英文，没有语言设置、测试模式、导入桌面数据和用户自助改密。Web 端的修改（列表操作、设置、详细信息页保存）提交时立即调用服务端接口，服务端收到后递增 `revision`；服务端目前**不主动推送**，其他在线浏览器每 15 秒（页面重新可见时也会立即检查）轮询 `/api/v1/revision` 刷新，App 端启动时、本机变化防抖 0.8 秒和每 15 秒同步。**不实现**系统提醒/推送通知（闹钟字段可编辑和显示，但不推送）、系统托盘、窗口大小记忆、离线缓存和 Service Worker。服务单线程顺序处理请求，适合个人或小团队自用；浏览器端同一任务并发修改时最后保存的生效（App 客户端同步时按行哈希处理冲突）。
- 验证方式：用 `python web_server.py --host 127.0.0.1 --port 18081 --data-dir <临时目录>` 启动测试服务，用系统 Edge 无头模式通过 CDP（Chrome DevTools Protocol）驱动真实浏览器逐项点击、输入、截图核对；记录见下面「验证状态」的 Web 条目。
- Linux / 树莓派部署（无桌面）：服务端只需要 `PySide6-Essentials`（提供 QtCore、QtGui、QtNetwork、QtQuick，不需要完整 PySide6/Addons 和显示环境）；系统库需要 `libegl1`、`libgl1`、`libxkbcommon0`、`libdbus-1-3`、`libfontconfig1` 和 `python3-venv`（安装步骤和 systemd 单元示例见 README「部署到 Linux / 树莓派（无桌面）」）。systemd 单元需设置 `User=<用户名>`、`ExecStart=.../python web_server.py --host 0.0.0.0 --port 8080 --data-dir ...`、`Restart=on-failure`、`WantedBy=multi-user.target`；主机时区必须设为本地时区（如 `Asia/Shanghai`），否则 `today`、自动顺延和重复任务按 UTC 计算。
- 更新部署（`./deploy.sh web`，别名 `pi` / `raspberrypi`）：本机需要 `ssh`、`scp`、`tar`（Git Bash 自带）；主机和用户由 `--web-host` / `--web-user` 或 `.deploy.local` 的 `WEB_HOST` / `WEB_USER` 指定，另有 `WEB_SSH_PORT`（默认 22）、`WEB_DIR`（默认 `ctod-web`，相对远程用户主目录；也支持绝对路径）、`WEB_SERVICE`（默认 `ctod-web`），命令行选项为 `--web-ssh-port` / `--web-dir` / `--web-service`。脚本把 `web_server.py`、`ctod/__init__.py`、`ctod/common/`、`ctod/platform/__init__.py`、`ctod/platform/web/`、`web/`、`i18n/ctod_zh_CN.ts`、`res/wawaj.png` 打包（排除 `__pycache__`、`*.pyc`、`*.pyo`），`scp` 到远程 `/tmp/ctod-web-deploy-<pid>.tar.gz`；`ssh -tt` 解压到 `<WEB_DIR>/app.new`，把旧 `app` 移到 `app.old` 后换入新目录（失败时移回旧目录），删除 `app.old`，再 `sudo systemctl restart <WEB_SERVICE>` 并用 `systemctl is-active --quiet` 检查。`<WEB_DIR>/venv` 和 `<WEB_DIR>/data` 不触碰。`-tt` 让 `sudo` 需要密码时能在终端提示；使用 SSH 密钥并给该服务配置 sudo 免密规则时可完全非交互。

## 验证状态

- 列表行只在单击标题行时展开/折叠、展开的备注可选中复制（`qml/common/TodoDelegate.qml` 的 `onTitleLine`、`notesText`、`copyNotes`）已在 Windows 真实窗口里用模拟鼠标/按键验证过（中英文界面，截图核对）：单击备注、单击最下面的时间行都不折叠；鼠标拖动选中备注文字，Ctrl+C 复制的就是选中的文字；以前右键弹出的“复制 / 全部复制”菜单现已改为右键不显示（见下一条），手机长按仍显示；备注里的链接单击照常打开且不折叠；单击标题行折叠、再单击展开；从标题行左滑打开左滑按钮、长按标题行拿起这一行。手机上的长按弹出菜单、触摸拖选文字，以及从备注区域开始的滑动/滚动手感**未验证**。
- 主界面备注右键不显示“复制 / 全部复制”菜单（`qml/common/TodoDelegate.qml` 去掉 `notesText` 的右键 `TapHandler`，保留触屏长按的 `TapHandler` 和 `notesMenu`；`web/js/main-view.js` 去掉 `notesEl` 的 `contextmenu` 弹出菜单，监听只 `preventDefault()`/`stopPropagation()`，保留触屏长按的 `_openNotesMenu`）：已在 Windows 上用真实 `Main.qml`/`ListView` 的 `TodoDelegate` 验证右键备注后 `notesMenu.visible=false`（触屏菜单项仍在）；Web 用 Edge 无头浏览器（CDP）在列表备注上真实右键（按下/抬起），不再出现 `.popover` 菜单且无 JS 报错；Android / iOS 触屏长按仍弹出菜单的行为**未验证**。
- 日历每周之间的浅灰色横线（`qml/common/CalendarPicker.qml` 的 `weekSeparator`）已在 Windows 真实窗口里验证过（中英文界面，截图核对）：日期视图（带农历和圆点）和详细信息页的日期日历都在 6 行之间显示 5 条连续的横线，不压住选中日期的蓝底和圆点。红/绿圆点与横线不重叠（格子高度按圆圈 + 圆点计算、月历高度算上行间距）：中英文界面在 400×640、520×900、1200×1000、3000×1600 窗口下测得圆点与最近横线至少相距 4 像素（截图核对）。手机上**未验证**（共用 QML，布局相同）。
- 备注工具栏（链接、0️⃣–9️⃣、内置图标，`qml/common/TodoDetailPage.qml` + `ctod/common/notes.py`）已在 Windows 真实窗口里用模拟点击验证过（中英文界面，截图核对）：工具栏没有字号按钮；数字弹窗插入 3️⃣ 后后面的链接区段跟着后移；图标弹窗按顺序列出 📌✅🆚❌❗❓❎🔁⏸️⭕🆕🔴🟢🟡⚫🕐，16 个依次插入后文字完全一致，在它们后面插入的链接图标位置正确（这些图标多在 BMP 之外，Qt 里占 2 个位置、Python 里占 1 个，格式区段按 Python 下标保存，验证过两边一致，归一化清格式时按 UTF-16 位置换算）；保存后列表行展开的备注显示图标和链接，重新打开不算有修改；以前带“大”字号的备注打开后按正常字号显示、不算有修改；彩色键帽数字和图标在 Windows（Segoe UI Emoji）上正常显示。另用模型检查了撤销、`_change`/复制/顺延保留链接、不带 `notesFormat` 的保存保留原格式。链接按钮的新行为（光标处插入图标）见下一条；Android / iOS 上的工具栏点按、非网络链接内容窗口和表情的字体**未验证**。
- 备注链接图标（🛜 网络地址、🔗 其他内容，`ctod/common/notes.py`、`web/js/notes.js`、`web/js/notes-editor.js`、`web/js/dialog.js`、`qml/common/LinkCopyDialog.qml`、`qml/common/TodoDelegate.qml`、`qml/common/TodoListPage.qml`、`qml/common/TodoDetailPage.qml`）已在 Windows 上用 Edge 无头浏览器（CDP）和组件级真实 QML `TextArea`/RichText/`LinkCopyDialog` 验证：无选区时 link 按钮可用，`example.com`、`example.com/path`、`http://...`、`www....` 判为网络地址并补 `https://`、插入 🛜，`my secret 123`、`C:\...`、`mailto:...` 等判为非网络地址、插入 🔗 并原样保存；选中文字时插入图标替换选区；Web 编辑时 Ctrl+单击 🛜 调用 `window.open`，Ctrl+单击 🔗 弹出内容窗口（内容为原文字，有 Copy/Close 按钮，Copy 后提示 Copied）；Web 列表行的 🛜 直接打开、🔗 直接弹出内容窗口；QML 插入、光标位置、`notesFormat` 下标（含 BMP 之外图标）和 `LinkCopyDialog` 的复制按钮验证通过；列表 RichText 的 `onLinkActivated` 对网络/非网络 href 都正常触发并原样传出。完整 `TodoDetailPage` 里的链接按钮/对话框点击和 `TodoDelegate` → `TodoListPage` 的 `linkCopyRequested` 连接只通过了启动加载检查，未在完整页面里点击验证；Android / iOS 上的点击和复制窗口**未验证**。
- 选中已有链接图标再点链接按钮编辑链接（`qml/common/TodoDetailPage.qml` 的 `linkDialog.editLink`/`openFor`/标题 `Edit link`、`web/js/detail-view.js` 的链接按钮 `editing` 判定/预填输入框/标题、`i18n/ctod_zh_CN.ts`/`.qm`/`translations_rc.py` 的“编辑链接”）已在 Windows 上验证：用真实的 `TodoDetailPage` 组件（假模型 + 真实 `NotesEditor`）加载 `hello 🛜 tail`（`[[6,7,"https://example.com"]]`），选中 🛜（文档位置 6–8）后调用 `linkDialog.openFor()`：`editLink=true`、标题 `Edit link`、输入框预填 `https://example.com`；改成 `my secret 123` 确定后文字变成 `hello 🔗 tail`、`notesFormat=[[6,7,"my secret 123"]]`；再次选中 🔗 编辑为 `new.example.com` 后变回 `hello 🛜 tail`、`notesFormat=[[6,7,"https://new.example.com"]]`；无选区（光标在 0）和选区覆盖 `hello 🛜`（0–8）时都是 `editLink=false`、标题 `Add link`、输入框为空。Web 用 Edge 无头浏览器（CDP）验证：新建任务输入 `hello ` 插入 🛜，选中图标点链接按钮标题 `Edit link`、输入框 `https://example.com`，改为 `my secret 123` 后 DOM 变为 `hello <a ... data-href="my secret 123">🔗</a>`，再编辑为 `new.example.com` 后变回 🛜，保存后 API 返回 `'hello 🛜'`、`[[6,7,"https://new.example.com"]]`；选中整段 `hello 🛜` 时标题 `Add link`、输入框为空。`Edit link` 的中文翻译“编辑链接”已编译进 `.qm` 并验证能翻译。Android / iOS 真机上的选择与点按**未验证**；本机 `pyside6-qmllint.exe` 被 Application Control 策略阻止未运行。
- 旧版文字链接的自动转换与移除蓝色下划线（`ctod/common/note_links.py` 的 `migrate_links`、`storage.py` 打开数据库和 `add`/`update` 时迁移、`notes.py` 的 `set_content`/`_set_link`、`model.py` 的 `notes_rich_text`、`web/js/notes.js` 的 `migrateLinks`、`web/css/app.css` 的 `.notes-link`）已在 Windows 上验证：Python 检查了 `migrate_links`（网络地址/非网络内容、多个及相邻区段、已是图标不变、重复运行不变、含 BMP 之外字符）、打开旧数据库时自动改写（含 trash 行）、`add`/`update` 时转换、`TodoListModel` 的 `notesRich` 和 `NotesEditor.load` 的旧格式转换；QML 编辑器的链接字符格式只有 anchor，前景色为 NoBrush、无下划线；`notes_rich_text` 输出链接为 `color:#8E8E93;text-decoration:none;`（用 QTextDocument 解析确认灰色无下划线）。Web 用 Edge 无头浏览器（CDP）打开含旧数据库行的临时服务：API 返回 `see old link🛜` 与只指向图标的 `[[12,13,"https://example.com"]]`，列表显示文字后加 🛜，图标和普通网址的 `getComputedStyle` 为 `color: rgb(142, 142, 147)`、`text-decoration-line: none`，`.notes-editor .notes-link` 为继承文字色无下划线；`migrateLinks` 也在页面里用模块调用验证（含 BMP 之外图标）。`tests/common/test_images.py::test_notes_rich_text_keeps_whitespace_and_links` 仍断言旧的 `#007AFF` 样式，按快速模式未改用例（已记入 AGENTS.md 第 5 节）；Android / iOS 真机上的显示与转换**未验证**。
- 备注链接只落在选中的文字上（旧版选中文字加链接的逻辑，现工具栏改为插入图标链接，见上一条；`ctod/common/notes.py`、`qml/common/TodoDetailPage.qml`、`web/js/notes-editor.js`）已在 Windows 上用真实 QML `TextArea` 模拟按键和 Edge 无头浏览器（CDP）验证：选区首尾多选的空格/换行不会成为链接；在链接末尾输入空格、Enter、字母后，保存的 `notesFormat` 仍只有原来的链接区段，新增文字为普通文字；在链接中间输入的字仍在链接里；撤销逐次恢复；Web 端普通输入、退格、替换选区、撤销和保存后的 `notesFormat` 正常。Android / iOS 软键盘与输入法的输入路径**未验证**（QML 用 `notesAtLinkEnd` 拦截按键并用 `_normalize_links` 在文字变化后兜底，Web 用 `compositionend` 处理合成输入）。
- 日期标题行的农历紧跟阳历日期（同一个左侧行，`qml/common/TodoListPage.qml` 的 `dayTitle` / `dayLunar`；阳历日期按可用宽度省略，农历总是完整显示）：已在 Windows 真实窗口里验证过（420 / 360 / 1000 宽和最大化：农历都紧接在阳历日期右边、两个按钮在最右边，360 宽时阳历日期省略、农历完整）。它是共用 QML，Android / iOS 上布局相同但没有在真机上验证。
- 验证方式：日常改动优先在 Windows 上验证（`python -m pytest` + `python main.py` + 启动真实窗口做渲染检查）；只有明确要求在 Android / iOS 真机上验证时，才用 `./deploy.sh android` / `ios` 打包并装到真机检查。手工排序（长按拖动）、接着的左右滑动动作、单击展开都已用模拟的长按 + 拖动在 Windows 上验证过（真实窗口：一次拖动连续经过多行、隐藏了已完成任务的列表、停在下边缘持续滚动到底、拖到最后一行下方、短行拖过高行不来回跳、左滑松手后按钮保持打开、打开后再右拖到一半时按钮与行上图标不重叠（截图核对））；Android/iOS 真机上的手感（长按时长、边缘滚动速度）**未验证**。筛选菜单（“仅”单选、“多选…”窗口的任一/全部条件、取消/清除、列表上方的筛选条及 “✕”；日期视图中的筛选（仅未完成 / 仅拖延 / 仅日记，未完成筛选下完成任务后约 0.7 秒隐藏），两个视图的筛选互不影响）已在 Windows 真实窗口里用模拟点击验证过（中英文界面）；手机上的筛选窗口布局**未验证**。日期与时间（详细信息页的日期日历里今天之前变灰不可选、时间开关与开始/结束滚轮、已过的时间和结束早于开始时提示且不能保存、测试模式下可选之前的日期和时间、保存后日期视图按时间排序并在左边显示开始/结束时间、长按日历上今天之后的某天新建当天任务而长按之前的日期无反应）已在 Windows 真实窗口里验证过（中英文界面）；手机上长按日历日期和时间滚轮的手感**未验证**。移除列表视图和地址视图后（启动即为日期视图、“••• → 地址列表”打开地址列表并能编辑、其中 “+” 新建地址条目、✕ 和 Esc 回到日期视图、筛选只剩未完成/拖延/日记）已在 Windows 真实窗口里用模拟点击验证过（中英文界面）；Android 返回键从地址列表回到日期视图**未验证**。
- 源码按 common / platform 重新组织后（`ctod/common`、`ctod/platform/<windows|ios|android>`、`qml/common`、`qml/platform/windows`，Android 的 Java 代码移到 `ctod/platform/android/java`，`deploy.sh` 的 `android.add_src` 随之修改）：Windows 上 `pytest`、`qmllint` 和 `python main.py`（含托盘）已验证；Android 打包（buildozer 从新路径加入 Java 代码）和 iOS 打包**未验证**。
- `./deploy.sh android --install` 已经在 Windows 的 Git Bash 里直接执行验证过：脚本转给 WSL2 构建 aarch64 debug APK（用 `~/venvs/ctod-android` 和 `~/wheels` 里的 wheel、跳过 pytest），再用 Windows 的 `adb.exe` 通过 `adb install -r` 装到真机，全程 exit 0（输出 `Success` / `Installed on <序列号>`）。`--arch x86_64`、`--release`、没有可用设备/未授权设备时的分支，以及 macOS 上的行为**未验证**。
- 窗口大小记忆（Windows）已在真实窗口里验证过：改变大小后最大化、隐藏到托盘再退出，保存的是改变后的普通大小；再次启动按该大小打开；保存的值过大时缩小到屏幕可用区域、过小时放大到 320×480、格式不对时用默认大小。多显示器（保存时窗口在副屏）**未验证**。
- 日期视图隐藏/显示日历的按钮已在 Windows 真实窗口里验证过（中英文界面：点一下日历隐藏、任务列表占满剩下的高度，再点一下恢复；截图核对）；手机上按钮的点按手感**未验证**。
- “•••” 菜单（条目直接列出，没有“更多”一级）已在 Redmi K50（HyperOS / Android 14）真机上验证过：菜单整体显示在状态栏下面（截图核对），各菜单项可点，“语言”子菜单同样在状态栏下面；桌面（Windows）上菜单显示在按钮下方、点“地址列表”照常切换（真实窗口验证）。
- 地址列表行右侧的导航箭头已在 Windows 真实窗口里验证过（截图核对）：有位置的地址条目在标题右侧显示蓝色导航箭头，没有位置的不显示；点击它打开高德地图网页（记录到的链接是 `https://uri.amap.com/navigation?to=<GCJ-02 坐标>&mode=car&src=CToD&callnative=1`；位置是文字地址且没有 Key 时是 `https://uri.amap.com/search?keyword=…`）；点击不会折叠/展开这一行，行内不再重复显示只读的位置图标。Android（`MapLinkActivity` → 高德 App）和 iOS（`iosamap://`，见上面 iOS 一节）的这一路径**未验证**。
- 列表行的展开状态（有备注默认展开、没备注只显示标题，单击切换并记住）已在 Windows 真实窗口里验证过（中英文界面，截图核对）：没有备注的行一启动就只显示标题、有备注的行显示备注和最下面一行的时间；点一下没有备注的行展开（显示时间）、再点收起；点一下有备注的行折叠（标题行右边出现备注图标）、再点展开；重启后用同一个数据库打开，各行的展开/折叠保持原样（包括手动折叠的有备注的行）。状态图标移到“创建于 …”左边且只读（点图标折叠这一行、不再弹出优先级菜单/重复窗口/闹钟时间窗口）、折叠后有备注时显示备注图标，也在同一次检查里核对过。手机上的点按手感**未验证**。
- 日记列表和修改时间已在 Windows 真实窗口里验证过（中英文界面，截图核对）：日期视图不再显示日记、日历上没有小蓝点；“••• → 日记列表”列出全部日记（左边一列是日期，行首仍是笔记本图标），其中 “+” 新建的记录是日记，保存后出现在日记列表而不在日期视图；✕ / Esc 回到日期视图；行底部“创建于 …”后面显示“修改于 …”，详细信息页保存了改动才更新，未改动的保存不更新。手机上的布局（英文时这一行折行）**未验证**。
- 行底部时间和状态图标已在 Windows 真实窗口里验证过（中英文界面，截图核对）：“创建于 …”总是显示，已完成的后面接“完成于 …”，最后是“修改于 …”；没设置闹钟/重复的任务不显示这两个图标，设置了的显示蓝色闹钟/循环图标。手机上**未验证**。
- 日记类型固定与日记列表排序已在 Windows 真实窗口里验证过（中英文界面，截图核对）：日记列表 “+” 新建页没有日记/地址开关，“日期与时间”一栏只剩“日期”（标题为“日期”，没有时间行和提示），日历上过去的日期可选，选过去/将来的日期都能保存；编辑已有日记同样只有日期，改到将来的日期后排到最上面；普通任务打开“日记”后开关和时间行立即隐藏、开始/结束时间清空；日记列表按日记的日期最新在前（同一天按左列显示的时间晚的在前，再按创建时间新的在前），左边一列为日记的“年/月/日”，时间在当天写的为实际创建时分、为之前/之后的日期写的为“00:00”，底部创建于/修改于为实际时间，各行对齐，不能拖动。手机上**未验证**。
- 往日未完成任务自动顺延已在 Windows 上验证过（模型 + 真实窗口，中英文界面，截图核对）：启动时往日未完成的普通任务复制到今天（备注、位置、闹钟时间照搬，创建于今天 09:00、没有修改时间，左边显示 09:00，原设置的开始/结束时间不带过来），再次运行不会重复复制；往日已完成的任务、日记、重复任务（自己顺延，只留一条已顺延记录）不受影响；原来那天的记录显示灰色垃圾箱图标和“已顺延”，圆点不可点、不能保存修改，左滑只有“复制”“删除”（往日已完成的仍是“详情”“复制”“删除”）；从垃圾箱恢复到原日期时保持原样（仍是已顺延，创建/修改时间不变），恢复到今天时创建时间为现在、没有修改时间、不再是已顺延，左边显示新的创建时间；新建到明天的任务左边显示 09:00、创建于仍为实际时间，删除后恢复到原日期仍显示 09:00。过 0 点时由每分钟的检查顺延（与重复任务同一个定时器），这一点和手机上**未验证**。
- 重复任务（每 N 天）未完成时逐日顺延已在 Windows 上验证过（模型按天模拟 + 真实窗口，中英文界面）：按用户给的例子（每 3 天的 E0，第 1、2 天顺延，第 2 天改标题，第 3 天（周期日）只有一条且是改过的那条的副本，第 5 天再改，第 6 天是第 5 天那条的副本）；第 7 天完成后下一次是第 9 天、第 9 天完成后下一次是第 12 天（周期仍从第 0 天算），第 8 天没有任务；今天的副本有重复图标、左边 09:00，昨天的记录是垃圾箱图标、没有重复图标。每年重复、手机上**未验证**。
- 移除 “••• → 筛选”、新增“隐藏已完成”按钮已在 Windows 真实窗口里用模拟点击验证过（中英文界面，截图核对）：菜单里没有筛选，列表上方没有筛选条；按钮在日历按钮左边，点后隐藏当天已完成的任务（按钮蓝底白勾、提示变为“显示已完成”），此时完成一个任务约 0.7 秒后隐藏，再点重新显示全部。手机上**未验证**。
- 移除“拖延 N 天”标签和“拖延”筛选后已在 Windows 真实窗口里验证过：日期已过、未完成的任务不再显示拖延标签；“筛选 → 仅”和“多选…”窗口只剩未完成、日记。
- 移除优先级后已在 Windows 真实窗口里验证过：列表行没有旗子图标，详细信息页没有“优先级”一栏；保存已有任务时不改它原来的优先级值，新任务仍是默认值（数据层保留，界面不再使用）。
- 去掉列表行的“今天/之前/未来”标签后已在 Windows 真实窗口里验证过：行上不再有该标签；往日已完成的任务仍锁定（昨天完成的任务 locked，今天完成的不 locked）。
- 日期视图取消按时间排序后已在 Windows 真实窗口里验证过：当天的任务按手工顺序（创建顺序）排列，与开始时间无关；长按拖动可以调整顺序并保存；改了开始/结束时间后位置不变，左边的时间列显示新的时间（截图核对）。
- 已在 Redmi K50（HyperOS / Android 14）真机上验证过的功能（历史记录，之后不再逐项重复点验）：启动、增删改查、地图选点（拖动 + 右侧 ＋/－ 缩放、搜索框右侧的“搜索”按钮、顶部一行避开系统状态栏）与定位、导航图标打开高德 App、提醒（闹钟准时响铃 + 全屏提醒界面）、日记（新建时打开开关、行首显示笔记本图标且点不动、筛选“仅日记”、日历上的蓝色小点）、地址条目/地址视图（菜单切换到地址视图、行首是大头针且行内只剩导航图标、地址视图里 “+” 新建时不显示类型开关、位置输入框直接出现、“位置”开关不显示、保存后只出现在地址视图；已存在的地址条目再编辑时同样不显示类型开关和“位置”开关；普通任务里打开“地址”后类型开关立刻消失、位置输入框直接出现）、列表与日期视图上方的完成度（“已完成 1 / 13”、百分比和进度条）、详细信息页在输入法弹出时能上下滑动且正在输入的输入框会自动滚到键盘上方、菜单里选过的项目再次打开时不再带灰色高亮、备注中插入图片（选择器多选后插入并保存）。尚未验证：返回键、全屏提醒在锁屏上的自动弹出（依赖 MIUI 的“后台弹出界面”权限）。如果地图空白，先检查生成工程的 `libs` 中是否包含 `geoservices` 插件。
- Web 版（`web_server.py` + `ctod/platform/web/` + `web/`）已在 Windows 上用 Python 3.9 + PySide6 6.10.3 启动测试服务（`127.0.0.1:18081`），用系统 Edge 无头模式通过 CDP 驱动真实浏览器逐项点击、输入并截图核对（不是 Qt WebEngine）：认证（登录错误提示、会话 Cookie、退出 / 重新登录、修改密码错误留在对话框并提示 / 成功、1 位简单密码可改密并登录、空密码拒绝并提示“密码不能为空”、多用户数据隔离）、主界面（日历 42 格、农历 / 节日 / 节气、中文周一起始与英文周日起始、隐藏日历 / 隐藏已完成并记忆、完成度、行按备注默认展开、单击标题切换并记住、时间列、创建 / 完成 / 修改时间、状态图标、测试模式 5 连点、左滑操作、长按拖动排序、隐藏已完成约 0.7 秒消失、自动顺延的今天副本 09:00 和昨天的垃圾箱图标 / “已顺延” / 仅复制和删除）、详细信息页（新建 / 编辑、标题必填、日记 / 地址类型切换后永久隐藏、日期日历内联展开与过去日期禁用、长按日历日期新建、时间默认下一整点 +1 小时及过去时间 / 结束早于开始 / 闹钟已过 / 短重复已过校验、重复编辑器每 2 天保存并显示、位置输入与地图选点、只读锁定详情）、备注（链接对话框自动补 `https://`、数字 / 图标弹窗、图片上传插入、Enter 换行、Tab 4 空格、Ctrl+Z 撤销、右键“复制 / 全部复制”——后来改为右键不显示自定义菜单，见下条；图片全屏查看器双击缩放与 Esc 关闭）、地址列表导航箭头和高德导航 URL 坐标转换、日记列表日期与倒序、复制窗口过去日期禁用、垃圾箱恢复 / 清空、桌面数据导入（有效 zip 替换数据；无效 zip 显示中文“导入失败：不是有效的 zip 文件”）、中英文切换（含 Web 专用词条与改密 / 导入对话框）、快捷键 Ctrl+M/A/D/T/E 与 Esc、放弃更改确认、桌面 1100×800 和窄屏 420×850 布局截图。**未验证 / 未实现**：系统提醒 / 推送通知（本版不实现）、真实手机浏览器（仅无头 Edge 窄屏模拟）、Safari / Firefox、HTTPS 反向代理实际部署、浏览器粘贴图片、Ctrl+单击打开备注链接和链接删除、带 Key 的高德搜索 / 逆地理成功路径及定位失败分支、`python web_server.py user add` / `user passwd` 的交互式密码输入（只验证了 `user list`）、`pagehide` 自动保存、并发修改行为；Web 版还没有单元测试和自动化 UI 脚本（已记入 AGENTS.md 第 5 节）。
- Web 版已在 Raspberry Pi 4B（Raspberry Pi OS Lite，Debian 13 trixie aarch64，Python 3.13.5，Linux 6.18.65+rpt-rpi-v8）上部署并验证：系统安装 `python3-pip`、`libegl1`、`libgl1`、`libxkbcommon0`、`libdbus-1-3`、`libfontconfig1` 和 `python3-dev` 等；用 `python3 -m venv` 建虚拟环境并从清华镜像安装 `PySide6-Essentials 6.12.1`（`shiboken6 6.12.1`，`QtCore/QtGui/QtNetwork/QtQuick` 导入通过，约 84 MB wheel）；把 `web_server.py`、`ctod/__init__.py`、`ctod/common/`、`ctod/platform/__init__.py`、`ctod/platform/web/`、`web/`、`i18n/ctod_zh_CN.ts`、`res/wawaj.png` 复制到 `~/ctod-web/app`；时区设为 `Asia/Shanghai`（`timedatectl` 确认 CST +0800）；用 `web_server.py user add`（非交互管道输入，getpass 给出 echo 警告）创建账号；systemd 服务 `ctod-web.service`（`User=cil`、`WorkingDirectory`/`ExecStart` 指向 `~/ctod-web/app`、`--host 0.0.0.0 --port 8080 --data-dir ~/ctod-web/data`、`Restart=on-failure`）已 enabled 且 active，`ss` 确认监听 `0.0.0.0:8080`，`systemctl restart` 后 MainPID 变化并恢复 200。从 Windows 通过局域网 HTTP 验证：`GET /` 200、登录 API 与会话 Cookie、bootstrap 返回 `today=2026-12-17`；再用真实 Edge 无头模式（CDP）访问树莓派地址登录（中文界面、日期视图、42 格日历和农历），经 “+” 新建任务并出现在当天列表，随后用 API 删除并清空垃圾箱（截图核对页面布局）。服务空闲 RSS 约 70 MB（VSZ 约 162 MB），系统可用内存约 3.5 GiB。**未验证**：树莓派重启后的自动启动（只确认 `systemctl is-enabled` 为 enabled）、Wi-Fi 断电恢复、HTTPS 反向代理 / 公网访问、并发请求下的稳定性；`user passwd` 交互式命令行未测。
- `./deploy.sh web` 已在 Windows Git Bash 上对树莓派验证：`.deploy.local`（不提交，仅设置 `WEB_HOST`、`WEB_USER`）；`--dry-run` 正常输出将同步的文件；`./deploy.sh web --onefile` 报 “only for the windows target”、`./deploy.sh windows --web-host ...` 报 “only for the web target”、未配置 `WEB_HOST` 时提示需要 host；实际部署使用现有 SSH 密钥，`tar` 打包上传后远程替换 `~/ctod-web/app`（`~/ctod-web/data` 和 `~/ctod-web/venv` 保持），`ctod-web` 的 `ActiveEnterTimestamp` 更新、MainPID 变化，远程 `/tmp/ctod-web-deploy-*.tar.gz` 已删除，远程 `web_server.py` 和 `web/js/main-view.js` 的 sha256 与本地一致；执行 `sudo -k` 清除 sudo 时间戳后再次部署，`ssh -tt` 出现 sudo 密码提示并能输入密码完成重启；部署后从 Windows 登录 API 和 bootstrap 均返回 200（`today=2026-12-17`）。**未验证**：Linux / macOS 宿主机执行该目标、未配置 SSH 密钥时的密码交互、非默认 `--web-ssh-port` / `--web-dir` 绝对路径 / `--web-service`、`pi` / `raspberrypi` 别名；没有自动化测试。
- 备注复制带图片/链接（`web/js/util.js` 的 `copyRich`、`web/js/notes.js` 的 `notesToHtml`、`web/js/notes-editor.js` 的 copy/paste 处理与 `insertContentAt`、`web/js/main-view.js` 的 `_openNotesMenu`；`ctod/common/notes.py` 的 `copy_notes`/`clipboard_notes`/`slice_notes`/`clipboard_html` 与 `NotesEditor.copySelection`/`copyText`/`pasteNotes`、`qml/common/TodoDelegate.qml` 的 `copyNotes`、`qml/common/TodoDetailPage.qml` 的 `Keys.onPressed`；`ctod/common/model.py` 的 `_store_images` 改为只复用任务自己的图片文件名，其它任务已存的图片在保存时复制成新文件）：Web 端已在 Windows 上用 Edge 无头模式（CDP，`127.0.0.1:18086` 本地服务）验证：在详细信息页备注编辑器中全选 Ctrl+C，再在新任务的编辑器中 Ctrl+V，图片保留；在列表行展开的备注中选区后 Ctrl+C 再粘贴到新任务编辑器，图片保留；右键“全部复制”再粘贴，图片保留；带链接的备注复制粘贴后链接格式保留（`[[0,5,"https://example.com/"]]`，浏览器默认 HTML 复制会把 `https://example.com` 规范成带 `/`；自定义格式保留原样）；粘贴后保存的任务得到独立的图片文件（源任务 `9d94…png`，目标任务 `0ca1…png`），不会共享文件。Python 侧用脚本验证了 `copy_notes` 的自定义格式、HTML、纯文字和选区切片，`NotesEditor.copySelection`/`pasteNotes`（含图片和链接，含替换选区），以及 `save` 时把其它任务的图片复制成新文件、编辑自身保留原文件；`test_notes.py`、`test_images.py` 通过（`test_model.py` 6 条失败为 AGENTS §4/§5 记录的历史失败，与本次改动无关）；`python main.py` 启动无 stderr 输出。地址列表 / 日记列表的 ✕：Web 端已验证按钮在右上角（距右 12 像素、40×40 圆、`rgba(118,118,128,0.16)` 底色、标题居中，地址列表和日记列表均截图核对）；QML 端改为右上角 40×40 白色圆形 `Material.background` 按钮，只确认 `python main.py` 启动无 QML 报错，**未在真实窗口点击验证**，本机 `pyside6-qmllint.exe` 被 Application Control 策略阻止未能运行；iOS / Android 上的备注剪贴板复制粘贴**未验证**（`QClipboard` 在 Android 上按纯文本/图片处理，自定义 MIME 可能不可用）。
- 图片查看器右键“复制”（`web/js/image-viewer.js` 的 contextmenu 与 `copyViewerImage`/`copyImageHtml`/`toPngBlob`、`web/js/notes-editor.js` 的 `parseCopiedHtml` 支持 `data:image/` 与 `onPasteContent`、`web/js/detail-view.js` 的 `dataUrlToBlob`/`onPasteContent`、`web/css/app.css` 的 `.popover.image-viewer-menu`、`web/js/dialog.js` 的 `positionPopover` 底部限制；`ctod/common/clipboard.py` 的 `ImagePaster.copyImage`、`qml/common/Main.qml` 的 `imageViewerRightClick` TapHandler、`imageMenu` 与 `copyImageItem`；`web/i18n-web.json` 的“Image copied / Could not copy the image / Could not paste the image”）：Web 端已在 Windows 上用 Edge 无头模式（CDP）验证：安全上下文（`http://127.0.0.1:18086`）在备注图片上点击打开查看器，右键出现 “Copy” 浮层菜单（截图核对），点击后提示 “Image copied”，`navigator.clipboard.read()` 读到 `image/png`（508 字节）；非安全上下文（`http://192.168.1.3:18088`，`isSecureContext=false`、`navigator.clipboard` 不存在）右键点击 “Copy” 后提示 “Image copied”，复制内容为含 `data:image/png` 的 HTML，在新任务备注编辑框 Ctrl+V 后图片自动上传为 `/api/v1/pasted/...` 并插入，保存后得到独立图片文件（源任务 `0627…png`，目标任务 `045b…png`）。QML 端用脚本验证 `ImagePaster.copyImage`：`setMimeData` 带上 `application/x-qt-image`（12×8 图像）和 `text/uri-list` 文件 URL，路径无效时返回 False，`paste()` 能取回该文件 URL；`python main.py` 启动无报错（`Main.qml` 的 TapHandler 与 Menu 能加载）。**未验证**：QML 全屏图片右键菜单在真实窗口的弹出位置与点击（`imageMenu.popup()`）、Android / iOS 上的右键/复制、非 base64 的 data URL 粘贴、HTTP 下粘贴到 CToD 之外的富文本应用是否接受 data URL 图片；本机 `pyside6-qmllint.exe` 仍被 Application Control 阻止未运行。
- Windows / Android / iOS 登录与数据同步（`ctod/common/sync.py`、`ctod/common/sync_merge.py`、`ctod/common/storage.py` 的 `export_rows`/`next_id_hint`/`replace_sync_rows`、`ctod/common/model.py` 的 `reload`、`ctod/platform/web/api.py` 的 `POST /api/v1/sync` 与 `PUT /api/v1/sync/images/<文件名>`、`main.py`、`qml/common/Main.qml`、`qml/common/TodoListPage.qml` 的“••• → 登录…”、`qml/common/LoginDialog.qml`、`i18n/ctod_zh_CN.ts`/`.qm`/`translations_rc.py`）：已在 Windows 上验证：Python 脚本检查了 `sync_merge`（只有一端修改、两端都改时服务器保留原 id 并给 App 版本新 id、没有基线且不同、新行保持 id、本机删除/服务器修改、服务器删除/本机修改、更新后再次同步）和 `TodoRepository.export_rows`/`replace_sync_rows` + `TodoListModel.reload`；用真实本地 `web_server.py` 和真实 `SyncService`（QSettings 用临时 ini）验证了错误密码提示且保存地址/端口/用户名、登录后自动首次同步、两个客户端对同一个 id 的冲突同步（最终两边都是服务器版本 id 1 和 App 版本 id 2）、图片上传和另一客户端下载（字节一致）、退出登录清空 token 但保留地址/端口/用户名、连接失败保留输入（无密码）、模型变化防抖自动同步、重新创建 `SyncService` 用保存的 token 自动恢复并同步；QML 用真实 `LoginDialog` 组件验证了预填地址/端口/用户名、密码为空、登录按钮启用条件、登录失败中文提示、登录成功关闭窗口、已登录视图（账号、服务器、状态）和退出登录回到表单且密码为空；用真实 `main.py` 窗口验证了 “•••”菜单里有“登录…”且在“关于”上方、点开后对话框显示、默认端口 8080、关闭；`python main.py` 启动无 stderr，直接运行 `PySide6/qmllint.exe` 检查 `LoginDialog.qml`/`TodoListPage.qml`/`Main.qml` 没有输出；`i18n/ctod_zh_CN.ts` 的新词条已填中文并重新生成 `.qm` 和 `translations_rc.py`（顺带补上了之前遗留的 `LinkCopyDialog` 和 `Main` 中显示成 `??` 的中文翻译）。**未验证**：Android / iOS 真机上的登录与同步、HTTPS 服务器（只验证了 HTTP）、浏览器前端与 App 同时使用时的实际刷新（只验证了 API 和 `revision`）、大量数据或大图片的同步性能；Web 版本身没有改动前端代码。`deploy.sh` 的 Android 清单补丁（`usesCleartextTraffic`、`windowSoftInputMode`、组件）在样例 `AndroidManifest.xml` 上跑过脚本验证（插件/权限只检查了 `bash -n`），没有重新打包 APK。
- 跨天顺延副本同步去重（`ctod/common/storage.py` 新增 `copied_from` 列及 `add`/`export_rows`/`replace_sync_rows` 读写；`ctod/common/model.py` 的 `carry_over` 和 `_add_day_copy` 写入原始根 id；`ctod/common/sync_merge.py` 的 `_collapse_generated_copies`/`_pick_copy`/`_same_source`/`_source_signature`，以及 `row_hash` 在 `copied_from` 为空时保持旧基线兼容）：已在 Windows 上用 Python 脚本验证：本机和服务器各自 `carry_over` 后（两边副本 id 不同，或同 id 但图片文件名、排序位置不同）合并只剩一份；本机修改过或完成过的副本保留本机内容；连续两天没有同步、两边 id 链不同时每一天的副本仍各合并成一份；两个从未同步、恰好 id 相同的无关任务顺延出的副本没有被误合并；重复任务 `roll_repeats` 生成的过去日期副本也会去重；旧数据库自动补 `copied_from` 列并 `export_rows`/`replace_sync_rows` 往返正确，`copied_from` 为空的旧基线哈希不变；本地 `web_server.py` + 真实 `SyncService` 的登录 / 同步 / 冲突 / 图片 / 退出 / 重启恢复集成测试重新通过；`tests/common/test_storage.py`、`test_i18n.py` 共 34 项通过；`python main.py` 启动无 stderr。**未验证**：Android / iOS 真机、真实时钟跨天（用 `date` 参数模拟多日）、Web 浏览器与 App 在跨天后同时在线时的页面刷新。
- Web 端移除测试模式、语言设置、导入桌面数据和修改密码，并修复日历选中日期的蓝色背景与农历（`web/js/main-view.js`、`store.js`、`app.js`、`i18n.js`、`api.js`、`detail-view.js`、`calendar.js`、`web/css/app.css`、`web/i18n-web.json`；`ctod/platform/web/api.py`、`accounts.py`、`contexts.py`，删除 `ctod/platform/web/import_data.py`；`README.md` / `ARCH.md` / `PLAT.md`）：已在 Windows 上用 Edge 无头浏览器（CDP，临时服务，浏览器 locale 设为中文）验证：登录页和界面固定为英文；日历选中日期（17 日）的蓝色背景完整包住农历文字（几何核对蓝色背景高 42.53px、农历文字区域完全位于其中，`初九` 为白色；截图核对）；“•••” 菜单只有 Address list / Diary list / Trash / AMap key… / About / Log out，没有 Language、Import desktop data、Change password 或 Test mode；关于窗口中连点版本号不会开启测试模式；`/api/v1/bootstrap` 和 `/api/v1/settings` 返回中不再有 `testMode` / `language`；`/api/v1/test-mode`、`/api/v1/import/desktop`、`/api/v1/auth/password` 均返回 404；Web 端新建任务保存后立即从 `/api/v1/todos` 读到（其他列表操作和设置也直接调用服务端接口）；旧的 `accounts.db`（`user_settings` 带 `language` 列）仍可读取/更新设置、创建用户和由管理员改密；`tests/common/test_storage.py`、`test_i18n.py` 共 34 项通过。Web 端修改一直是通过服务端接口立即提交（详细信息页在点 ✓ 保存时提交），本次确认不需要改动；服务端**不主动推送**更新，其他在线设备和浏览器仍靠每 15 秒轮询（App 还有本机变化防抖）发现变化。**未验证**：真实手机浏览器 / Safari / Firefox、树莓派重新部署后的浏览器实测、跨天真实时钟。
- 备注链接统一显示 🔗、链接详情支持复制和前往（`ctod/common/note_links.py` 的 `LINK_ICON`/`goto_url`/`normalize_link`/`link_icon`/`migrate_links`、`ctod/common/notes.py` 的 `NotesEditor.gotoUrl`/`insert_link`、`qml/common/LinkCopyDialog.qml` 的 `showGoto`/`gotoText`、`qml/common/TodoDelegate.qml` 的 `onLinkActivated`、`qml/common/TodoListPage.qml`、`qml/common/TodoDetailPage.qml` 的 `openLinkTool`/链接按钮/Ctrl+单击/只读单击、`web/js/notes.js` 的 `gotoUrl`/`normalizeLink`/`linkIcon`/`migrateLinks`/`renderNotes`、`web/js/dialog.js` 的 `showLinkCopyDialog`/`openNoteLink`、`web/js/detail-view.js`、`web/i18n-web.json`、`i18n/ctod_zh_CN.ts`/`.qm`/`translations_rc.py` 的 `Goto` → 前往）：已在 Windows 上验证：Python 检查了所有链接插入/图标都是 🔗、`normalize_link` 只去首尾空白、`goto_url` 补 `https://`、旧的 🛜 与旧版文字链接自动转成 🔗、旧数据库打开/`add`/`update` 迁移、`NotesEditor.insertLink`/`load`/`gotoUrl`、`notes_rich_text` 迁移；Web 用 Edge 无头浏览器（CDP）验证新建任务输入 `example.com` 插入 `🔗` 且 `data-href=example.com`，列表点击弹出详情显示 `example.com`、按钮 `Copy, Goto, Close`，点 Goto 调用 `window.open("https://example.com")`，编辑时选中图标点链接按钮和 Ctrl+单击都只显示 `Copy, Close`，无 JS 异常；QML 用组件级真实 `LinkCopyDialog` 验证 `showGoto=true` 显示 Goto/Copy、Copy 写入剪贴板并关闭，`showGoto=false` 只有 Copy、没有 Goto，Close 关闭；`LinkCopyDialog.qml`/`TodoDelegate.qml`/`TodoDetailPage.qml`/`TodoListPage.qml` 通过 `PySide6/qmllint.exe`；`python main.py` 启动无 stderr；`tests/common/test_i18n.py`、`test_notes.py`、`test_storage.py` 通过。**未验证**：Android / iOS 真机上的点按与复制窗口、完整 QML 真实窗口里列表/详细信息页的点击打开与 Goto、旧 🛜 数据在 Web 页面/App 里的完整显示；本机 `pyside6-qmllint.exe` 被 Application Control 策略阻止未运行。
