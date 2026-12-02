"""Exercise the same hard-stop path as F8 without injecting a key into the game."""
import os
import subprocess
import sys
import time
from pathlib import Path
root = Path(__file__).resolve().parents[1]
import uuid
stop = root / 'local/gui' / (uuid.uuid4().hex+'.stop')
stop.parent.mkdir(parents=True,exist_ok=True)
if stop.exists():
    raise SystemExit('Existing STOP latch: leave it intact; clear it intentionally before testing.')
env = dict(os.environ, PYTHONPATH=str(root / 'src'), PYTHONIOENCODING='utf-8')
code = "import os; from pathlib import Path; from rlyeh_assistant.safety import StopGuard; import time; g=StopGuard(Path.cwd(),request_file=Path(os.environ['RAA_TEST_STOP'])); print('ready',flush=True); time.sleep(10)"
env['RAA_TEST_STOP']=str(stop)
child = subprocess.Popen([sys.executable,'-c',code],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
try:
    if child.stdout.readline().strip() != 'ready':
        raise RuntimeError('guard did not start')
    started=time.perf_counter()
    stop.write_text('stop verification\n',encoding='utf-8')
    child.wait(timeout=3)
    elapsed=(time.perf_counter()-started)*1000
    if child.returncode != 130:
        raise RuntimeError(f'unexpected exit {child.returncode}')
    print(f'PASS stop-file hard exit: {elapsed:.1f} ms, exit={child.returncode}; no game input')
finally:
    if child.poll() is None:
        child.kill()
        child.wait()
    if stop.exists():
        stop.unlink()
