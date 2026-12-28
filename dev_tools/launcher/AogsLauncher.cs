using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace AogsLauncher
{
    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            string rootDir = AppDomain.CurrentDomain.BaseDirectory;
            string targetExe = Path.Combine(rootDir, "desktop", "Alasio.exe");

            if (!File.Exists(targetExe))
            {
                MessageBox.Show(
                    "Desktop UI runtime was not found:\n" + targetExe + "\n\n" +
                    "Build it from the Aogs directory with:\n" +
                    ".\\.venv\\Scripts\\python.exe -m dev_tools.build_desktop",
                    "Aogs Desktop",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }

            StringBuilder argBuilder = new StringBuilder();
            for (int i = 0; i < args.Length; i++)
            {
                if (i > 0)
                {
                    argBuilder.Append(' ');
                }
                argBuilder.Append(QuoteArg(args[i]));
            }

            ProcessStartInfo startInfo = new ProcessStartInfo
            {
                FileName = targetExe,
                Arguments = argBuilder.ToString(),
                WorkingDirectory = rootDir,
                UseShellExecute = false
            };

            try
            {
                Process.Start(startInfo);
                return 0;
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Failed to start Aogs Desktop:\n" + ex.Message,
                    "Aogs Desktop",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }
        }

        private static string QuoteArg(string arg)
        {
            if (arg.Length > 0 && arg.IndexOfAny(new[] { ' ', '\t', '\n', '\v', '"' }) == -1)
            {
                return arg;
            }

            StringBuilder sb = new StringBuilder();
            sb.Append('"');
            int backslashes = 0;
            for (int i = 0; i < arg.Length; i++)
            {
                char ch = arg[i];
                if (ch == '\\')
                {
                    backslashes++;
                }
                else if (ch == '"')
                {
                    sb.Append('\\', backslashes * 2 + 1);
                    sb.Append('"');
                    backslashes = 0;
                }
                else
                {
                    if (backslashes > 0)
                    {
                        sb.Append('\\', backslashes);
                        backslashes = 0;
                    }
                    sb.Append(ch);
                }
            }
            if (backslashes > 0)
            {
                sb.Append('\\', backslashes * 2);
            }
            sb.Append('"');
            return sb.ToString();
        }
    }
}
