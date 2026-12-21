// The window of HalcyonSetup.exe: one window from the first page to "Open Halcyon", no console.
// What it does is in Setup.cs (files, registry) and installer/ (the steps, which report here as
// one JSON object per line). This file only shows it, and asks before anything is downloaded.

using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class Look
{
    // The two themes of ui/web/style.css. Windows says which one, as for the Halcyon window.
    public static readonly bool Dark = IsDark();
    public static readonly Color
        Back = Pick(0xffeef3f8, 0xff0b0c0f), Panel = Pick(0xa8ffffff, 0x12ffffff), Raised = Pick(0x1f1c3e60, 0x24ffffff),
        Solid = Pick(0xfff9fbfe, 0xff17191e), Line = Pick(0x211c3858, 0x1cffffff), Edge = Pick(0xd9ffffff, 0x14ffffff),
        Faint = Pick(0x661c3858, 0x59ffffff),       // a step still to come
        Words = Pick(0xff15202b, 0xfff1f3f6), Muted = Pick(0xff526270, 0xffb0b8c1),
        Accent = Pick(0xff06647a, 0xff58d0de), Fill = Pick(0xff0a7a92, 0xff4cc7d6), FillOver = Pick(0xff086a80, 0xff74d8e4),
        OnFill = Pick(0xffffffff, 0xff04191d), Danger = Pick(0xffa93026, 0xfff39d93), Warn = Pick(0xff8a5200, 0xffe0b75c);
    static Bitmap wall;

    static Color Pick(uint light, uint dark) { return Color.FromArgb(unchecked((int)(Dark ? dark : light))); }

    static bool IsDark()
    {
        string asked = Environment.GetEnvironmentVariable("HALCYON_SETUP_THEME");       // for pictures of both
        if (asked == "dark" || asked == "light") return asked == "dark";
        try
        {
            return Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                                     "AppsUseLightTheme", 1) as int? == 0;
        }
        catch (Exception) { return false; }
    }

    // The part of the window's wallpaper that is behind `one`: what see-through controls stand on.
    public static void Behind(Graphics g, Control one)
    {
        Form window = one.FindForm();
        Point at = one == window ? Point.Empty : window.PointToClient(one.PointToScreen(Point.Empty));
        Size size = window.ClientSize;
        if (wall == null || wall.Size != size) { if (wall != null) wall.Dispose(); wall = Wallpaper(size); }
        g.DrawImageUnscaled(wall, -at.X, -at.Y);
    }

    static Bitmap Wallpaper(Size size)
    {
        Bitmap made = new Bitmap(size.Width, size.Height, PixelFormat.Format32bppPArgb);
        using (Graphics g = Graphics.FromImage(made))
        {
            g.Clear(Back);
            Glow(g, size, 0.10f, 0.92f, 0.62f, 0.60f, Pick(0x8c96cdff, 0x57185c70));
            Glow(g, size, 0.98f, 0.60f, 0.55f, 0.62f, Pick(0x73cabeff, 0x42423a80));
            if (!Dark) Glow(g, size, 0.55f, 1.08f, 0.60f, 0.45f, Color.FromArgb(0x80, 0x96, 0xe8, 0xde));
        }
        return made;
    }

    static void Glow(Graphics g, Size size, float x, float y, float wide, float high, Color colour)
    {
        using (GraphicsPath path = new GraphicsPath())
        {
            path.AddEllipse((x - wide) * size.Width, (y - high) * size.Height, 2 * wide * size.Width, 2 * high * size.Height);
            using (PathGradientBrush brush = new PathGradientBrush(path))
            {
                brush.CenterColor = colour;
                brush.SurroundColors = new[] { Color.FromArgb(0, colour) };
                g.FillPath(brush, path);
            }
        }
    }

    // A pane of glass: see-through, a fine edge, and light along its top.
    public static void Pane(Graphics g, RectangleF box, float radius, Color fill, Color edge)
    {
        using (GraphicsPath path = Round(box, radius))
        using (SolidBrush brush = new SolidBrush(fill))
        using (Pen pen = new Pen(edge, Px(1)))
        using (Pen light = new Pen(Edge, Px(1)))
        {
            g.FillPath(brush, path);
            g.DrawPath(pen, path);
            g.DrawLine(light, box.X + radius, box.Y + Px(1), box.Right - radius, box.Y + Px(1));
        }
    }

    static readonly float scale = Dpi() / 96f;

    static float Dpi() { using (Graphics g = Graphics.FromHwnd(IntPtr.Zero)) return g.DpiX; }
    public static int Px(float size) { return (int)Math.Round(size * scale); }

    public static GraphicsPath Round(RectangleF r, float radius)
    {
        GraphicsPath path = new GraphicsPath();
        float d = Math.Min(radius * 2, Math.Min(r.Width, r.Height));
        path.AddArc(r.X, r.Y, d, d, 180, 90);
        path.AddArc(r.Right - d, r.Y, d, d, 270, 90);
        path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
        path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }

    public static void Write(Graphics g, string words, Font font, Rectangle where, Color colour, TextFormatFlags flags)
    {
        TextRenderer.DrawText(g, words, font, where, colour, flags | TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding);
    }
}

