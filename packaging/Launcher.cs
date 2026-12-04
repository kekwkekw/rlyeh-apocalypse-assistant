// SPDX-License-Identifier: AGPL-3.0-only
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using System.Reflection;
[assembly: AssemblyTitle("Rlyeh Apocalypse Assistant")]
[assembly: AssemblyVersion("0.1.1.0")]
[assembly: AssemblyFileVersion("0.1.1.0")]
class Launcher {
    [STAThread]
    static int Main() {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        try {
            string python = Path.Combine(root, "runtime", "pythonw.exe");
            string script = Path.Combine(root, "packaging", "launch_gui.py");
            if (!File.Exists(python) || !File.Exists(script))
                throw new Exception("ZIP 전체를 새 폴더에 풀어 주세요. 실행 파일만 옮기면 실행할 수 없습니다.");
            var start = new ProcessStartInfo(python, "-I -B \"" + script + "\"");
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.WorkingDirectory = root;
            // Python and Maa must use this package, even on a developer's PC.
            foreach (string key in new [] {"PYTHONHOME", "PYTHONPATH", "MAAFW_BINARY_PATH", "TCL_LIBRARY", "TK_LIBRARY"})
                start.EnvironmentVariables.Remove(key);
            Process.Start(start);
            return 0;
        } catch (Exception ex) {
            MessageBox.Show(ex.Message, "Rlyeh 시작 실패", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
