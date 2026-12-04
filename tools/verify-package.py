"""Offline package check: no game enumeration, capture, controller, or input."""
from pathlib import Path
import hashlib
import importlib.metadata
import json
import os
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
checks={}


def require(name,condition):
    checks[name]=bool(condition)
    if not condition:raise RuntimeError(name)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    require('bundled_interpreter',Path(sys.executable).resolve()==(ROOT/'runtime/python.exe').resolve())
    require('isolated_python',bool(sys.flags.isolated))
    require('all_search_paths_inside_package',all(Path(p).resolve().is_relative_to(ROOT) for p in sys.path if p))
    manifest=json.loads((ROOT/'PACKAGE_MANIFEST.json').read_text(encoding='utf-8'))
    bad=[]
    for name,expected in manifest['files'].items():
        p=ROOT/name
        if not p.is_file() or hashlib.file_digest(p.open('rb'),'sha256').hexdigest()!=expected:bad.append(name)
    require('all_file_hashes_match',not bad)
    require('no_shipped_user_state',not (ROOT/'local/fast-pending.json').exists() and not (ROOT/'local/STOP').exists())
    for dist,version in manifest['dependencies'].items():
        require('version_'+dist,importlib.metadata.version(dist).lstrip('v')==version)
    import cv2
    import numpy
    import maa
    from rlyeh_assistant.touch_runtime import configure
    touch=configure(ROOT)
    require('modified_touch_runtime',touch['version']=='v5.16.0-raa-prepare1' and touch['force_prepare'])
    require('touch_manifest_inside_package',Path(touch['directory'])==ROOT/'native/maa-touch')
    from maa.library import Library
    from maa.tasker import Tasker
    log_dir=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    Tasker.set_log_dir(Path(log_dir.name))
    require('maa_version',Library.version()=='v5.16.0')
    require('maa_binary_inside_package',Library.framework_libpath.resolve().is_relative_to(ROOT))
    from rlyeh_assistant.events import EventLayout
    from rlyeh_assistant.preflight import ScreenChecks
    from rlyeh_assistant.strategy import Strategy
    from rlyeh_assistant.image_io import read_image,write_image
    spec=json.loads((ROOT/'fixtures-private/profile.json').read_text())
    ScreenChecks(ROOT);Strategy(ROOT);EventLayout(ROOT,spec['event_layout'])
    for state in spec['states'].values():
        for a in state['anchors']:
            img=read_image(ROOT/'fixtures-private/image'/a['template'])
            require('image_'+a['template'],img is not None and img.shape[:2]==(a['box'][3],a['box'][2]))
    from maa.resource import Resource
    resource=Resource();resource.use_cpu()
    job=resource.post_bundle(ROOT/'fixtures-private');job.wait()
    require('maa_resource_load',job.succeeded)
    # Verify native template loading too: resource loading alone may defer PNG I/O.
    from maa.controller import CustomController
    from maa.pipeline import JTemplateMatch,JRecognitionType
    class MemoryOnlyController(CustomController):
        def connect(self):return True
        def request_uuid(self):return 'offline-package-check'
        def screencap(self):raise RuntimeError('offline_capture_forbidden')
        def click(self,*args):raise RuntimeError('offline_input_forbidden')
        def start_app(self,*args):return False
        def stop_app(self,*args):return False
    controller=MemoryOnlyController();controller.post_connection().wait()
    tasker=Tasker();require('memory_controller_bind',tasker.bind(resource,controller))
    a=spec['states']['ThemeTop']['anchors'][0]
    x,y,w,h=a['box'];canvas=numpy.zeros((670,1281,3),numpy.uint8)
    canvas[y:y+h,x:x+w]=read_image(ROOT/'fixtures-private/image'/a['template'])
    reco=tasker.post_recognition(JRecognitionType.TemplateMatch,
        JTemplateMatch(template=[a['template']],roi=tuple(a['box']),threshold=[.94]),canvas)
    reco.wait();detail=reco.get()
    require('native_template_recognition',bool(detail and detail.nodes and detail.nodes[-1].recognition.hit))
    with tempfile.TemporaryDirectory() as image_tmp:
        sample=ROOT/'fixtures-private/image/route-normal.png'
        destination=Path(image_tmp)/'한글 캡처.png'
        original=read_image(sample)
        require('unicode_screenshot_roundtrip',write_image(destination,original) and numpy.array_equal(original,read_image(destination)))
    # Exercise the actual worker command assembly with a replaced Popen; never
    # launch fast.py, which would inspect a running game even in preflight mode.
    from unittest.mock import patch
    from rlyeh_assistant.gui_process import Worker
    captured={}
    class FakeProcess:
        pid=0
        def __init__(self,args,**kwargs):captured['args']=args
        def poll(self):return 0
    with tempfile.TemporaryDirectory() as tmp:
        # Keep all worker logs outside this clean extraction.
        worker=Worker(ROOT)
        with patch('rlyeh_assistant.gui_process.subprocess.Popen',FakeProcess), \
             patch('rlyeh_assistant.gui_process.threading.Thread'):
            worker._record=lambda row:None
            # Worker owns local/gui but no game process or input is created.
            worker.start(2,difficulty='normal',blessing='middle',event_position='top')
    args=captured['args']
    require('worker_bundled_python',Path(args[0])==ROOT/'runtime/python.exe')
    require('worker_exact_two',args[args.index('--runs')+1]=='2')
    require('worker_current_options',args[args.index('--event-position')+1]=='top' and '--execute' in args)
    require('no_worker_spawned',isinstance(worker.process,FakeProcess))
    with patch('rlyeh_assistant.gui_process.subprocess.Popen',FakeProcess), \
         patch('rlyeh_assistant.gui_process.threading.Thread'):
        worker.start(2,resume=True,use_skip_tickets=False,shop_wait=30,input_method='AnchoredTouch')
    args=captured['args']
    require('worker_resume_skip_off_shop_wait', '--resume' in args and '--start' not in args and
            '--no-skip-tickets' in args and args[args.index('--shop-wait')+1]=='30' and
            args[args.index('--input-method')+1]=='AnchoredTouch')
    with patch('rlyeh_assistant.gui_process.subprocess.Popen',FakeProcess), \
         patch('rlyeh_assistant.gui_process.threading.Thread'):
        worker.start(None)
    args=captured['args']
    require('worker_unlimited_default_highest',args[args.index('--runs')+1]=='unlimited' and
            args[args.index('--difficulty')+1]=='highest')
    # Import the shipped GUI and theme without creating a worker or sending input.
    from importlib import util
    gui_spec=util.spec_from_file_location('raa_packaged_gui',ROOT/'gui.py')
    gui_module=util.module_from_spec(gui_spec);gui_spec.loader.exec_module(gui_module)
    require('gui_theme_import',callable(gui_module.build_interface))
    require('gui_build_matches_manifest',gui_module.BUILD==manifest['build'])
    import tkinter as tk
    window=tk.Tk();window.withdraw();window.update_idletasks();window.destroy()
    require('tk_available',True)
    # No account files or pending state are allowed in the original manifest.
    require('payload_allowlist',all(not p.startswith(('local/','.venv/','.git/','BepInEx/')) and
            not p.endswith(('.log','.db')) and
            (not p.endswith('manifest.json') or p=='native/maa-touch/manifest.json') and
            (not p.endswith('.cfg') or p=='runtime/Lib/site-packages/numpy/f2py/setup.cfg')
            for p in manifest['files']))
    native_manifest=json.loads((ROOT/'native/maa-touch/manifest.json').read_text())
    source_root=ROOT/'native/maa-touch/source/MaaWin32ControlUnit'
    require('modified_source_matches_build',all(hashlib.file_digest((source_root/n).open('rb'),'sha256').hexdigest()==h
        for n,h in native_manifest['module_source_sha256'].items()))
    require('modified_source_license_and_recipe',all((ROOT/n).is_file() for n in (
        'native/maa-touch/LICENSE.md','native/maa-touch/force-prepare.patch','native/maa-touch/CMakeLists.txt')))
    print(json.dumps({'passed':True,'check_count':len(checks),'root':str(ROOT),'game_input':0,
                      'game_window_enumeration':0,'failed_checks':[k for k,v in checks.items() if not v]},ensure_ascii=False))


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(json.dumps({'passed':False,'error':str(exc),'checks':checks},ensure_ascii=False))
        raise
