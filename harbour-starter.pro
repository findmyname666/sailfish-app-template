TARGET = harbour-starter
CONFIG += sailfishapp c++11
QT += quick

SOURCES += src/main.cpp

qml.files = qml/Main.qml
qml.path = /usr/share/harbour-starter/qml
INSTALLS += qml

SAILFISHAPP_ICONS = 86x86 108x108 128x128 172x172
