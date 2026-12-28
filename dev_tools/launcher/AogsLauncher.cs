using System;
using System.Collections.Generic;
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
            bool noUpdate = false;
            bool updateOnly = false;
            List<string> forwardArgs = new List<string>();

            for (int i = 0; i < args.Length; i++)
            {
                string arg = args[i];
                if (string.Equals(arg, "--no-update", StringComparison.OrdinalIgnoreCase))
                {
                    noUpdate = true;
                }
                else if (string.Equals(arg, "--update-only", StringComparison.OrdinalIgnoreCase))
                {
                    updateOnly = true;
                }
                else
                {
                    forwardArgs.Add(arg);
                }
            }

            string pythonRaw;
            bool autoUpdate;
            ReadDeploySettings(rootDir, out pythonRaw, out autoUpdate);

            string installerScript = Path.Combine(rootDir, "deploy", "installer.py");
            bool missingCore = !File.Exists(Path.Combine(rootDir, "gui.py"))
                || !Directory.Exists(Path.Combine(rootDir, "module"));

            bool shouldRunUpdater = File.Exists(installerScript)
                && !noUpdate
                && (missingCore || autoUpdate || updateOnly);

            if (shouldRunUpdater)
            {
                string pythonExe = ResolvePythonExecutable(rootDir, pythonRaw);
                if (pythonExe == null)
                {
                    MessageBox.Show(
                        "Python runtime was not found for Aogs updater.\n\n" +
                        "Checked:\n" +
                        "  - " + Path.Combine(rootDir, "toolkit", "python.exe") + "\n" +
                        "  - " + Path.Combine(rootDir, ".venv", "Scripts", "python.exe"),
                        "Aogs Updater",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                    return 1;
                }

                List<string> updaterArgs = new List<string> { "-m", "deploy.installer", "--from-launcher" };
                if (missingCore)
                {
                    updaterArgs.Add("--bootstrap");
                }

                int exitCode = RunUpdater(pythonExe, updaterArgs, rootDir);
                if (exitCode != 0)
                {
                    return exitCode;
                }

                if (updateOnly)
                {
                    return 0;
                }
            }
            else if (updateOnly)
            {
                return 0;
            }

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

            ProcessStartInfo startInfo = new ProcessStartInfo
            {
                FileName = targetExe,
                Arguments = JoinArgs(forwardArgs),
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

        private static int RunUpdater(string pythonExe, List<string> args, string rootDir)
        {
            ProcessStartInfo startInfo = new ProcessStartInfo
            {
                FileName = pythonExe,
                Arguments = JoinArgs(args),
                WorkingDirectory = rootDir,
                UseShellExecute = false,
                CreateNoWindow = false
            };
            startInfo.EnvironmentVariables["PYTHONUTF8"] = "1";

            try
            {
                using (Process process = Process.Start(startInfo))
                {
                    if (process == null)
                    {
                        return 1;
                    }
                    process.WaitForExit();
                    return process.ExitCode;
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Failed to run Aogs Updater:\n" + ex.Message,
                    "Aogs Updater",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }
        }

        private static void ReadDeploySettings(string rootDir, out string pythonRaw, out bool autoUpdate)
        {
            pythonRaw = null;
            autoUpdate = true;

            string deployPath = Path.Combine(rootDir, "config", "deploy.yaml");
            string templatePath = Path.Combine(rootDir, "config", "deploy.template.yaml");
            string configPath = File.Exists(deployPath) ? deployPath : (File.Exists(templatePath) ? templatePath : null);
            if (configPath == null)
            {
                return;
            }

            string section = null;
            string[] lines;
            try
            {
                lines = File.ReadAllLines(configPath, Encoding.UTF8);
            }
            catch
            {
                return;
            }

            for (int i = 0; i < lines.Length; i++)
            {
                string raw = lines[i];
                string trimmed = raw.Trim();
                if (trimmed.Length == 0 || trimmed.StartsWith("#"))
                {
                    continue;
                }

                int indent = 0;
                while (indent < raw.Length && raw[indent] == ' ')
                {
                    indent++;
                }

                int colon = trimmed.IndexOf(':');
                if (colon <= 0)
                {
                    continue;
                }

                string key = trimmed.Substring(0, colon).Trim();
                string value = StripInlineComment(trimmed.Substring(colon + 1)).Trim();

                if (indent == 0)
                {
                    section = value.Length == 0 ? key : null;
                    continue;
                }

                if (string.Equals(section, "Python", StringComparison.Ordinal)
                    && string.Equals(key, "PythonExecutable", StringComparison.Ordinal)
                    && value.Length > 0)
                {
                    pythonRaw = Unquote(value);
                }
                else if (string.Equals(section, "Update", StringComparison.Ordinal)
                    && string.Equals(key, "AutoUpdate", StringComparison.Ordinal))
                {
                    if (string.Equals(value, "false", StringComparison.OrdinalIgnoreCase))
                    {
                        autoUpdate = false;
                    }
                    else if (string.Equals(value, "true", StringComparison.OrdinalIgnoreCase))
                    {
                        autoUpdate = true;
                    }
                }
            }
        }

        private static string StripInlineComment(string value)
        {
            bool inSingle = false;
            bool inDouble = false;
            for (int i = 0; i < value.Length; i++)
            {
                char ch = value[i];
                if (ch == '\'' && !inDouble)
                {
                    inSingle = !inSingle;
                }
                else if (ch == '"' && !inSingle)
                {
                    inDouble = !inDouble;
                }
                else if (ch == '#' && !inSingle && !inDouble)
                {
                    return value.Substring(0, i);
                }
            }
            return value;
        }

        private static string Unquote(string value)
        {
            if (value.Length >= 2)
            {
                if ((value[0] == '"' && value[value.Length - 1] == '"')
                    || (value[0] == '\'' && value[value.Length - 1] == '\''))
                {
                    return value.Substring(1, value.Length - 2);
                }
            }
            return value;
        }

        private static string ResolvePythonExecutable(string rootDir, string pythonRaw)
        {
            List<string> candidates = new List<string>();
            if (!string.IsNullOrEmpty(pythonRaw))
            {
                if (Path.IsPathRooted(pythonRaw))
                {
                    candidates.Add(pythonRaw);
                }
                else
                {
                    string normalized = pythonRaw.Replace('/', Path.DirectorySeparatorChar);
                    candidates.Add(Path.GetFullPath(Path.Combine(rootDir, normalized)));
                }
            }
            candidates.Add(Path.Combine(rootDir, "toolkit", "python.exe"));
            candidates.Add(Path.Combine(rootDir, ".venv", "Scripts", "python.exe"));

            for (int i = 0; i < candidates.Count; i++)
            {
                if (File.Exists(candidates[i]))
                {
                    return candidates[i];
                }
            }
            return null;
        }

        private static string JoinArgs(List<string> args)
        {
            StringBuilder argBuilder = new StringBuilder();
            for (int i = 0; i < args.Count; i++)
            {
                if (i > 0)
                {
                    argBuilder.Append(' ');
                }
                argBuilder.Append(QuoteArg(args[i]));
            }
            return argBuilder.ToString();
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
