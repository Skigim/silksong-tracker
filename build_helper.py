"""Packs helper.py with the parts of Python it needs into silksong-live.zip, so that visitors need not install Python. Run with the Windows Python from python.org."""
import io, sys, zipfile
from pathlib import Path

HERE, PYTHON = Path(__file__).parent, Path(sys.base_prefix)
NAME = f'python{sys.version_info.major}{sys.version_info.minor}'
BINARIES = ['python.exe', f'{NAME}.dll', 'vcruntime140.dll', 'LICENSE.txt', 'DLLs/_ctypes.pyd', 'DLLs/libffi-8.dll', 'DLLs/_socket.pyd', 'DLLs/select.pyd', 'DLLs/unicodedata.pyd']
UNUSED = {'__pycache__', 'site-packages', 'test', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'pydoc_data'}
START = '@echo off\r\ntitle Silksong live tracking\r\n"%~dp0python\\python.exe" "%~dp0app\\helper.py"\r\npause\r\n'


def library():
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for file in sorted((PYTHON / 'Lib').rglob('*.py')):
            name = file.relative_to(PYTHON / 'Lib')
            if not UNUSED & set(name.parts):
                z.write(file, name)
    return out.getvalue()


def build(target):
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('Start live tracking.cmd', START)
        for name in ('helper.py', 'live.py'):
            z.write(HERE / name, f'app/{name}')
        for name in BINARIES:
            z.write(PYTHON / name, f'python/{Path(name).name}')
        z.writestr(f'python/{NAME}.zip', library())
        z.writestr(f'python/{NAME}._pth', f'{NAME}.zip\n.\n..\\app\n')  # look nowhere else for modules


if __name__ == '__main__':
    target = HERE / 'silksong-live.zip'
    build(target)
    print(f'{target.name}: {target.stat().st_size / 1e6:.1f} MB')
