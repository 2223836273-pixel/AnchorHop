from pathlib import Path
r=Path(SPECPATH).parent
ico=str(r/'packaging/anchorhop.ico')
a=Analysis([str(r/'app.py')],pathex=[str(r)],datas=[(ico,'assets/branding'),(str(r/'assets/branding/anchorhop-64.png'),'assets/branding'),(str(r/'THIRD_PARTY_NOTICES.md'),'.')],hiddenimports=['win32timezone'],excludes=['tkinter','PIL.ImageTk','webview','numpy','PyQt5','PyQt6','PySide6.QtQml','PySide6.QtQuick','PySide6.QtNetwork','PySide6.QtOpenGL','PySide6.QtDBus','PySide6.QtSvg','setuptools','pytest','unittest'])
a.datas=[x for x in a.datas if not x[0].endswith('.qm')]
# Fusion widgets need only the Windows platform and ICO decoder.
a.binaries=[v for v in a.binaries if ('/plugins/' not in v[0].replace(chr(92),'/') or v[0].endswith(('qwindows.dll','qico.dll'))) and not v[0].endswith(('opengl32sw.dll','Qt6Svg.dll','Qt6Network.dll'))]
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='AnchorHop',console=False,upx=False,icon=ico,version=str(r/'packaging/version.txt'))
coll=COLLECT(exe,a.binaries,a.datas,upx=False,name='AnchorHop')
