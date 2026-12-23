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

[qt]

# paths to required qml files. comma separated
# normally all the qml files required by the project are added automatically
# design studio projects include the qml files using qt resources
qml_files = qml\common\Main.qml,qml\common\TodoDelegate.qml,qml\common\TodoDetailPage.qml,qml\common\TodoListPage.qml,qml\common\CalendarPicker.qml,qml\common\TimePicker.qml,qml\common\MapPicker.qml,qml\common\Icon.qml,qml\common\RepeatEditor.qml,qml\common\LinkCopyDialog.qml,qml\common\CopyDialog.qml,qml\common\LoginDialog.qml,qml\platform\windows\TrayIcon.qml,qml\common\SideWheelArea.qml,qml\common\maps.js

# excluded qml plugin binaries
excluded_qml_plugins = QtCharts,QtQuick3D,QtSensors,QtTest,QtWebEngine

# qt modules used. comma separated. left empty so it is computed from the imports on every run
modules = 

# qt plugins used by the application. comma separated
# geoservices: map tiles and address lookup (QtLocation); tls: https
plugins = geoservices,networkinformation,position,tls

[nuitka]

# mode of using nuitka. accepts standalone or onefile. default = onefile
mode = standalone

# specify any extra nuitka arguments
extra_args = --quiet --noinclude-qt-translations --assume-yes-for-downloads --windows-console-mode=disable --output-filename=CToD.exe
