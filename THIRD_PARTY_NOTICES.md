# AnchorHop 1.0.0 — Third-party notices

AnchorHop is an independent companion. FlClash (GPL-3.0, https://github.com/concord-net/FlClash) is an external application. No FlClash installer, client or subscription is distributed here.

## Runtime components
- Python 3.12 (PSF License), including the Windows runtime and standard library.
- Qt 6 Core, GUI, Widgets and plugins, PySide6 Essentials and Shiboken6 6.12.1, under LGPL-3.0. Copyright The Qt Company Ltd and contributors.
- PyYAML (MIT), Pillow (HPND), psutil (BSD-3-Clause), cryptography (Apache-2.0 OR BSD-3-Clause), pywin32 (permissive Mark Hammond license), cffi (MIT) and bundled dependencies. See licenses/ for available upstream texts.
- PyInstaller bootloader, GPL with special distribution exception. https://pyinstaller.org/en/stable/license.html

## Qt user rights
Qt and Qt for Python are loaded as separate, replaceable libraries. Users may replace the distributed libraries with compatible modified versions and reverse engineer the application for debugging those changes. Retain these notices and the GPLv3 and LGPLv3 texts. Source locations for the corresponding versions:
https://download.qt.io/archive/qt/6.12/6.12.1/submodules/
https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/
https://code.qt.io/cgit/pyside/pyside-setup.git/
https://code.qt.io/cgit/qt/qtbase.git/

Before public redistribution, verify exact source availability and provide corresponding sources for the included copyleft libraries alongside release downloads. Application licensing does not override component licenses.

## Binary scope
The Windows build uses Qt Core, GUI and Widgets with Windows platform and image plugins. QtNetwork and QtSvg may be indirect plugin dependencies. No Qt commercial-only grant is claimed. The Python runtime includes OpenSSL, SQLite and other standard-library components. Windows runtime DLLs remain subject to Microsoft terms. DLLs are dynamically loaded from the portable directory. The release inventory records exact packaged files and hashes. Contact the project maintainer for corresponding sources before redistribution.

