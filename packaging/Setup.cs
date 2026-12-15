// HalcyonSetup.exe: one file to download and double-click.
//
// It carries Halcyon's own files (about 1 MB, no models and no Python packages), puts them in
// %LOCALAPPDATA%\Programs\Halcyon, lists Halcyon under Settings > Apps, and starts install.bat, which
// shows its plan and asks before it downloads anything. Run again (a newer one, or the same) it
// updates or repairs the files. Started by Settings > Apps it removes what setup put there.
//
// Built by scripts/build_setup.py with the C# 5 compiler that is part of Windows. Nothing here needs
// an administrator, and nothing here uses the network.
//
//   HalcyonSetup.exe [--dir FOLDER] [--lang tr|en] [--quiet] [--files-only] [--uninstall]
//
// --quiet asks nothing and writes to the standard output; --files-only stops after the files.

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

    static bool turkish, quiet, filesOnly, uninstall;
    static string folder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Halcyon");

    static string T(string tr, string en) { return turkish ? tr : en; }

    [STAThread]
    static int Main(string[] args)
    {
        turkish = PrefersTurkish();
        Application.EnableVisualStyles();
        try
        {
            Read(args);
            folder = Path.GetFullPath(folder);
            if (Path.GetPathRoot(folder) == folder)
                throw new Refused(T("Bir diskin kendisine kurulamaz: ", "Not into the root of a disk: ") + folder);
            folder = folder.TrimEnd('\\');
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
            else if (args[i] == "--files-only") filesOnly = true;
            else if (args[i] == "--uninstall") uninstall = true;
            else if (args[i] == "--dir" && i + 1 < args.Length) folder = args[++i];
            else if (args[i] == "--lang" && i + 1 < args.Length) turkish = args[++i] == "tr";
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
        if (quiet)
        {
            byte[] line = new UTF8Encoding(false).GetBytes(message + "\n");
            using (Stream output = Console.OpenStandardOutput()) output.Write(line, 0, line.Length);
        }
        else MessageBox.Show(message, "Halcyon", MessageBoxButtons.OK,
                             problem ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
    }

    // ------------------------------------------------------------------ install

    static int Install()
    {
        bool update = File.Exists(Path.Combine(folder, ListName));
        // A folder with anything else in it (a project, the desktop) is not ours to write into.
        if (!update && Directory.Exists(folder)
            && Directory.EnumerateFileSystemEntries(folder).Any(entry => Path.GetFileName(entry) != NewName))
            throw new Refused(T("Bu klasör boş değil ve içinde Halcyon yok: ",
                                "This folder is not empty and Halcyon is not in it: ") + folder);
        RefuseWhileOpen();
        if (!quiet)
        {
            using (Welcome welcome = new Welcome(folder, update, turkish))
            {
                if (welcome.ShowDialog() != DialogResult.OK) return 1;
                turkish = welcome.Turkish;
            }
            RefuseWhileOpen();
        }
        PutFiles();
        if (filesOnly) { Say(T("Dosyalar hazır: ", "The files are in place: ") + folder); return 0; }
        Register();
        ProcessStartInfo start = new ProcessStartInfo(Path.Combine(folder, "install.bat"),
                                                      "--lang " + (turkish ? "tr" : "en"));
        start.WorkingDirectory = folder;
        start.UseShellExecute = true;
        Process.Start(start);
        return 0;
    }

    static void PutFiles()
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

    static void Register()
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
        if (!File.Exists(Path.Combine(folder, ListName)))
            throw new Refused(T("Bu klasörde Halcyon kurulu değil: ", "Halcyon is not installed in this folder: ") + folder);
        List<string> names = ReadList();
        foreach (string name in names) Inside(folder, name);       // all of them, before anything goes
        RefuseWhileOpen();
        string self = Path.GetFullPath(Assembly.GetExecutingAssembly().Location);
        if (self.StartsWith(folder + "\\", StringComparison.OrdinalIgnoreCase)) return FromTemp(self);
        if (!quiet && MessageBox.Show(
                T("Halcyon bu bilgisayardan kaldırılsın mı?\n\nSohbetlerin ve Ollama modelleri silinmez.",
                  "Remove Halcyon from this computer?\n\nYour chats and the Ollama models are kept."),
                "Halcyon", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
            return 1;

        RemoveShortcuts();
        // What setup downloaded or made, then the files it put there, then the folders left empty.
        // A file the user put there is on none of these lists, so it stays.
        DeleteTree(Path.Combine(folder, "venv"));
        DeleteTree(Path.Combine(folder, "models", "piper"));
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
        string kept = T("Halcyon kaldırıldı.\n\nSohbetlerin duruyor: ", "Halcyon was removed.\n\nYour chats are kept: ")
            + Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Halcyon")
            + T("\nModelleri silmek için: ollama rm MODEL", "\nTo delete a model: ollama rm MODEL");
        if (Directory.Exists(folder))
            kept += T("\n\nSenin dosyaların da duruyor: ", "\n\nFiles of your own are kept too: ") + folder;
        Say(kept);
        return 0;
    }

    // A running program cannot delete itself, so a copy in the temporary folder does the work.
    static int FromTemp(string self)
    {
        string copy = Path.Combine(Path.GetTempPath(), "Halcyon-" + Guid.NewGuid().ToString("N") + ".exe");
        File.Copy(self, copy);
        ProcessStartInfo start = new ProcessStartInfo(copy,
            "--uninstall --dir \"" + folder + "\" --lang " + (turkish ? "tr" : "en") + (quiet ? " --quiet" : ""));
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

class Welcome : Form
{
    public bool Turkish;
    readonly Label title = new Label(), body = new Label();
    readonly Button go = new Button(), cancel = new Button(), language = new Button();
    readonly string folder;
    readonly bool update;

    public Welcome(string folder, bool update, bool turkish)
    {
        this.folder = folder; this.update = update; Turkish = turkish;
        Text = "Halcyon " + Application.ProductVersion;
        Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(520, 348);
        Font = new Font("Segoe UI", 10);
        BackColor = Color.FromArgb(15, 27, 36);
        ForeColor = Color.FromArgb(230, 238, 242);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        title.SetBounds(28, 22, 464, 36);
        title.Font = new Font("Segoe UI Semibold", 16);
        body.SetBounds(30, 66, 462, 220);
        go.SetBounds(362, 298, 130, 34);
        cancel.SetBounds(246, 298, 106, 34);
        language.SetBounds(28, 298, 60, 34);
        go.DialogResult = DialogResult.OK;
        cancel.DialogResult = DialogResult.Cancel;
        language.Click += delegate { Turkish = !Turkish; Write(); };
        foreach (Button button in new[] { go, cancel, language })
        {
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderColor = Color.FromArgb(44, 66, 80);
        }
        go.BackColor = Color.FromArgb(42, 178, 192);
        go.ForeColor = Color.FromArgb(10, 20, 27);
        AcceptButton = go;
        CancelButton = cancel;
        Controls.AddRange(new Control[] { title, body, go, cancel, language });
        ActiveControl = go;
        Write();
    }

    void Write()
    {
        title.Text = update ? (Turkish ? "Halcyon güncellensin mi?" : "Update Halcyon?")
                            : (Turkish ? "Halcyon kurulsun mu?" : "Install Halcyon?");
        body.Text = (Turkish
            ? "Bilgisayarında çalışan, Türkçe ve İngilizce konuşan yapay zekâ asistanı.\n\n"
              + "Halcyon'un dosyaları şu klasöre konur:\n" + folder + "\n\n"
              + "Sonra bir konsol penceresi açılır: bilgisayarına uygun modeli seçer, ne kadar "
              + "indireceğini söyler ve başlamadan önce sana sorar. Yönetici izni gerekmez."
            : "An AI assistant that runs on your own computer and speaks Turkish and English.\n\n"
              + "Halcyon's files go to this folder:\n" + folder + "\n\n"
              + "Then a console window opens: it picks the model that fits your computer, says how much "
              + "it will download, and asks before it starts. No administrator rights are needed.");
        go.Text = update ? (Turkish ? "Güncelle" : "Update") : (Turkish ? "Kur" : "Install");
        cancel.Text = Turkish ? "Vazgeç" : "Cancel";
        language.Text = Turkish ? "EN" : "TR";
    }
}
