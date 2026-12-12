"""Build only Maa's Win32 input DLL from pinned local upstream archives.

Requires VS 2022 C++ and CMake. No downloads, game files or installed DLL edits.
Stop the development GUI/worker before rebuilding its isolated runtime.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
INPUTS=ROOT/'local/release-inputs'
WORK=ROOT/'local/touch-native-build'
RECIPE=ROOT/'native/maa-touch'
OUTPUT=ROOT/'local/touch-runtime'
ARCHIVES={
    'sources/MaaFramework-v5.16.0.zip':'ee34b26c555338994ceb13aad9b7d9faa3e930070071569aee797462c9a710c0',
    'MaaFramework-sdk.zip':'8be6c200d7b4bdaad2a116fbcc4d3c20107d76081e19a353ac54a3b77d854ef3',
    'MaaDeps-x64-windows.tar.xz':'31f43f9fb52d11ce421029444f7676dde583eba8a9c944cb08a0f0c9769473f0',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def put(directory, relative, data):
    parts=PurePosixPath(relative).parts
    if not parts or any(p in ('..','/') or ':' in p or '\\' in p for p in parts):
        raise ValueError('unsafe archive path')
    target=directory.joinpath(*parts)
    if not target.resolve().is_relative_to(directory.resolve()):
        raise ValueError('archive path escape')
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(data)


def main():
    for name,expected in ARCHIVES.items():
        if sha(INPUTS/name)!=expected:
            raise ValueError('archive hash mismatch: '+name)
    WORK.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(INPUTS/'sources/MaaFramework-v5.16.0.zip') as archive:
        for entry in archive.infolist():
            name=entry.filename.partition('/')[2]
            if name and not entry.is_dir():put(WORK/'src',name,archive.read(entry))
    with zipfile.ZipFile(INPUTS/'MaaFramework-sdk.zip') as archive:
        for entry in archive.infolist():
            if entry.filename.startswith(('include/','lib/')) and not entry.is_dir():
                put(WORK/'sdk',entry.filename,archive.read(entry))
    with tarfile.open(INPUTS/'MaaDeps-x64-windows.tar.xz') as archive:
        prefix='vcpkg/installed/maa-x64-windows/'
        for entry in archive:
            name=entry.name.removeprefix('./')
            if name.startswith(prefix):
                name=name[len(prefix):]
                if entry.isfile() and name.startswith(('include/','lib/','share/')):
                    put(WORK/'deps',name,archive.extractfile(entry).read())
    subprocess.run(['git','apply','--ignore-space-change','--check',str(RECIPE/'force-prepare.patch')],cwd=WORK/'src',check=True)
    subprocess.run(['git','apply','--ignore-space-change',str(RECIPE/'force-prepare.patch')],cwd=WORK/'src',check=True)
    # A nested Git checkout can skip paths outside its working subtree.
    source=(WORK/'src/source/MaaWin32ControlUnit/Input/AnchoredTouchInput.cpp').read_text(encoding='utf-8')
    if 'RAA_TOUCH_FORCE_PREPARE' not in source or 'Idle shutdown uses the same lock.' not in source:
        raise ValueError('input patch was not fully applied')
    shutil.copy2(RECIPE/'CMakeLists.txt' ,WORK/'CMakeLists.txt')
    subprocess.run(['cmake','-S',str(WORK),'-B',str(WORK/'build'),'-G','Visual Studio 17 2022','-A','x64'],check=True)
    subprocess.run(['cmake','--build',str(WORK/'build'),'--config','Release','--target','MaaWin32ControlUnit','--parallel','4'],check=True)
    installed=ROOT/'.venv/Lib/site-packages/maa/bin'
    if sha(installed/'MaaWin32ControlUnit.dll')!='17ac11c21094461097080e7c3c7934e897353cb6ef4e0907da822ba78828e5b8':
        raise ValueError('installed Maa input DLL differs from the reviewed v5.16.0')
    shutil.copytree(installed,OUTPUT/'bin',dirs_exist_ok=True)
    shutil.copy2(WORK/'build/win32/Release/MaaWin32ControlUnit.dll',OUTPUT/'bin/MaaWin32ControlUnit.dll')
    spec=dict(version='v5.16.0-raa-prepare2',upstream='MaaXYZ/MaaFramework@11ea6b57fdd50322a462a3d39d77f110a8326335',
              source_archives=ARCHIVES,patch_sha256=sha(RECIPE/'force-prepare.patch'),
              cmake_sha256=sha(RECIPE/'CMakeLists.txt'),
              module_source_sha256={p.relative_to(WORK/'src/source/MaaWin32ControlUnit').as_posix():sha(p)
                                    for p in sorted((WORK/'src/source/MaaWin32ControlUnit').rglob('*')) if p.is_file()},
              files={p.name:sha(p) for p in sorted((OUTPUT/'bin').iterdir()) if p.is_file()})
    (OUTPUT/'manifest.json').write_text(json.dumps(spec,indent=2),encoding='utf-8')
    print(json.dumps({'runtime':str(OUTPUT),'input_sha256':spec['files']['MaaWin32ControlUnit.dll']}))


if __name__=='__main__':main()
