"""Allowlisted portable release. Build into a new directory, never a game folder."""
import argparse
import hashlib
import html
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = '0.2.0'
PACKAGES = ('maa','MaaAgentBinary','numpy','numpy.libs','cv2','strenum')
DISTRIBUTIONS = {'maafw':'5.16.0','MaaAgentBinary':'1.0.1','numpy':'2.5.4',
                 'opencv-python':'5.0.0.93','StrEnum':'0.5.0'}
DOCS = ('USER_GUIDE.md','LICENSE_NOTICE.md','SOURCE_BUILD.md','VALIDATION.md','RELEASE_V0_1_0.md','RELEASE_V0_1_1.md','RELEASE_V0_1_2.md','RELEASE_V0_1_3.md','RELEASE_V0_1_4.md','EXECUTION_KO.md','RELEASE_V0_2_0.md','GUI_DESIGN.md','gui-preview.html')


def sha(path):
    return hashlib.file_digest(path.open('rb'),'sha256').hexdigest()


def copy_file(src, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(src,dest)


def copy_tree(src,dest,skip=()):
    shutil.copytree(src,dest,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo',*skip))


def html_document(source):
    sys.path.insert(0,str(ROOT/'src'))
    from rlyeh_assistant.help_view import render_document
    return render_document(source,base='docs/')


def fixture_names():
    names=set()
    def walk(value):
        if isinstance(value,str) and value.endswith('.png'):names.add(value)
        elif isinstance(value,dict):
            for key,v in value.items():
                if key not in ('source','sources','digit_sources','ticket_sources'):walk(v)
        elif isinstance(value,list):
            for v in value:walk(v)
    for name in ('profile.json','preflight.json','strategy.json'):
        walk(json.loads((ROOT/'resources'/name).read_text()))
    names.update(('starter-attack.png','selected-left.png','selected-right.png','event-rest-formation.png'))
    names.update(p.name for p in (ROOT/'fixtures-private/image').glob('event-coin*.png'))
    if any(Path(n).name!=n for n in names):raise RuntimeError('nonlocal_fixture_name')
    return sorted(names)


def archive(directory,destination):
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in sorted(directory.rglob('*')):
            if path.is_file():z.write(path,Path(directory.name)/path.relative_to(directory))


def copy_runtime_json(destination):
    for n in ('profile.json','preflight.json','strategy.json'):
        data=json.loads((ROOT/'resources'/n).read_text())
        # Provenance includes original account ticket counts and capture names.
        # They are not read by the runner; do not distribute personal QA history.
        data.pop('ticket_sources',None)
        data.get('event_layout',{}).pop('source',None)
        target=destination/'fixtures-private'/n
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--candidate',help='Optional rcN suffix; omit for the stable release')
    args=parser.parse_args()
    if args.candidate and not re.fullmatch(r'rc[1-9][0-9]*',args.candidate):parser.error('candidate must be rcN')
    release_id='v'+VERSION+('-'+args.candidate if args.candidate else '')
    output=ROOT/'dist'/release_id
    output.mkdir(parents=True,exist_ok=False)
    name='rlyeh-apocalypse-assistant-'+release_id
    package=output/(name+'-windows-x64')
    package.mkdir()
    if sys.version_info[:3]!=(3,14,2) or sys.maxsize<=2**32:raise RuntimeError('use_frozen_python_3.14.2_x64')
    base=Path(sys.base_prefix)
    site=ROOT/'.venv/Lib/site-packages'
    for package_name,version in DISTRIBUTIONS.items():
        if metadata.version(package_name).lstrip('v')!=version:raise RuntimeError('dependency_version_drift:'+package_name)

    own=['gui.py','fast.py','poc.py','pyproject.toml','requirements.lock.txt','LICENSE','NOTICE','THIRD_PARTY.md','ASSET_NOTICE.md','README.md','Launch-Assistant.cmd']
    for name_ in own:copy_file(ROOT/name_,package/name_)
    copy_tree(ROOT/'src',package/'src')
    copy_tree(ROOT/'packaging',package/'packaging')
    copy_tree(ROOT/'native',package/'native')
    # Include the entire modified input module, not just a binary or diff.
    native_source=ROOT/'local/touch-native-build/src/source/MaaWin32ControlUnit'
    copy_tree(native_source,package/'native/maa-touch/source/MaaWin32ControlUnit')
    sys.path.insert(0,str(ROOT/'src'))
    from rlyeh_assistant.touch_runtime import validate_manifest
    touch=validate_manifest(ROOT/'local/touch-runtime')
    if touch.get('module_source_sha256')!={p.relative_to(native_source).as_posix():sha(p) for p in sorted(native_source.rglob('*')) if p.is_file()}:
        raise RuntimeError('touch_compiled_source_drift:rebuild_required')
    if sha(ROOT/'native/maa-touch/force-prepare.patch')!=touch['patch_sha256'] or sha(ROOT/'native/maa-touch/CMakeLists.txt')!=touch['cmake_sha256']:
        raise RuntimeError('touch_build_recipe_drift')
    copy_file(ROOT/'local/touch-runtime/manifest.json',package/'native/maa-touch/manifest.json')
    (package/'native/maa-touch/SOURCE_MANIFEST.json').write_text(json.dumps({
        'upstream':touch['upstream'],'version':touch['version'],
        'input_dll_sha256':touch['files']['MaaWin32ControlUnit.dll'],
        'files':{p.relative_to(native_source).as_posix():sha(p) for p in sorted(native_source.rglob('*')) if p.is_file()}
    },indent=2),encoding='utf-8')
    for doc in DOCS:copy_file(ROOT/'docs'/doc,package/'docs'/doc)
    for doc in ('USER_GUIDE','LICENSE_NOTICE'):
        (package/(doc+'.html')).write_text(html_document((ROOT/'docs'/(doc+'.md')).read_text(encoding='utf-8')),encoding='utf-8')
    (package/'START_HERE.txt').write_text(f'Rlyeh Apocalypse Assistant {release_id}\n\n'
        '1. 압축을 풀기 전 ZIP 파일 우클릭 -> 속성 -> 일반 -> 차단 해제(보일 경우) 적용을 권장합니다.\n'
        '2. ZIP 전체를 쓰기 가능한 새 폴더에 풉니다. USER_GUIDE.html을 읽습니다.\n'
        '3. RlyehApocalypseAssistant.exe를 실행합니다. SmartScreen 경고 시 추가 정보 -> 실행.\n'
        '   실행만으로 게임을 시작하지 않습니다. DLL 로드 오류가 나면 Microsoft Visual C++ 재배포 가능 패키지(x64)를 설치하세요.\n'
        'Python 별도 설치 불필요 / 한국어 UI ON / Start·재개가 창 자동 준비 / 배율 고정 없음.\n'
        'GUI 제목에서 버전과 빌드를 확인하세요. 이전 ZIP은 자동 갱신되지 않습니다.\n'
        '가챠·유료 재화 금지. F6 일시정지/재개, Stop·F8 중단.\n'
        '기본 터치는 게임을 배경에 두고 다른 창에서 마우스를 사용할 수 있습니다.\n'
        '입력 순간 게임이 잠깐 투명해지며, 겹친 창의 동시 클릭 간섭은 남습니다.\n'
        '라이선스: LICENSE_NOTICE.html. 게임 이미지 권리: ASSET_NOTICE.md.\n',encoding='utf-8-sig')
    copy_runtime_json(package)
    for n in fixture_names():copy_file(ROOT/'fixtures-private/image'/n,package/'fixtures-private/image'/n)

    runtime=package/'runtime'
    for n in ('python.exe','pythonw.exe','python3.dll','python314.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt'):
        copy_file(base/n,runtime/n)
    copy_tree(base/'DLLs',runtime/'DLLs')
    copy_tree(base/'Lib',runtime/'Lib',('site-packages','test','tests','idlelib','turtledemo','ensurepip'))
    copy_tree(base/'tcl',runtime/'tcl')
    (runtime/'python314._pth').write_text('.\nLib\nDLLs\nLib/site-packages\nimport site\n',encoding='ascii')
    for n in PACKAGES:copy_tree(site/n,runtime/'Lib/site-packages'/n)
    # Only this newly built package gets the modified DLL. Installed Maa/rc4 stay intact.
    for name_,digest in touch['files'].items():
        src=ROOT/'local/touch-runtime/bin'/name_
        dst=runtime/'Lib/site-packages/maa/bin'/name_
        if name_=='MaaWin32ControlUnit.dll':copy_file(src,dst)
        elif not dst.is_file() or sha(dst)!=digest:raise RuntimeError('touch_dependency_drift:'+name_)
    for dist in DISTRIBUTIONS:
        info=Path(metadata.distribution(dist)._path)
        if not info.is_relative_to(site):raise RuntimeError('outside_build_venv:'+str(info))
        copy_tree(info,runtime/'Lib/site-packages'/info.name)

    inputs=ROOT/'local/release-inputs'
    copy_tree(inputs/'notices',package/'licenses')
    copy_file(inputs/'GPL-3.0.txt',package/'licenses/GPL-3.0.txt')
    copy_file(inputs/'DEPENDENCY_SOURCES.json',package/'DEPENDENCY_SOURCES.json')
    if (inputs/'MAA_BINARY_PROVENANCE.json').exists():
        provenance=json.loads((inputs/'MAA_BINARY_PROVENANCE.json').read_text())
        for row in provenance:
            row['packaged_sha256']=sha(runtime/'Lib/site-packages/maa/bin'/row['name'])
            if row['name']=='MaaWin32ControlUnit.dll':
                row.update(sdk_matches=False,modification=touch['version'],
                           source='native/maa-touch/source/MaaWin32ControlUnit',
                           license='native/maa-touch/LICENSE.md')
        (package/'MAA_BINARY_PROVENANCE.json').write_text(json.dumps(provenance,indent=2)+'\n',encoding='utf-8')
    for info in (runtime/'Lib/site-packages').glob('*.dist-info'):
        for p in info.rglob('*'):
            if p.is_file() and any(w in p.name.lower() for w in ('license','copying','notice')):
                copy_file(p,package/'licenses/Python-packages'/info.name/p.relative_to(info))
    copy_file(base/'LICENSE.txt',package/'licenses/Python-3.14.2.txt')
    for p in (runtime/'tcl').rglob('*'):
        if p.is_file() and any(w in p.name.lower() for w in ('license','copying','notice')):
            copy_file(p,package/'licenses/TclTk'/p.relative_to(runtime/'tcl'))

    compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([str(compiler),'/nologo','/target:winexe','/platform:x64','/reference:System.Windows.Forms.dll',
                    '/out:'+str(package/'RlyehApocalypseAssistant.exe'),str(ROOT/'packaging/Launcher.cs')],check=True)
    copy_file(ROOT/'tools/verify-package.py',package/'tools/verify-package.py')
    copy_file(ROOT/'tools/verify-gui-evidence.py',package/'tools/verify-gui-evidence.py')
    manifest={'version':VERSION,'candidate':args.candidate,'status':'CANDIDATE' if args.candidate else 'RELEASE','build':__import__('rlyeh_assistant.app_data',fromlist=['BUILD']).BUILD,
              'python':'3.14.2','dependencies':DISTRIBUTIONS,'fixture_count':len(fixture_names()),
              'source_commit':subprocess.check_output(['git','--work-tree='+str(ROOT),'rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
              'files':{p.relative_to(package).as_posix():sha(p) for p in sorted(package.rglob('*')) if p.is_file()}}
    (package/'PACKAGE_MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    # Pure packaging check. It never discovers a game HWND or sends input.
    subprocess.run([str(runtime/'python.exe'),'-I','-B',str(package/'tools/verify-package.py')],check=True)
    archive(package,output/(package.name+'.zip'))

    source=output/(name+'-source');source.mkdir()
    for n in own:copy_file(ROOT/n,source/n)
    for n in ('src','packaging','tests','tools','resources'):copy_tree(ROOT/n,source/n)
    copy_tree(package/'native',source/'native')
    copy_file(ROOT/'.gitignore',source/'.gitignore')
    copy_file(ROOT/'.gitattributes',source/'.gitattributes')
    for doc in DOCS:copy_file(ROOT/'docs'/doc,source/'docs'/doc)
    copy_file(ROOT/'README.md',source/'README.md')
    copy_runtime_json(source)
    archive(source,output/(source.name+'.zip'))
    sources=output/(name+'-third-party-source')
    copy_tree(inputs/'sources',sources)
    copy_file(inputs/'DEPENDENCY_SOURCES.json',sources/'DEPENDENCY_SOURCES.json')
    copy_file(ROOT/'THIRD_PARTY.md',sources/'THIRD_PARTY.md')
    copy_tree(package/'native/maa-touch',sources/'maa-touch-modification')
    copy_file(ROOT/'tools/build-touch-runtime.py',sources/'maa-touch-modification/build-touch-runtime.py')
    copy_file(ROOT/'docs/SOURCE_BUILD.md',sources/'maa-touch-modification/SOURCE_BUILD.md')
    archive(sources,output/(sources.name+'.zip'))
    sums=''.join(sha(p)+'  '+p.name+'\n' for p in sorted(output.glob('*.zip')))
    (output/'SHA256SUMS.txt').write_text(sums,encoding='ascii')
    print(json.dumps({'output':str(output),'fixtures':manifest['fixture_count'],'files':len(manifest['files'])},ensure_ascii=False))


if __name__=='__main__':main()
