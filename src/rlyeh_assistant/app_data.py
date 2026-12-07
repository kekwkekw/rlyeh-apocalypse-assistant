"""Local app data and bounded diagnostics. Never prune fixtures or old evidence."""
import hashlib,json,os,time
from functools import lru_cache
from pathlib import Path

BUILD='2026.12.07-release.2'
DEFAULT_DIFFICULTY='highest'

@lru_cache(maxsize=16)
def data_home(root):
    root=Path(root).resolve()
    supplied=os.environ.get('RAA_DATA_DIR')
    choices=[Path(supplied)] if supplied else [root/'local',Path(os.environ.get('LOCALAPPDATA',Path.home()))/'RlyehApocalypseAssistant'/hashlib.sha256(str(root).encode()).hexdigest()[:12]]
    for path in choices:
        try:
            path.mkdir(parents=True,exist_ok=True)
            probe=path/f'.write-probe-{os.getpid()}'
            probe.write_text('');probe.unlink()
            return path
        except OSError:continue
    raise RuntimeError('user_data_unwritable')

def diagnostic_home(root):
    return data_home(root)/'runtime'

def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+f'.{os.getpid()}.tmp')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    temp.replace(path)

def load_settings(root):
    try:
        value=json.loads((data_home(root)/'settings.json').read_text(encoding='utf-8'))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):return {}

def save_settings(root,value):
    try:atomic_json(data_home(root)/'settings.json',value);return True
    except OSError:return False

def prune_diagnostics(root,max_bytes=200*1024*1024,max_age=30*86400):
    """Only the new runtime namespace and raa-* sessions; recent files are spared."""
    home=data_home(root).resolve();now=time.time();files=[];removed=0
    try:
        candidates=list((home/'runtime').rglob('*'))+list((home/'gui').glob('raa-*'))
        for p in candidates:
            try:
                if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(home):continue
                st=p.stat();files.append((st.st_mtime,st.st_size,p))
            except OSError:continue
        total=sum(size for _,size,_ in files)
        for stamp,size,path in sorted(files):
            if now-stamp<86400:continue
            if now-stamp>max_age or total>max_bytes:
                try:path.unlink();total-=size;removed+=1
                except OSError:pass
    except OSError:pass
    return removed

def completion_count(value):
    """None represents an explicitly selected unlimited batch; zero is invalid."""
    if str(value).strip().lower() in ('무제한', 'unlimited'):
        return None
    try:
        return positive_count(value)
    except ValueError:
        raise ValueError('완료할 횟수는 1 이상의 정수 또는 무제한을 선택하세요.') from None


def progress_text(completed, requested):
    return (f'완료 {completed}회 · 무제한' if requested is None
            else f'완료 {completed}/{requested}회')


def positive_count(value):
    try:result=int(value)
    except (ValueError,TypeError):raise ValueError('완료할 횟수는 1 이상의 정수로 입력하세요.') from None
    if result<1:raise ValueError('완료할 횟수는 1 이상의 정수로 입력하세요.')
    return result
