"""Load the isolated, verified Maa window-input compatibility build for Fast.

The installed Maa package and released ZIPs are never overwritten. This runs
before Toolkit/Tasker can load a native DLL. There is no stock-input fallback.
"""
import ctypes
import hashlib
import json
import os
from pathlib import Path

VERSION = 'v5.16.0-raa-prepare2'
_loaded = None
_dll = None


def runtime_paths(root):
    root = Path(root).resolve()
    if (root/'PACKAGE_MANIFEST.json').is_file():
        return root/'native/maa-touch', root/'runtime/Lib/site-packages/maa/bin'
    directory = root/'local/touch-runtime'
    return directory, directory/'bin'


def validate_manifest(directory, binary=None, *, strict=True):
    directory = Path(directory).resolve()
    binary = Path(binary).resolve() if binary is not None else directory/'bin'
    manifest = directory / 'manifest.json'
    try:
        spec = json.loads(manifest.read_text(encoding='utf-8'))
        if spec['version'] != VERSION:
            raise ValueError('version')
        files = spec['files']
        if not {'MaaFramework.dll','MaaToolkit.dll','MaaUtils.dll','MaaWin32ControlUnit.dll'} <= files.keys():
            raise ValueError('required_files')
        for name, expected in files.items():
            if Path(name).name != name or '/' in name or '\\' in name:
                raise ValueError('path')
            if not (binary/name).is_file():
                raise ValueError('missing:'+name)
            actual = hashlib.sha256((binary/name).read_bytes()).hexdigest() if strict else expected
            if actual != expected:
                raise ValueError('hash:'+name)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError('touch_runtime_invalid:'+str(exc)) from exc
    return spec


def configure(root):
    global _loaded, _dll
    directory, binary = runtime_paths(root)
    spec = validate_manifest(directory, binary, strict=False)
    from maa.library import Library
    if _loaded is not None:
        if _loaded['directory'] != str(directory):
            raise RuntimeError('touch_runtime_already_loaded')
        return dict(_loaded)
    if Library._framework is not None or Library._toolkit is not None:
        raise RuntimeError('touch_runtime_loaded_too_late')
    with os.add_dll_directory(str(binary)):
        _dll = ctypes.CDLL(str(binary/'MaaWin32ControlUnit.dll'))
        _dll.MaaWin32ControlUnitGetVersion.restype = ctypes.c_char_p
        if _dll.MaaWin32ControlUnitGetVersion().decode() != VERSION:
            raise RuntimeError('touch_runtime_native_version_mismatch')
    Library.open(binary)
    os.environ['RAA_TOUCH_FORCE_PREPARE'] = '1'
    _loaded = dict(version=VERSION, directory=str(directory), force_prepare=True,
                   input_sha256=spec['files']['MaaWin32ControlUnit.dll'],
                   manifest_sha256=hashlib.sha256((directory/'manifest.json').read_bytes()).hexdigest())
    return dict(_loaded)
