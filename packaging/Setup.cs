// HalcyonSetup.exe: one file to download and double-click.
//
// It carries Halcyon's own files (about 1 MB, no models and no Python packages), puts them in
// %LOCALAPPDATA%\Programs\Halcyon, lists Halcyon under Settings > Apps, and runs the steps of
// installer/ in its own window (SetupWindow.cs), which shows the plan and asks before it downloads
// anything. Run again (a newer one, or the same) it updates or repairs. Started by Settings > Apps it
// removes what setup put there.
//
// Built by scripts/build_setup.py with the C# 5 compiler that is part of Windows. Nothing here needs
// an administrator, and nothing here uses the network: the steps do.
//
//   HalcyonSetup.exe [--dir FOLDER] [--lang tr|en] [--passive | --quiet] [--files-only] [--uninstall]
//
// --passive shows the window but asks nothing and does not open Halcyon at the end; --quiet shows
// nothing and writes to the standard output. Both agree to the plan. --files-only stops after the files.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

// Names the framework it was written for: without it .NET keeps its 4.0 habits, which refuse the
// \\?\ paths that deleting a deep Python environment needs.
[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]
[assembly: AssemblyTitle("Halcyon Setup")]
[assembly: AssemblyProduct("Halcyon")]

class Refused : Exception { public Refused(string message) : base(message) { } }

static class Setup
{
    const string ListName = "halcyon-files.txt";       // what setup put there, and so what it may remove
    const string NewName = ".halcyon-new";             // where a new version is unpacked first
    const string ExeName = "HalcyonSetup.exe";
    const string AppKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Halcyon";

    public static bool Turkish, Passive;
    static bool quiet, filesOnly, uninstall;
    static string python;                              // the python.exe the steps run with
    static Process steps;
    static readonly object stepsLock = new object();
    static string folder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Halcyon");

    public static string T(string tr, string en) { return Turkish ? tr : en; }
    public static string Folder { get { return folder; } set { folder = Path.GetFullPath(value).TrimEnd('\\'); } }
    public static bool IsHalcyon(string path) { return File.Exists(Path.Combine(path, ListName)); }
    public static bool Updating { get { return IsHalcyon(folder); } }

    [STAThread]
    static int Main(string[] args)
    {
        Turkish = PrefersTurkish();
        Application.EnableVisualStyles();
        try
        {
            Read(args);
            folder = Path.GetFullPath(folder);
            RefuseRoot();
            Folder = folder;
            return uninstall ? Uninstall() : Install();
        }
        catch (Refused refused) { Say(refused.Message, true); return 1; }
        catch (Exception error)
        {
            Say(T("Kurulum tamamlanamadı: ", "Setup could not finish: ") + error.Message, true);
            return 2;
        }
    }

