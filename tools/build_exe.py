#!/usr/bin/env python3
"""Build dist/HE68-Configurator.exe: the docs/ site plus a localhost launcher."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
NAME = 'HE68-Configurator'
ICON_PNG = ROOT / 'docs' / 'vendor-config' / 'logo' / 'he68pro' / 'logo.png'


def ensure(module: str, package: str) -> None:
    try:
        __import__(module)
    except ImportError:
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--quiet', package])


def main() -> None:
    ensure('PyInstaller', 'pyinstaller')
    args = [
        sys.executable, '-m', 'PyInstaller',
        '--noconfirm', '--clean', '--onefile', '--windowed',
        '--name', NAME,
        '--distpath', str(ROOT / 'dist'),
        '--workpath', str(ROOT / 'build'),
        '--specpath', str(ROOT / 'build'),
        '--add-data', f'{ROOT / "docs"}{os.pathsep}docs',
    ]
    try:
        ensure('PIL', 'pillow')  # lets PyInstaller turn the PNG logo into an .ico
        args += ['--icon', str(ICON_PNG)]
    except subprocess.CalledProcessError:
        print('Pillow unavailable; building without an icon')
    args.append(str(ROOT / 'launcher' / 'he68_launcher.py'))
    subprocess.check_call(args, cwd=ROOT)
    exe = ROOT / 'dist' / f'{NAME}.exe'
    print(f'Built {exe} ({exe.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
