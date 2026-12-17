[app]

# title of your application
title = CToD

# project root directory. default = The parent directory of input_file
project_dir = .

# source file entry point path. default = main.py
input_file = main.py

# directory where the executable output is generated
exec_directory = .

# path to the project file relative to project_dir
project_file = 

# application icon
icon = res/wawaj.ico

[python]

# python path
python_path = 

# python packages to install
packages = Nuitka==2.7.11

# buildozer = for deploying Android application
android_packages = buildozer==1.6.0,cython==0.29.33

[qt]

# paths to required qml files. comma separated
# normally all the qml files required by the project are added automatically
# design studio projects include the qml files using qt resources
qml_files = qml\common\Main.qml,qml\common\TodoDelegate.qml,qml\common\TodoDetailPage.qml,qml\common\TodoListPage.qml,qml\common\CalendarPicker.qml,qml\common\TimePicker.qml,qml\common\MapPicker.qml,qml\common\Icon.qml,qml\common\RepeatEditor.qml,qml\common\LinkCopyDialog.qml,qml\common\LoginDialog.qml,qml\platform\windows\TrayIcon.qml,qml\common\SideWheelArea.qml,qml\common\maps.js

# excluded qml plugin binaries
excluded_qml_plugins = QtCharts,QtQuick3D,QtSensors,QtTest,QtWebEngine

# qt modules used. comma separated. left empty so it is computed from the imports on every run
modules = 

# qt plugins used by the application. only relevant for desktop deployment
# for qt plugins used in android application see [android][plugins]
# geoservices: map tiles and address lookup (QtLocation); tls: https
plugins = geoservices,networkinformation,position,tls

[android]

# path to pyside wheel
wheel_pyside = 

# path to shiboken wheel
wheel_shiboken = 

# plugins to be copied to libs folder of the packaged application. comma separated
# platforms/position are added automatically; the rest come from <bundled> entries in the
# dependency XMLs, which the tool does not expand: geoservices (map tiles via the osm plugin),
# tls (https to the amap API), networkinformation, and the image formats used by picked photos.
plugins = platforms_qtforandroid,position_qtposition_android,geoservices_qtgeoservices_osm,tls_qopensslbackend,networkinformation_qandroidnetworkinformation,imageformats_qjpeg,imageformats_qgif,imageformats_qwebp

[nuitka]

# usage description for permissions requested by the app as found in the info.plist file
# of the app bundle. comma separated
# eg = extra_args = --show-modules --follow-stdlib
macos.permissions = 

# mode of using nuitka. accepts standalone or onefile. default = onefile
mode = standalone

# specify any extra nuitka arguments
extra_args = --quiet --noinclude-qt-translations --assume-yes-for-downloads --windows-console-mode=disable --output-filename=CToD.exe

[buildozer]

# build mode
# possible values = [debug, release]
# release creates a .aab, while debug creates a .apk
mode = debug

# path to pyside6 and shiboken6 recipe dir
recipe_dir = 

# path to extra qt android .jar files to be loaded by the application
jars_dir = 

# if empty, uses default ndk path downloaded by buildozer
ndk_path = 

# if empty, uses default sdk path downloaded by buildozer
sdk_path = 

# other libraries to be loaded at app startup. comma separated.
local_libs = 

# architecture of deployed platform: aarch64 (real devices) or x86_64 (emulator)
arch = aarch64

