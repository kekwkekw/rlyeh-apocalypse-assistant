"""Visible errors for a windowless portable launcher; never starts a run."""
from pathlib import Path
import runpy
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
directory = ROOT / 'local'
try:
    sys.path.insert(0,str(ROOT/'src'))
    from rlyeh_assistant.app_data import data_home
    directory = data_home(ROOT)
    try:
        directory.mkdir(exist_ok=True)
        log_stream = (directory / 'launcher.log').open('a', encoding='utf-8', buffering=1)
    except OSError:
        import os
        log_stream = open(os.devnull,'w')
    with log_stream as log:
        sys.stdout = sys.stderr = log
        runpy.run_path(str(ROOT / 'gui.py'), run_name='__main__')
except Exception:
    error = traceback.format_exc()
    try:
        (directory / 'launcher-error.txt').write_text(error, encoding='utf-8')
    except OSError:
        pass
    import ctypes
    ctypes.windll.user32.MessageBoxW(None,
        '프로그램을 시작하지 못했습니다. ZIP 전체가 풀렸는지 확인하세요.\n' +
        str(directory / 'launcher-error.txt') + '를 확인하세요.\n\n' + error[-1500:],
        'Rlyeh 시작 실패', 0x10)
    raise SystemExit(1)
