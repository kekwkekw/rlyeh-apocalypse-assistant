import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from rlyeh_assistant.touch_runtime import VERSION, validate_manifest, runtime_paths


class RuntimeManifestTests(unittest.TestCase):
    def test_package_never_falls_back_to_development_runtime(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            self.assertEqual(runtime_paths(root),(root/'local/touch-runtime',root/'local/touch-runtime/bin'))
            (root/'PACKAGE_MANIFEST.json').write_text('{}')
            directory,binary=runtime_paths(root)
            self.assertEqual(directory,root/'native/maa-touch')
            self.assertEqual(binary,root/'runtime/Lib/site-packages/maa/bin')
            with self.assertRaisesRegex(RuntimeError,'touch_runtime_invalid:'):
                validate_manifest(directory,binary)

    def test_modified_or_missing_dll_refused_before_native_load(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); (root/'bin').mkdir()
            names=('MaaFramework.dll','MaaToolkit.dll','MaaUtils.dll','MaaWin32ControlUnit.dll')
            for name in names: (root/'bin'/name).write_bytes(b'reviewed')
            spec=dict(version=VERSION,files={n:hashlib.sha256(b'reviewed').hexdigest() for n in names})
            (root/'manifest.json').write_text(json.dumps(spec))
            self.assertEqual(validate_manifest(root)['version'], VERSION)
            (root/'bin'/names[-1]).write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError,'touch_runtime_invalid:hash:'):
                validate_manifest(root)
            (root/'bin'/names[-1]).unlink()
            with self.assertRaisesRegex(RuntimeError,'touch_runtime_invalid:'):
                validate_manifest(root)

    def test_missing_runtime_does_not_fall_back_to_stock(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(RuntimeError,'touch_runtime_invalid:'):
                validate_manifest(temp)