class Pill : Button
{
    public bool Main;
    bool over;

    public Pill()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
        Cursor = Cursors.Hand;
    }

    protected override void OnMouseEnter(EventArgs e) { over = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { over = false; Invalidate(); base.OnMouseLeave(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        Look.Behind(g, this);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        RectangleF box = new RectangleF(1, 1, Width - 3, Height - 3);
        bool filled = Main && Enabled;
        Color edge = Focused && ShowFocusCues ? Look.Words : filled ? Color.Transparent : Look.Line;
        if (filled)
            using (GraphicsPath path = Look.Round(box, box.Height / 2))
            using (SolidBrush brush = new SolidBrush(over ? Look.FillOver : Look.Fill))
            using (Pen pen = new Pen(edge, Look.Px(1))) { g.FillPath(brush, path); g.DrawPath(pen, path); }
        else Look.Pane(g, box, box.Height / 2, over && Enabled ? Look.Raised : Look.Panel, edge);
        Look.Write(g, Text, Font, ClientRectangle, !Enabled ? Look.Muted : Main ? Look.OnFill : Look.Words,
                   TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
    }
}

// The folder, in a pane of glass.
class Field : Label
{
    public Field() { SetStyle(ControlStyles.OptimizedDoubleBuffer | ControlStyles.AllPaintingInWmPaint, true); }
    protected override void OnPaintBackground(PaintEventArgs e)
    {
        Look.Behind(e.Graphics, this);
        e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
        Look.Pane(e.Graphics, new RectangleF(0, 0, Width - 1, Height - 1), Look.Px(10), Look.Panel, Look.Line);
    }
}

// A thin bar: how much is done, or a moving piece when that is not known.
class Bar : Control
{
    readonly System.Windows.Forms.Timer clock = new System.Windows.Forms.Timer();
    double share = -1;
    float at = 0.4f;

    public Bar()
    {
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
        AccessibleRole = AccessibleRole.ProgressBar;
        clock.Interval = 30;
        clock.Tick += delegate { at = (at + 0.012f) % 1.3f; Invalidate(); };
    }

    public double Share { set { share = value; clock.Enabled = value < 0 && Visible; Invalidate(); } }
    protected override void OnVisibleChanged(EventArgs e) { clock.Enabled = share < 0 && Visible; base.OnVisibleChanged(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        Look.Behind(e.Graphics, this);
        e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
        RectangleF all = new RectangleF(0, 0, Width - 1, Height - 1);
        using (GraphicsPath path = Look.Round(all, Height))
        using (SolidBrush brush = new SolidBrush(Look.Raised)) e.Graphics.FillPath(brush, path);
        float left = share < 0 ? Math.Max(0, (at - 0.3f) * all.Width) : 0;
        float right = share < 0 ? Math.Min(all.Width, at * all.Width) : (float)(Math.Min(1, share) * all.Width);
        if (right - left < 2) return;
        using (GraphicsPath path = Look.Round(new RectangleF(left, 0, right - left, all.Height), Height))
        using (SolidBrush brush = new SolidBrush(Look.Accent)) e.Graphics.FillPath(brush, path);
    }
}

class Row { public string Mark, Left, Right; }

// Lines with a mark in front: what will be downloaded, or the steps and how far they are.
class Rows : Control
{
    public readonly List<Row> Items = new List<Row>();

    public Rows() { SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true); }

    public void Fit()
    {
        Height = Items.Count * Look.Px(25);
        AccessibleName = string.Join("; ", Items.Select(i => i.Left + " " + i.Right + (i.Mark == "done" ? " ✓" : "")));
        Invalidate();
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        Look.Behind(g, this);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        int high = Look.Px(25), y = 0;
        foreach (Row row in Items)
        {
            float x = Look.Px(8), middle = y + high / 2f, r = Look.Px(6);
            Color colour = row.Mark == "failed" ? Look.Danger : row.Mark == "wait" ? Look.Faint : Look.Accent;
            using (Pen pen = new Pen(colour, Look.Px(1.8f)))
            using (SolidBrush brush = new SolidBrush(colour))
            {
                pen.StartCap = pen.EndCap = LineCap.Round;
                if (row.Mark == "done" || row.Mark == "skip")
                    g.DrawLines(pen, new[] { new PointF(x - r * .8f, middle), new PointF(x - r * .2f, middle + r * .6f), new PointF(x + r, middle - r * .7f) });
                else if (row.Mark == "failed")
                {
                    g.DrawLine(pen, x - r * .6f, middle - r * .6f, x + r * .6f, middle + r * .6f);
                    g.DrawLine(pen, x - r * .6f, middle + r * .6f, x + r * .6f, middle - r * .6f);
                }
                else if (row.Mark == "run") { g.DrawEllipse(pen, x - r, middle - r, r * 2, r * 2); g.FillEllipse(brush, x - r / 2, middle - r / 2, r, r); }
                else if (row.Mark == "wait") g.DrawEllipse(pen, x - r * .8f, middle - r * .8f, r * 1.6f, r * 1.6f);
                else g.FillEllipse(brush, x - r * .4f, middle - r * .4f, r * .8f, r * .8f);
            }
            int right = row.Right == null ? 0 : TextRenderer.MeasureText(row.Right, Font).Width;
            Look.Write(g, row.Left, Font, new Rectangle(Look.Px(26), y, Width - Look.Px(30) - right, high),
                       row.Mark == "wait" || row.Mark == "skip" ? Look.Muted : Look.Words,
                       TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
            if (right > 0) Look.Write(g, row.Right, Font, new Rectangle(Width - right, y, right, high), Look.Muted,
                                      TextFormatFlags.VerticalCenter | TextFormatFlags.Right);
            y += high;
        }
    }
}

// The left side: the mark of Halcyon (scripts/make_icon.py draws the same one) and the stages.
class Rail : Control
{
    public string[] Stages = new string[0];
    public int Now;
    readonly Font name = new Font("Segoe UI Semibold", 15);

    public Rail() { SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true); }

    static void Wave(Graphics g, float left, float top, float unit, float y, Color colour, float width, double phase)
    {
        PointF[] points = new PointF[97];
        for (int i = 0; i < points.Length; i++)
        {
            double x = 8 + i * .5;
            points[i] = new PointF(left + (float)x * unit, top + (float)(y + 1.6 * Math.Sin(x / 64 * 2 * Math.PI * 1.5 + phase)) * unit);
        }
        using (Pen pen = new Pen(colour, width * unit)) { pen.StartCap = pen.EndCap = LineCap.Round; g.DrawLines(pen, points); }
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        Look.Behind(g, this);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        Look.Pane(g, new RectangleF(Look.Px(10), Look.Px(10), Width - Look.Px(12), Height - Look.Px(21)), Look.Px(18), Look.Panel, Look.Line);
        float left = Look.Px(24), top = Look.Px(30), unit = Look.Px(64) / 64f;
        using (GraphicsPath path = Look.Round(new RectangleF(left, top, 64 * unit, 64 * unit), 14 * unit))
        using (SolidBrush brush = new SolidBrush(Look.Solid)) g.FillPath(brush, path);
        // The sun, cut by the horizon at 31.
        using (SolidBrush brush = new SolidBrush(Look.Accent))
        {
            g.SetClip(new RectangleF(left, top, 64 * unit, 31 * unit));
            g.FillEllipse(brush, left + 19 * unit, top + 11 * unit, 26 * unit, 26 * unit);
            g.ResetClip();
        }
        Color soft = Color.FromArgb(110, Look.Accent);
        Wave(g, left, top, unit, 35, Look.Accent, 3.4f, 0);
        Wave(g, left, top, unit, 43, soft, 3f, 1.2);
        Wave(g, left, top, unit, 51, soft, 2.6f, 2.4);
        Look.Write(g, "Halcyon", name, new Rectangle(Look.Px(24), Look.Px(106), Width, Look.Px(32)), Look.Words, TextFormatFlags.Left);
        Look.Write(g, Application.ProductVersion, Font, new Rectangle(Look.Px(25), Look.Px(138), Width, Look.Px(20)), Look.Muted, TextFormatFlags.Left);
        for (int i = 0; i < Stages.Length; i++)
        {
            int y = Look.Px(196 + i * 34);
            Color colour = i == Now ? Look.Accent : i < Now ? Look.Muted : Look.Faint;
            using (SolidBrush brush = new SolidBrush(colour)) g.FillEllipse(brush, Look.Px(26), y + Look.Px(6), Look.Px(8), Look.Px(8));
            Look.Write(g, Stages[i], Font, new Rectangle(Look.Px(46), y, Width - Look.Px(50), Look.Px(20)),
                       i == Now ? Look.Words : Look.Muted, TextFormatFlags.VerticalCenter | TextFormatFlags.Left);
        }
    }
}

class SetupWindow : Form
{
    readonly Rail rail = new Rail();
    readonly Label title = new Label(), body = new Label(), where = new Field(), status = new Label(), note = new Label();
    readonly Rows rows = new Rows();
    readonly Bar bar = new Bar();
    readonly TextBox details = new TextBox();
    readonly CheckBox open = new CheckBox();
    readonly Pill go = new Pill(), back = new Pill(), side = new Pill(), change = new Pill();
    readonly List<KeyValuePair<DateTime, double>> pace = new List<KeyValuePair<DateTime, double>>();
    readonly string shots = Environment.GetEnvironmentVariable("HALCYON_SETUP_SHOTS");      // pictures for tests and docs
    readonly bool removing;
    Action onGo, onBack, onSide;
    string page = "";
    bool update;       // Halcyon was in the folder before this run
    bool fresh;        // this run put it there and downloaded nothing yet: giving up takes it away again
    bool stopped;
    int shot, step;
    bool timed;        // the speed is on the page

    public int Code = 1;

    public SetupWindow(bool removing)
    {
        this.removing = removing;
        Text = "Halcyon";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode = AutoScaleMode.None;                    // Look.Px does it, for what is drawn too
        ClientSize = new Size(Look.Px(740), Look.Px(500));
        Font = new Font("Segoe UI", 9.75f);
        DoubleBuffered = true;
        BackColor = Look.Back;
        ForeColor = Look.Words;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        rail.SetBounds(0, 0, Look.Px(200), ClientSize.Height);
        title.Font = new Font("Segoe UI Semibold", 17);
        body.ForeColor = status.ForeColor = Look.Muted;
        note.ForeColor = Look.Warn;
        foreach (Control one in new Control[] { title, body, where, status, note, open }) one.BackColor = Color.Transparent;
        where.TextAlign = ContentAlignment.MiddleLeft;
        where.AutoEllipsis = true;
        where.Padding = new Padding(Look.Px(10), 0, Look.Px(10), 0);
        where.Height = Look.Px(36);
        bar.Height = Look.Px(8);
        foreach (Label label in new[] { title, body, where, status, note }) label.UseMnemonic = false;
        details.Multiline = details.ReadOnly = true;
        details.ScrollBars = ScrollBars.Vertical;
        details.BorderStyle = BorderStyle.None;
        details.BackColor = Look.Solid;
        details.ForeColor = Look.Muted;
        details.Font = new Font("Consolas", 9);
        if (Look.Dark) details.HandleCreated += delegate { SetWindowTheme(details.Handle, "DarkMode_Explorer", null); };      // its scroll bar
        open.AutoSize = true;
        open.Checked = true;
        int foot = ClientSize.Height - Look.Px(56);
        go.SetBounds(ClientSize.Width - Look.Px(172), foot, Look.Px(144), Look.Px(36));
        back.SetBounds(go.Left - Look.Px(124), foot, Look.Px(114), Look.Px(36));
        side.SetBounds(Look.Px(228), foot, Look.Px(114), Look.Px(36));
        go.Main = true;
        change.Size = new Size(Look.Px(96), Look.Px(36));
        go.Click += delegate { onGo(); };
        back.Click += delegate { onBack(); };
        side.Click += delegate { onSide(); };
        change.Click += delegate { PickFolder(); };
        AcceptButton = go;
        Controls.AddRange(new Control[] { title, body, where, change, rows, bar, status, note, details, open, go, back, side, rail });
        if (removing) AskToRemove(); else Welcome();
    }

    static string T(string tr, string en) { return Setup.T(tr, en); }

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr window, int what, ref int value, int size);
    [DllImport("uxtheme.dll", CharSet = CharSet.Unicode)] static extern int SetWindowTheme(IntPtr window, string name, string ids);
    [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint state);

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        // Dark or light, then the page's own colours for the title bar and its words (0x00bbggrr).
        // An older Windows refuses what it does not know and keeps its own.
        int dark = Look.Dark ? 1 : 0, back = ColorTranslator.ToWin32(Look.Back), words = ColorTranslator.ToWin32(Look.Words);
        try
        {
            DwmSetWindowAttribute(Handle, 20, ref dark, 4);
            DwmSetWindowAttribute(Handle, 35, ref back, 4);
            DwmSetWindowAttribute(Handle, 36, ref words, 4);
        }
        catch (Exception) { }
    }

    protected override void OnPaintBackground(PaintEventArgs e) { Look.Behind(e.Graphics, this); }

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        if (Setup.Passive) onGo();
    }

    // --------------------------------------------------------------- the pages

    // Shows these controls from the top down, each as high as its words need, and hides the rest.
    void Lay(string name, int stage, params Control[] shown)
    {
        page = name;
        rail.Stages = removing ? new[] { T("Kaldırma", "Uninstall") }
            : new[] { T("Başlangıç", "Start"), T("Plan", "Plan"), T("Kurulum", "Installation"), T("Bitti", "Done") };
        rail.Now = stage;
        rail.Invalidate();
        SuspendLayout();
        int left = Look.Px(228), wide = ClientSize.Width - left - Look.Px(28), y = Look.Px(30);
        foreach (Control one in new Control[] { title, body, where, change, rows, bar, status, note, details, open })
            one.Visible = shown.Contains(one);
        foreach (Control one in shown)
        {
            Label label = one as Label;
            int width = one == where && !removing ? wide - change.Width - Look.Px(8) : wide, high = one.Height;
            if (label != null && label != where)
                high = TextRenderer.MeasureText(label.Text + " ", label.Font, new Size(width, 0),
                                                TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix).Height + Look.Px(2);
            if (one == details) high = go.Top - y - Look.Px(18);
            one.SetBounds(left, y, one == open ? one.Width : width, high);
            if (one == where) change.Location = new Point(left + width + Look.Px(8), y);
            y += high + Look.Px(one == title ? 8 : 14);
        }
        change.Visible = shown.Contains(where) && !removing;
        ResumeLayout();
        Picture();
    }

    void Buttons(string goText, Action goes, string backText, Action backs, string sideText = null, Action sides = null)
    {
        go.Text = goText ?? ""; back.Text = backText ?? ""; side.Text = sideText ?? "";
        go.Visible = goText != null; back.Visible = backText != null; side.Visible = sideText != null;
        back.Left = goText != null ? go.Left - Look.Px(124) : go.Right - back.Width;
        onGo = goes; onBack = backs; onSide = sides;
        if (goText != null) ActiveControl = go;
    }

    void Welcome()
    {
        update = Setup.Updating && !fresh;
        title.Text = update ? T("Halcyon'u güncelle", "Update Halcyon") : T("Halcyon'a hoş geldin", "Welcome to Halcyon");
        body.Text = update
            ? T("Halcyon bu klasörde kurulu. Dosyaları yenilenir, eksik bir şey varsa tamamlanır. Sohbetlerin ve hatırladıkları yerinde kalır.",
                "Halcyon is installed in this folder. Its files are replaced and anything missing is added. Your chats and what it remembers stay.")
            : T("Türkçe ve İngilizce konuşan, bilgisayarında çalışan yapay zekâ asistanı. Konuşmaların bir yapay zekâ sunucusuna gönderilmez.\n\n"
                + "Önce bilgisayarına uygun model seçilir ve ne kadar indirileceği gösterilir. Sen onaylamadan indirme başlamaz. Yönetici izni gerekmez.\n\n"
                + "Kurulacağı klasör:",
                "An AI assistant that speaks Turkish and English and runs on your own computer. Your conversations are not sent to an AI server.\n\n"
                + "First, setup picks the model that fits your computer and shows how much it will download. Nothing is downloaded before you agree. No administrator rights are needed.\n\n"
                + "It goes into this folder:");
        where.Text = Setup.Folder;
        change.Text = T("Değiştir", "Change");
        Lay("welcome", 0, title, body, where, note);
        Buttons(T("Devam", "Continue"), Prepare, T("Vazgeç", "Cancel"), Close, Setup.Turkish ? "English" : "Türkçe",
                delegate { Setup.Turkish = !Setup.Turkish; note.Text = ""; Welcome(); });
    }

    void PickFolder()
    {
        using (FolderBrowserDialog dialog = new FolderBrowserDialog())
        {
            dialog.Description = T("Halcyon'un kurulacağı yer (içinde \"Halcyon\" klasörü açılır)", "Where to install (a \"Halcyon\" folder is made in it)");
            if (dialog.ShowDialog(this) != DialogResult.OK) return;
            string picked = dialog.SelectedPath;
            Setup.Folder = Setup.IsHalcyon(picked) ? picked : Path.Combine(picked, "Halcyon");
        }
        note.Text = "";
        Welcome();
    }

    void Busy(string name, int stage, string heading, string words)
    {
        title.Text = heading;
        body.Text = words;
        bar.Share = -1;
        Lay(name, stage, title, body, bar);
        Buttons(null, null, null, null);
    }

    // Runs `work` beside the window. `then` gets what it returned, `failed` the reason it could not.
    void Run<R>(Func<R> work, Action<R> then, Action<string> failed)
    {
        Thread thread = new Thread(delegate()
        {
            R result = default(R);
            string problem = null;
            try { result = work(); }
            catch (Exception error) { problem = error.Message; }
            Tell(delegate { if (problem == null) then(result); else failed(problem); });
        });
        thread.IsBackground = true;
        thread.Start();
    }

    void Tell(Action what) { try { BeginInvoke(what); } catch (InvalidOperationException) { } }      // the window is gone

    void Prepare()
    {
        stopped = false;
        Busy("looking", 1, T("Bilgisayarına bakılıyor", "Looking at your computer"),
             T("Ekran kartı, boş disk ve daha önce indirilenler kontrol ediliyor. Birkaç saniye sürer.",
               "Checking the graphics card, the disk and what is already downloaded. It takes a few seconds."));
        bool first = !Setup.Updating;
        Run<Dictionary<string, object>>(delegate
        {
            Setup.CheckFolder();
            Setup.PutFiles();
            Setup.Register();
            return Setup.FindPython() ? Setup.Plan() : null;
        }, delegate(Dictionary<string, object> plan)
        {
            fresh = fresh || first;
            if (plan == null) NeedPython(); else ShowPlan(plan);
        }, delegate(string problem)
        {
            fresh = fresh || first && Setup.Updating;
            note.Text = problem;
            if (Setup.Passive) Failed(problem); else Welcome();
        });
    }

    void NeedPython()
    {
        title.Text = T("Python gerekiyor", "Python is needed");
        body.Text = T("Halcyon, Python 3.10, 3.11 ya da 3.12 ile çalışır; bu bilgisayarda yok. Kurulum, Python 3.12'yi yalnızca senin hesabına kurabilir (winget ile, yayıncısının sitesinden, onun lisansıyla).",
                      "Halcyon runs on Python 3.10, 3.11 or 3.12, and this computer has none. Setup can install Python 3.12 for your account only (with winget, from its publisher, under its own licence).");
        rows.Items.Clear();
        rows.Items.Add(new Row { Left = "Python 3.12", Right = "27 MB" });
        rows.Fit();
        Lay("python", 1, title, body, rows);
        Buttons(T("Python'u kur", "Install Python"), delegate
        {
            Busy("python-busy", 1, T("Python kuruluyor", "Installing Python"), T("Bu bir iki dakika sürebilir.", "This can take a minute or two."));
            Run<bool>(Setup.InstallPython, delegate(bool done)
            {
                if (done) Prepare();
                else Failed(T("Python kurulamadı. Python 3.12'yi python.org adresinden kurup yeniden dene.",
                              "Python could not be installed. Install Python 3.12 from python.org and try again."));
            }, Failed);
        }, T("Vazgeç", "Cancel"), Close);
        if (Setup.Passive) onGo();
    }

    void ShowPlan(Dictionary<string, object> plan)
    {
        bool ok = (bool)plan["ok"];
        title.Text = T("Bilgisayarına uygun plan", "The plan for your computer");
        body.Text = plan["machine"] + "\n" + T("Dil modeli: ", "Language model: ") + plan["model"];
        rows.Items.Clear();
        foreach (IList item in (IList)plan["downloads"])
            rows.Items.Add(new Row { Left = (string)item[0], Right = (string)item[1] });
        rows.Fit();
        status.Text = plan["total"] + "\n" + T("İndirmeler yayıncılarının sitelerinden gelir ve onların lisanslarına tabidir.",
                                               "Downloads come from their publishers and are under their licences.");
        note.Text = string.Join("\n", ((IList)plan["notes"]).Cast<string>());
        Lay("plan", 1, title, body, rows, status, note);
        if (ok) Buttons(update ? T("Güncelle", "Update") : T("İndir ve kur", "Download, install"), Install, T("Vazgeç", "Cancel"), Close);
        else Buttons(T("Yeniden bak", "Check again"), Prepare, T("Vazgeç", "Cancel"), Close);
        if (Setup.Passive) { if (ok) Install(); else Failed(note.Text); }
    }

    void Install()
    {
        stopped = fresh = false;
        step = 0;
        details.Clear();
        rows.Items.Clear();
        rows.Fit();
        title.Text = T("Halcyon kuruluyor", "Installing Halcyon");
        status.Text = T("Hazırlanıyor...", "Getting ready...");
        bar.Share = -1;
        InstallPage(false);
        SetThreadExecutionState(0x80000001);          // the computer does not go to sleep meanwhile
        Run<int>(delegate { return Setup.RunSteps(delegate(Dictionary<string, object> told) { Tell(delegate { Told(told); }); }); },
            delegate(int code)
            {
                SetThreadExecutionState(0x80000000);
                if (code == 0) Done();
                else if (stopped) Failed(T("İnenler duruyor: yeniden denersen kaldığı yerden sürer.",
                                           "What was downloaded is kept: trying again goes on from there."));
                else Failed(null);
            }, Failed);
    }

    void InstallPage(bool showDetails)
    {
        if (showDetails) Lay("details", 2, title, bar, status, details);
        else Lay("install", 2, title, bar, status, rows);
        Buttons(null, null, T("Durdur", "Stop"), AskToStop, showDetails ? T("Adımlar", "Steps") : T("Ayrıntılar", "Details"),
                delegate { InstallPage(!showDetails); });
        if (showDetails) { details.SelectionStart = details.TextLength; details.ScrollToCaret(); }
    }

    void Told(Dictionary<string, object> told)
    {
        string kind = (string)told["type"];
        if (kind == "steps")
        {
            foreach (string one in (IList)told["titles"]) rows.Items.Add(new Row { Mark = "wait", Left = one });
            rows.Fit();
        }
        else if (kind == "step")
        {
            step = (int)told["n"];
            Row row = rows.Items[step - 1];
            row.Mark = (string)told["state"];
            row.Right = row.Mark == "skip" ? T("zaten hazır", "already there") : null;
            rows.Fit();
            Progress(0, 0);
            if (row.Mark == "run") Picture();
        }
        else if (kind == "progress") Progress(Convert.ToDouble(told["done"]), Convert.ToDouble(told["total"]));
        else if (kind == "line") Line((string)told["text"]);
    }

    void Line(string words)
    {
        if (details.TextLength > 200000) details.Clear();
        details.AppendText(words + "\r\n");
    }

    void Progress(double done, double total)
    {
        string head = rows.Items.Count == 0 ? "" : T("Adım ", "Step ") + step + " / " + rows.Items.Count;
        if (total <= 0) { pace.Clear(); timed = false; bar.Share = -1; status.Text = head; return; }
        DateTime now = DateTime.UtcNow;
        if (pace.Count > 0 && done < pace[pace.Count - 1].Value) pace.Clear();       // another file
        pace.Add(new KeyValuePair<DateTime, double>(now, done));
        while (pace.Count > 2 && (now - pace[0].Key).TotalSeconds > 15) pace.RemoveAt(0);
        double seconds = (now - pace[0].Key).TotalSeconds, speed = seconds > 2 ? (done - pace[0].Value) / seconds : 0;
        bar.Share = done / total;
        string words = head + "  ·  " + Amount(done) + " / " + Amount(total);
        if (speed > 1000)
            words += "  ·  " + Amount(speed) + T("/sn", "/s") + "  ·  " + TimeLeft((total - done) / speed);
        status.Text = words;
        if (speed > 1000 && !timed) { timed = true; Picture(); }
    }

    static string Amount(double bytes) { return bytes >= 1e9 ? (bytes / 1e9).ToString("0.00") + " GB" : (bytes / 1e6).ToString("0.0") + " MB"; }

    static string TimeLeft(double seconds)
    {
        if (seconds < 60) return T("bir dakikadan az kaldı", "less than a minute left");
        int minutes = (int)Math.Ceiling(seconds / 60);
        return minutes < 100 ? T("yaklaşık " + minutes + " dk kaldı", "about " + minutes + " min left")
                             : T("yaklaşık " + (minutes + 30) / 60 + " saat kaldı", "about " + (minutes + 30) / 60 + " hours left");
    }

    bool AgreedToStop()
    {
        return MessageBox.Show(this, T("Kurulum durdurulsun mu?\n\nİnenler duruyor: yeniden başlatırsan kaldığı yerden sürer.",
                                       "Stop the installation?\n\nWhat was downloaded is kept: starting again goes on from there."),
                               "Halcyon", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.Yes;
    }

    void AskToStop()
    {
        if (!AgreedToStop() || !Installing) return;      // it may have finished while the question was open
        stopped = true;
        back.Enabled = false;
        Run<bool>(delegate { Setup.StopSteps(); return true; }, delegate { back.Enabled = true; }, delegate { back.Enabled = true; });
    }

    bool Installing { get { return page == "install" || page == "details"; } }

    void Failed(string problem)
    {
        SetThreadExecutionState(0x80000000);
        Row at = rows.Items.FirstOrDefault(r => r.Mark == "failed");
        title.Text = stopped ? T("Kurulum durdu", "Setup was stopped") : T("Kurulum tamamlanamadı", "Setup could not finish");
        body.Text = problem ?? (T("Şu adımda durdu: ", "It stopped at this step: ") + (at == null ? T("hazırlık", "getting ready") : at.Left) + "\n"
            + T("Sebebi çoğunlukla internet bağlantısıdır. Yeniden denersen biten adımlar atlanır.",
                "Most often the reason is the internet connection. Trying again skips the finished steps."));
        if (details.TextLength == 0) Lay("failed", 2, title, body); else Lay("failed", 2, title, body, details);
        string log = Path.Combine(Setup.Folder, "install.log");
        Buttons(T("Yeniden dene", "Try again"), Prepare, T("Kapat", "Close"), Close,
                File.Exists(log) ? T("Günlüğü aç", "Open the log") : null, delegate { Process.Start(log); });
        if (Setup.Passive) { Setup.Print(title.Text + "\n" + body.Text); Finish(1); }
    }

    void Done()
    {
        Code = 0;
        title.Text = T("Halcyon hazır", "Halcyon is ready");
        body.Text = T("Başlat menüsünde ve masaüstünde \"Halcyon\" kısayolu var.\n\nMikrofon yalnızca düğmesine bastığında açılır. Bir dosyayı değiştirmeden önce sana sorar.\n\nKaldırmak için: Ayarlar > Uygulamalar > Halcyon.",
                      "There is a \"Halcyon\" shortcut in the Start menu and on the desktop.\n\nThe microphone opens only when you press its button. Halcyon asks before it changes a file.\n\nTo remove it: Settings > Apps > Halcyon.");
        open.Text = T("Halcyon'u şimdi aç", "Open Halcyon now");
        Lay("done", 3, title, body, open);
        Buttons(T("Bitir", "Finish"), delegate { if (open.Checked && !Setup.Passive) Setup.OpenHalcyon(); Finish(0); }, null, null);
        Action end = delegate { if (Setup.Passive) Finish(0); };
        Run<bool>(delegate { Setup.NoteSize(); if (Setup.Passive) Thread.Sleep(1000); return true; }, delegate { end(); }, delegate { end(); });
    }

    void Finish(int code)
    {
        Code = code;
        page = "over";
        Close();
    }

    // -------------------------------------------------------------- uninstall

    void AskToRemove()
    {
        title.Text = T("Halcyon kaldırılsın mı?", "Remove Halcyon?");
        body.Text = T("Programın dosyaları, Python ortamı, sesler ve kısayollar silinir.\n\nSohbetlerin, hatırladıkları ve Ollama modelleri silinmez.",
                      "The program's files, its Python environment, the voices and the shortcuts are deleted.\n\nYour chats, what it remembers and the Ollama models are kept.");
        where.Text = Setup.Folder;
        Lay("remove", 0, title, body, where);
        Buttons(T("Kaldır", "Remove"), delegate
        {
            Busy("removing", 0, T("Kaldırılıyor", "Removing"), T("Bir dakika kadar sürebilir.", "This can take up to a minute."));
            Run<string>(Setup.RemoveAll, Removed, delegate(string problem)
            {
                title.Text = T("Kaldırılamadı", "It could not be removed");
                body.Text = problem;
                Lay("remove-failed", 0, title, body);
                Buttons(T("Yeniden dene", "Try again"), AskToRemove, T("Kapat", "Close"), Close);
                if (Setup.Passive) { Setup.Print(problem); Finish(1); }
            });
        }, T("Vazgeç", "Cancel"), Close);
        ActiveControl = back;
    }

    void Removed(string kept)
    {
        Code = 0;
        title.Text = T("Halcyon kaldırıldı", "Halcyon was removed");
        body.Text = kept;
        Lay("removed", 0, title, body);
        Buttons(T("Kapat", "Close"), Close, null, null);
        if (Setup.Passive) Finish(0);
    }

    // ------------------------------------------------------------------ rest

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (page == "over") return;
        if (e.CloseReason != CloseReason.UserClosing) { if (Installing) Setup.StopSteps(); return; }      // Windows is closing
        if (page == "looking" || page == "python-busy" || page == "removing") e.Cancel = true;      // seconds, and half a job is worse
        else if (Installing) { if (AgreedToStop()) { stopped = true; Setup.StopSteps(); } else e.Cancel = true; }
        else if (fresh)      // a first installation given up before any download leaves nothing behind
        {
            e.Cancel = true;
            Busy("removing", 1, T("Geri alınıyor", "Undoing"), "");
            Run<string>(Setup.RemoveAll, delegate { Finish(1); }, delegate { Finish(1); });
        }
    }

    void Picture()
    {
        if (string.IsNullOrEmpty(shots)) return;
        System.Windows.Forms.Timer soon = new System.Windows.Forms.Timer();
        string name = page;
        soon.Interval = 300;
        soon.Tick += delegate
        {
            soon.Dispose();
            if (IsDisposed || page != name) return;
            using (Bitmap all = new Bitmap(Width, Height))
            {
                DrawToBitmap(all, new Rectangle(0, 0, Width, Height));
                all.Save(Path.Combine(shots, (++shot).ToString("00") + "-" + name + ".png"), ImageFormat.Png);
            }
        };
        soon.Start();
    }
}