    static void Read(string[] args)
    {
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] == "--quiet") quiet = true;
            else if (args[i] == "--passive") Passive = true;
            else if (args[i] == "--files-only") filesOnly = true;
            else if (args[i] == "--uninstall") uninstall = true;
            else if (args[i] == "--dir" && i + 1 < args.Length) folder = args[++i];
            else if (args[i] == "--lang" && i + 1 < args.Length) Turkish = args[++i] == "tr";
            else throw new Refused(T("Bilinmeyen seçenek: ", "Unknown option: ") + args[i]);
        }
    }

    // The window's rule (ui/app.py, system_language): the first of the user's preferred languages.
    static bool PrefersTurkish()
    {
        using (RegistryKey key = Registry.CurrentUser.OpenSubKey(@"Control Panel\International\User Profile"))
        {
            string[] names = key == null ? null : key.GetValue("Languages") as string[];
            return names != null && names.Length > 0 && names[0].StartsWith("tr", StringComparison.OrdinalIgnoreCase);
        }
    }

    static void Say(string message, bool problem = false)
    {
        if (quiet || Passive) Print(message);
        else MessageBox.Show(message, "Halcyon", MessageBoxButtons.OK,
                             problem ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
    }

    public static void Print(string message)
    {
        byte[] line = new UTF8Encoding(false).GetBytes(message + "\n");
        using (Stream output = Console.OpenStandardOutput()) output.Write(line, 0, line.Length);
    }

    static int ShowWindow(bool removing)
    {
        using (SetupWindow window = new SetupWindow(removing)) { Application.Run(window); return window.Code; }
    }

    // ------------------------------------------------------------------ install

    static int Install()
    {
        if (!quiet && !filesOnly)
        {
            bool first;      // a second double-click while the first window is open
            using (new Mutex(true, @"Local\HalcyonSetup", out first))
            {
                if (first) return ShowWindow(false);
                Say(T("Halcyon kurulumu zaten açık.", "Halcyon Setup is already open."));
                return 1;
            }
        }
        CheckFolder();
        PutFiles();
        if (filesOnly) { Say(T("Dosyalar hazır: ", "The files are in place: ") + folder); return 0; }
        Register();
        if (!FindPython() && !InstallPython())
            throw new Refused(T("Python 3.10, 3.11 ya da 3.12 gerekiyor.", "Python 3.10, 3.11 or 3.12 is needed."));
        int code = RunSteps(delegate(Dictionary<string, object> told)
        {
            if ((string)told["type"] == "line") Print((string)told["text"]);
            if ((string)told["type"] == "plan") Print(told["total"] + "\n" + string.Join("\n", ((System.Collections.IList)told["notes"]).Cast<string>()));
        });
        if (code == 0) NoteSize();
        return code;
    }

    static void RefuseRoot()
    {
        if (Path.GetPathRoot(folder).TrimEnd('\\') == folder.TrimEnd('\\'))
            throw new Refused(T("Bir diskin kendisine kurulamaz: ", "Not into the root of a disk: ") + folder);
    }

    public static void CheckFolder()
    {
        RefuseRoot();
        // A folder with anything else in it (a project, the desktop) is not ours to write into.
        if (!Updating && Directory.Exists(folder)
            && Directory.EnumerateFileSystemEntries(folder).Any(entry => Path.GetFileName(entry) != NewName))
            throw new Refused(T("Bu klasör boş değil ve içinde Halcyon yok: ",
                                "This folder is not empty and Halcyon is not in it: ") + folder);
        RefuseWhileOpen();
    }

    // ------------------------------------------------- Python and the steps (installer/)

    // Runs a program with no console and returns its exit code, 127 when it is not there.
    static int Call(string file, string arguments, out string said)
    {
        ProcessStartInfo start = new ProcessStartInfo(file, arguments);
        start.UseShellExecute = false;
        start.CreateNoWindow = start.RedirectStandardOutput = true;
        start.StandardOutputEncoding = new UTF8Encoding(false);
        start.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        start.EnvironmentVariables["PYTHON_MANAGER_AUTOMATIC_INSTALL"] = "false";      // looking must not install one
        said = "";
        try
        {
            using (Process process = Process.Start(start))
            {
                said = process.StandardOutput.ReadToEnd().Trim();
                process.WaitForExit();
                return process.ExitCode;
            }
        }
        catch (System.ComponentModel.Win32Exception) { return 127; }
    }

    // The versions install.bat accepts, in its order; a test compares the two.
    public static bool FindPython()
    {
        const string ask = "-c \"import sys; print(sys.executable); sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 12))\"";
        string own = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                  "Programs", "Python", "Python312", "python.exe");
        foreach (string[] one in new[] { new[] { "py", "-3.12 " }, new[] { "py", "-3.11 " }, new[] { "py", "-3.10 " },
                                         new[] { "python", "" }, new[] { own, "" } })
        {
            string said;
            if (Call(one[0], one[1] + ask, out said) == 0 && File.Exists(said)) { python = said; return true; }
        }
        return false;
    }

    public static bool InstallPython()
    {
        string said;
        Call("winget", "install -e --id Python.Python.3.12 --scope user --accept-source-agreements "
             + "--accept-package-agreements --disable-interactivity", out said);
        return FindPython();
    }

    public static Dictionary<string, object> Plan()
    {
        Dictionary<string, object> plan = null;
        string problem = Steps("--plan", delegate(Dictionary<string, object> told) { if ((string)told["type"] == "plan") plan = told; }).Item2;
        if (plan == null) throw new Refused(T("Bilgisayar incelenemedi: ", "The computer could not be checked: ") + problem);
        return plan;
    }

    public static int RunSteps(Action<Dictionary<string, object>> tell)
    {
        Tuple<int, string> end = Steps("", tell);
        if (end.Item1 != 0 && end.Item2.Length > 0)
            File.AppendAllText(Path.Combine(folder, "install.log"), end.Item2 + "\n", new UTF8Encoding(false));
        return end.Item1;
    }

    // python -m installer --events: one JSON object per line. Returns the exit code and what went to
    // the error output, which is where Python says why it could not start.
    static Tuple<int, string> Steps(string option, Action<Dictionary<string, object>> tell)
    {
        ProcessStartInfo start = new ProcessStartInfo(python, "-m installer --events " + option + " --lang " + (Turkish ? "tr" : "en"));
        start.WorkingDirectory = folder;
        start.UseShellExecute = false;
        start.CreateNoWindow = start.RedirectStandardOutput = start.RedirectStandardError = true;
        start.StandardOutputEncoding = start.StandardErrorEncoding = new UTF8Encoding(false);
        start.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        StringBuilder wrong = new StringBuilder();
        JavaScriptSerializer json = new JavaScriptSerializer();
        using (Process process = new Process())
        {
            process.StartInfo = start;
            process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) lock (wrong) wrong.AppendLine(e.Data); };
            lock (stepsLock) { process.Start(); steps = process; }
            try
            {
                process.BeginErrorReadLine();
                string line;
                while ((line = process.StandardOutput.ReadLine()) != null)
                    if (line.StartsWith("{")) tell(json.Deserialize<Dictionary<string, object>>(line));
                process.WaitForExit();
                lock (wrong) return Tuple.Create(process.ExitCode, wrong.ToString().Trim());
            }
            finally { lock (stepsLock) steps = null; }
        }
    }

    // With everything it started: pip and the rest run as its children.
    public static void StopSteps()
    {
        int id;
        lock (stepsLock) { if (steps == null) return; id = steps.Id; }
        string said;
        Call("taskkill", "/T /F /PID " + id, out said);
    }

    public static void OpenHalcyon()
    {
        ProcessStartInfo start = new ProcessStartInfo(Path.Combine(folder, "venv", "Scripts", "pythonw.exe"), "-m ui");
        start.WorkingDirectory = folder;
        start.UseShellExecute = true;
        Process.Start(start);
    }

    // Settings > Apps shows how much room a program takes.
    public static void NoteSize()
    {
        long bytes = SizeOf(@"\\?\" + folder);
        using (RegistryKey key = Registry.CurrentUser.OpenSubKey(AppKey, true))
            if (key != null) key.SetValue("EstimatedSize", (int)Math.Min(int.MaxValue, bytes / 1024), RegistryValueKind.DWord);
    }

    static long SizeOf(string path)
    {
        DirectoryInfo here = new DirectoryInfo(path);
        if ((here.Attributes & FileAttributes.ReparsePoint) != 0) return 0;
        return here.GetFiles().Sum(file => file.Length) + here.GetDirectories().Sum(inner => SizeOf(inner.FullName));
    }

    public static void PutFiles()
    {
        Directory.CreateDirectory(folder);
        List<string> before = ReadList();
        string fresh = Path.Combine(folder, NewName);
        if (Directory.Exists(fresh)) Directory.Delete(fresh, true);      // left by a run that was cut short
        List<string> now = new List<string>();
        try
        {
            // Unpacked whole before anything is replaced: a full disk leaves the old version as it was.
            using (Stream packed = Assembly.GetExecutingAssembly().GetManifestResourceStream("halcyon.zip"))
            using (ZipArchive zip = new ZipArchive(packed, ZipArchiveMode.Read))
                foreach (ZipArchiveEntry entry in zip.Entries)
                {
                    string target = Inside(fresh, entry.FullName);
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    entry.ExtractToFile(target);
                    now.Add(entry.FullName);
                }
            // The list first, with the old names and the new: cut short anywhere after this, the
            // folder is still known as Halcyon's, and running setup again finishes the job.
            WriteList(before.Union(now));
            foreach (string name in now)
            {
                string target = Inside(folder, name);
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                if (File.Exists(target)) { File.SetAttributes(target, FileAttributes.Normal); File.Delete(target); }
                File.Move(Inside(fresh, name), target);
            }
            foreach (string name in before.Except(now, StringComparer.OrdinalIgnoreCase)) Remove(Inside(folder, name));
        }
        finally { if (Directory.Exists(fresh)) Directory.Delete(fresh, true); }
        // A copy of this program stays, so Settings > Apps can remove Halcyon later.
        string self = Assembly.GetExecutingAssembly().Location, kept = Path.Combine(folder, ExeName);
        if (!string.Equals(Path.GetFullPath(self), kept, StringComparison.OrdinalIgnoreCase)) File.Copy(self, kept, true);
        now.Add(ExeName);
        WriteList(now);
    }

    public static void Register()
    {
        using (RegistryKey key = Registry.CurrentUser.CreateSubKey(AppKey))
        {
            string exe = "\"" + Path.Combine(folder, ExeName) + "\"";
            key.SetValue("DisplayName", "Halcyon");
            key.SetValue("DisplayVersion", Application.ProductVersion);
            key.SetValue("Publisher", "Süleyman Kılınç");
            key.SetValue("DisplayIcon", Path.Combine(folder, "ui", "halcyon.ico"));
            key.SetValue("InstallLocation", folder);
            key.SetValue("URLInfoAbout", "https://github.com/SuleymanKilincc/Halcyon");
            key.SetValue("UninstallString", exe + " --uninstall --dir \"" + folder + "\"");
            key.SetValue("QuietUninstallString", exe + " --uninstall --quiet --dir \"" + folder + "\"");
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
    }

    // ---------------------------------------------------------------- uninstall

    static int Uninstall()
    {
        CheckRemoval();
        string self = Path.GetFullPath(Assembly.GetExecutingAssembly().Location);
        if (self.StartsWith(folder + "\\", StringComparison.OrdinalIgnoreCase)) return FromTemp(self);
        if (!quiet) return ShowWindow(true);
        Say(RemoveAll());
        return 0;
    }

    static List<string> CheckRemoval()
    {
        if (!Updating)
            throw new Refused(T("Bu klasörde Halcyon kurulu değil: ", "Halcyon is not installed in this folder: ") + folder);
        List<string> names = ReadList();
        foreach (string name in names) Inside(folder, name);       // all of them, before anything goes
        RefuseWhileOpen();
        return names;
    }

    // Returns what was kept, and where.
    public static string RemoveAll()
    {
        List<string> names = CheckRemoval();
        RemoveShortcuts();
        // What setup downloaded or made, then the files it put there, then the folders left empty.
        // A file the user put there is on none of these lists, so it stays.
        DeleteTree(Path.Combine(folder, "venv"));
        DeleteTree(Path.Combine(folder, "models", "piper"));            // the voices up to 0.4.1
        DeleteTree(Path.Combine(folder, "models", "supertonic-3"));
        Remove(Path.Combine(folder, "install.log"));
        foreach (string top in names.Select(n => n.Replace('/', '\\')).Where(n => n.Contains("\\"))
                                    .Select(n => Path.GetDirectoryName(n)).Distinct())
            DeleteTree(Path.Combine(Inside(folder, top), "__pycache__"));
        DeleteTree(Path.Combine(folder, "__pycache__"));
        foreach (string name in names) Remove(Inside(folder, name));
        Remove(Path.Combine(folder, ListName));
        RemoveEmpty(folder);
        using (RegistryKey key = Registry.CurrentUser.OpenSubKey(AppKey))
        {
            string listed = key == null ? null : key.GetValue("InstallLocation") as string;
            if (string.Equals(listed, folder, StringComparison.OrdinalIgnoreCase)) Registry.CurrentUser.DeleteSubKeyTree(AppKey, false);
        }
        string kept = T("Sohbetlerin ve hatırladıkları duruyor: ", "Your chats are kept, and what it remembers: ")
            + Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Halcyon")
            + T("\nModelleri silmek için: ollama rm MODEL", "\nTo delete a model: ollama rm MODEL");
        if (Directory.Exists(folder))
            kept += T("\n\nSenin dosyaların da duruyor: ", "\n\nFiles of your own are kept too: ") + folder;
        return kept;
    }

    // A running program cannot delete itself, so a copy in the temporary folder does the work.
    static int FromTemp(string self)
    {
        string copy = Path.Combine(Path.GetTempPath(), "Halcyon-" + Guid.NewGuid().ToString("N") + ".exe");
        File.Copy(self, copy);
        ProcessStartInfo start = new ProcessStartInfo(copy,
            "--uninstall --dir \"" + folder + "\" --lang " + (Turkish ? "tr" : "en") + (quiet ? " --quiet" : Passive ? " --passive" : ""));
        start.UseShellExecute = false;
        start.WorkingDirectory = Path.GetTempPath();       // not the folder that is about to go
        Process.Start(start).Dispose();
        return 0;
    }

    // Only the links that open this copy's Python: another Halcyon may have made its own.
    static void RemoveShortcuts()
    {
        Type type = Type.GetTypeFromProgID("Shell.Application");       // WScript.Shell loses letters (installer/main.py)
        if (type == null) return;
        object shell = Activator.CreateInstance(type);
        string own = Environment.GetEnvironmentVariable("HALCYON_PLACES");        // the tests' own folder
        string[] places = !string.IsNullOrEmpty(own) ? new[] { own } : new[] {
            Environment.GetFolderPath(Environment.SpecialFolder.Programs),
            Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory) };
        foreach (string place in places)
        {
            string path = Path.Combine(place, "Halcyon.lnk");
            if (!File.Exists(path)) continue;
            object inside = type.InvokeMember("NameSpace", BindingFlags.InvokeMethod, null, shell, new object[] { place });
            object item = inside.GetType().InvokeMember("ParseName", BindingFlags.InvokeMethod, null, inside, new object[] { "Halcyon.lnk" });
            object link = item.GetType().InvokeMember("GetLink", BindingFlags.GetProperty, null, item, null);
            string target = (string)link.GetType().InvokeMember("Path", BindingFlags.GetProperty, null, link, null);
            if (target.StartsWith(folder + "\\", StringComparison.OrdinalIgnoreCase)) Remove(path);
        }
        Marshal.ReleaseComObject(shell);
    }

    // ------------------------------------------------------------------ files

    static List<string> ReadList()
    {
        string path = Path.Combine(folder, ListName);
        if (!File.Exists(path)) return new List<string>();
        return File.ReadAllLines(path, Encoding.UTF8).Where(line => line.Trim().Length > 0).ToList();
    }

    static void WriteList(IEnumerable<string> names)
    {
        string path = Path.Combine(folder, ListName), fresh = path + ".new";
        File.WriteAllLines(fresh, names.Distinct(StringComparer.OrdinalIgnoreCase), new UTF8Encoding(false));
        if (File.Exists(path)) File.Replace(fresh, path, null); else File.Move(fresh, path);
    }

    // A name from the package or the list, as a path that cannot leave the folder.
    static string Inside(string root, string name)
    {
        string path = Path.GetFullPath(Path.Combine(root, name.Replace('/', '\\')));
        if (!path.StartsWith(Path.GetFullPath(root) + "\\", StringComparison.OrdinalIgnoreCase))
            throw new Refused(T("Geçersiz dosya adı: ", "Not a valid file name: ") + name);
        return path;
    }

    static void Remove(string path)
    {
        // The program that started this copy may need a moment to end.
        for (int attempt = 0; File.Exists(path); attempt++)
        {
            try { File.SetAttributes(path, FileAttributes.Normal); File.Delete(path); return; }
            catch (UnauthorizedAccessException) { if (attempt == 20) throw; }
            catch (IOException) { if (attempt == 20) throw; }
            Thread.Sleep(250);
        }
    }

    static void DeleteTree(string path)
    {
        if (Directory.Exists(path)) Empty(@"\\?\" + path);      // a Python environment goes past 260 characters
    }

    // Directory.Delete(path, true) stops at a read-only file and at a link to another folder. Here
    // the first is deleted, and of the second only the link: what it points to is not ours.
    static void Empty(string path)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) == 0)
        {
            foreach (string file in Directory.GetFiles(path))
            {
                if ((File.GetAttributes(file) & FileAttributes.ReadOnly) != 0) File.SetAttributes(file, FileAttributes.Normal);
                File.Delete(file);
            }
            foreach (string inner in Directory.GetDirectories(path)) Empty(inner);
        }
        Directory.Delete(path);
    }

    static void RemoveEmpty(string path)
    {
        if (!Directory.Exists(path)) return;
        foreach (string inner in Directory.GetDirectories(path))
            if ((File.GetAttributes(inner) & FileAttributes.ReparsePoint) == 0) RemoveEmpty(inner);
        if (!Directory.EnumerateFileSystemEntries(path).Any()) Directory.Delete(path);
    }

    static void RefuseWhileOpen()
    {
        string python = Path.Combine(folder, "venv") + "\\";
        foreach (Process process in Process.GetProcesses())
        {
            string file;
            try { file = process.MainModule.FileName; } catch (Exception) { continue; }    // another user's
            if (file.StartsWith(python, StringComparison.OrdinalIgnoreCase))
                throw new Refused(T("Halcyon açık. Kapatıp yeniden deneyin.", "Halcyon is open. Close it and try again."));
        }
    }
}
