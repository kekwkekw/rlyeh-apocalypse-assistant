# Maa Win32 touch compatibility build

Upstream: MaaXYZ/MaaFramework v5.16.0, commit
`11ea6b57fdd50322a462a3d39d77f110a8326335`.

`force-prepare.patch` is a modification of upstream LGPL-3.0 code, covered by
the included upstream LGPL license. RAA's original application remains
AGPL-3.0-only. This is a small Win32ControlUnit adaptation, not a game plugin
or an MAA application fork. No Assist_MuvLuv code is used.

With `RAA_TOUCH_FORCE_PREPARE=1`, a background target also takes Maa's existing
window preparation/borrowing path when the click point is not occluded.
It retains upstream activation suppression, alpha=1, temporary topmost,
hit-test, contact delivery, and ownership-aware restoration. The flag is set
only after the application checks its isolated runtime manifest and native
version. Without the flag the window preparation branch is unchanged.

Revision prepare2 also synchronizes touch worker idle shutdown with contact
startup, regardless of the flag. A new contact renews the activity timestamp
before window preparation or joins a retiring worker outside the mutex.
The 60-second idle threshold is unchanged. Failed input is never replayed
by this modification.

This can briefly fade an exposed game window on every input. It does not move
the physical mouse or request foreground activation. Mouse input on an
overlapping app can still interfere during the temporary borrowing interval.

Build on Windows x64 with VS 2022 C++ and CMake, from the project root:

```powershell
.\.venv\Scripts\python.exe tools/build-touch-runtime.py
```

Stop the GUI and its worker before rebuilding. The script verifies the pinned
archives already collected by `tools/collect-release-deps.py`, extracts into
ignored `local/touch-native-build`, applies this patch, and compiles only
MaaWin32ControlUnit. It imports the SDK's MaaUtils library and the matching
MaaDeps libraries. The resulting DLL and untouched installed runtime files
are copied to ignored `local/touch-runtime/bin`, with a hash manifest. No
installed `.venv` DLL, game file, localization file, or rc4 package is replaced.

Fast explicitly selects this runtime for AnchoredTouch before native loading.
Missing/mismatched runtime files cause a preflight error, not input fallback.
The legacy cursor input remains available without this module. Other raw
diagnostic tools keep their explicitly selected SDK and are not silently
redirected by this loader.

The v0.1.0 release includes the complete modified Win32ControlUnit source
under source/MaaWin32ControlUnit, this patch/build recipe, and the upstream
license. The separate third-party-source ZIP includes the full pinned upstream
source and submodules as well as this modification. SOURCE_MANIFEST.json maps
the source files to the build; manifest.json maps the loaded DLLs to hashes.
The frozen v0.1.0-rc4 package does not contain this modification.

In a portable package, the DLL is runtime/Lib/site-packages/maa/bin/
MaaWin32ControlUnit.dll and the loader manifest is native/maa-touch/manifest.json.
No development directory is required. To install a compatible rebuilt module,
stop the program, replace the DLL and regenerate the matching runtime manifest
with tools/build-touch-runtime.py. Update PACKAGE_MANIFEST.json for the offline
integrity check. There is no signing key or remote authorization requirement.
See docs/SOURCE_BUILD.md for the exact build inputs and replacement procedure.

Actual validation and limitations: [docs/VALIDATION.md](../../docs/VALIDATION.md).
