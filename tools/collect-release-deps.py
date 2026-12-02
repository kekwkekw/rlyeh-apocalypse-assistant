"""Collect fixed upstream source and license inputs. Never execute downloads."""
import configparser
import hashlib
import json
from pathlib import Path
import tarfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'local/release-inputs'
CACHE.mkdir(parents=True, exist_ok=True)
SOURCES = CACHE / 'sources'
NOTICES = CACHE / 'notices'
SOURCES.mkdir(exist_ok=True)
NOTICES.mkdir(exist_ok=True)
records = []


def request(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent':'Rlyeh-release-preparation'}), timeout=90)


def download(repo, ref, destination):
    url = f'https://codeload.github.com/{repo}/zip/{ref}'
    path = SOURCES / destination
    if not path.exists():
        with request(url) as stream, path.open('wb') as out:
            while chunk := stream.read(1024*1024):
                out.write(chunk)
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise RuntimeError('invalid_source_archive:'+destination)
    records.append(dict(repository=repo,ref=ref,url=url,file=destination,
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    print(destination, flush=True)
    return path


def repository(repo, ref, label, recurse=True):
    path = download(repo, ref, label+'.zip')
    if not recurse:
        return
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if n.count('/')==1 and n.endswith('/.gitmodules')]
        if not names:
            return
        cfg = configparser.ConfigParser()
        cfg.read_string(archive.read(names[0]).decode())
    with request(f'https://api.github.com/repos/{repo}/git/trees/{ref}?recursive=1') as stream:
        tree = json.load(stream)
    commits = {a['path']:a['sha'] for a in tree['tree'] if a['type']=='commit'}
    for section in cfg.sections():
        subpath = cfg[section]['path']
        if subpath.startswith('test/'):
            continue
        url = cfg[section]['url'].removesuffix('.git')
        if not url.startswith('https://github.com/'):
            raise RuntimeError('unreviewed_submodule_url:'+url)
        subrepo = url.removeprefix('https://github.com/')
        revision = commits[subpath]
        # Retain exact source and gitmodules; indirect build dependencies stay
        # recorded in upstream recipes, rather than claiming a rebuilt binary.
        download(subrepo, revision, label+'--'+subpath.replace('/','_')+'.zip')


repository('MaaXYZ/MaaFramework','v5.16.0','MaaFramework-v5.16.0')
repository('MaaXYZ/MaaDeps','v3.0.2','MaaDeps-v3.0.2')
python_source=SOURCES/'Python-3.14.2.tar.xz'
python_url='https://www.python.org/ftp/python/3.14.2/Python-3.14.2.tar.xz'
if not python_source.exists():
    with request(python_url) as stream:python_source.write_bytes(stream.read())
records.append(dict(repository='CPython',ref='v3.14.2',url=python_url,file=python_source.name,
                    sha256=hashlib.sha256(python_source.read_bytes()).hexdigest()))
with tarfile.open(python_source) as archive:
    dest=NOTICES/'CPython/license.rst';dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_bytes(archive.extractfile('Python-3.14.2/Doc/license.rst').read())
for ref in ('openssl-3.0.18','tcl-core-8.6.15.0','tk-8.6.15.0','sqlite-3.50.4.0','zlib-ng-2.2.4'):
    path=download('python/cpython-source-deps',ref,'CPython-'+ref+'.zip')
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if name.count('/')==1 and any(word in Path(name).name.lower() for word in ('license','copying','copyright','notice')):
                dest=NOTICES/'CPython'/ref/Path(name).name
                dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(archive.read(name))
# PyPI's MaaAgentBinary 1.0.1 is a separate distribution from the framework submodule.
with request('https://api.github.com/repos/MaaXYZ/MaaAgentBinary/tags') as stream:
    tags = json.load(stream)
tag = next((t for t in tags if t['name'] in ('v1.0.1','1.0.1')), None)
if tag:
    repository('MaaXYZ/MaaAgentBinary',tag['commit']['sha'],'MaaAgentBinary-1.0.1')

# Preserve all copyright/license files shipped by upstream native dependency kit.
with tarfile.open(CACHE/'MaaDeps-x64-windows.tar.xz','r:xz') as archive:
    for member in archive:
        parts = Path(member.name).parts
        if not member.isfile() or 'share' not in parts:
            continue
        if member.name.lower().endswith(('/copyright','/license','/license.txt','/notice','/notice.txt')) or 'licenses' in parts:
            dest = NOTICES / 'MaaDeps' / Path(*parts[parts.index('share')+1:])
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(archive.extractfile(member).read())
with zipfile.ZipFile(CACHE/'MaaFramework-sdk.zip') as archive:
    for name in archive.namelist():
        if name.startswith('share/licenses/') and not name.endswith('/'):
            dest=NOTICES/'MaaFramework'/name.removeprefix('share/licenses/')
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(archive.read(name))

data = dict(status='upstream_archives_and_notices_collected_not_rebuilt',sources=records,
            limitations=[
                'Upstream source archives are pinned; matching the complete transitive binary build has not been reproduced.',
                'Submodule archives include their gitmodules; nested source locations and native dependencies are also documented in the upstream build recipes.',
                'Game UI templates are outside the software license; public redistribution is a separate unresolved rights question.'])
(CACHE/'DEPENDENCY_SOURCES.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('source_archives',len(records),'notices',len(list(NOTICES.rglob('*'))),flush=True)
