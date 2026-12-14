// Aero7 Win7 Reference VM Oracle Utility (Static + Dynamic + UxTheme + Optical Calibration)
// Compiles cleanly with Win7 built-in csc.exe (.NET 2.0 / 3.5 / 4.x), zero third-party deps.
//
// Commands:
//   uxtheme   <out_json>
//   inspect   <out_json>
//   scene     <scene_name> <out_dir> [extra...]
//   motion    <scene_name> <out_dir> <roi_x> <roi_y> <roi_w> <roi_h> <duration_ms> <trigger_delay_ms> [extra...]
//   calibrate <out_dir>

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Aero7Win7Oracle
{
    internal static class Native
    {
        public const int SRCCOPY = 0x00CC0020;
        public const int CAPTUREBLT = 0x40000000;
        public const int LOGPIXELSX = 88;
        public const int LOGPIXELSY = 90;

        public const int DWMWA_NCRENDERING_ENABLED = 1;
        public const int DWMWA_CAPTION_BUTTON_BOUNDS = 5;
        public const int DWMWA_EXTENDED_FRAME_BOUNDS = 9;

        public const int TMT_ANIMATIONDURATION = 5006;
        public const int TMT_TRANSITIONDURATIONS = 6000;

        public const uint INPUT_MOUSE = 0;
        public const uint INPUT_KEYBOARD = 1;
        public const uint KEYEVENTF_KEYUP = 0x0002;
        public const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
        public const uint MOUSEEVENTF_MOVE = 0x0001;
        public const uint MOUSEEVENTF_LEFTDOWN = 0x0002;
        public const uint MOUSEEVENTF_LEFTUP = 0x0004;
        public const uint MOUSEEVENTF_RIGHTDOWN = 0x0008;
        public const uint MOUSEEVENTF_RIGHTUP = 0x0010;
        public const uint MOUSEEVENTF_ABSOLUTE = 0x8000;
        public const uint MOUSEEVENTF_VIRTUALDESK = 0x4000;

        public const ushort VK_ESCAPE = 0x1B;
        public const ushort VK_TAB = 0x09;
        public const ushort VK_RETURN = 0x0D;
        public const ushort VK_SPACE = 0x20;
        public const ushort VK_CONTROL = 0x11;
        public const ushort VK_MENU = 0x12; // Alt
        public const ushort VK_SHIFT = 0x10;
        public const ushort VK_LWIN = 0x5B;
        public const ushort VK_LEFT = 0x25;
        public const ushort VK_UP = 0x26;
        public const ushort VK_RIGHT = 0x27;
        public const ushort VK_DOWN = 0x28;
        public const ushort VK_F4 = 0x73;

        [StructLayout(LayoutKind.Sequential)]
        public struct RECT
        {
            public int Left;
            public int Top;
            public int Right;
            public int Bottom;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct POINT
        {
            public int X;
            public int Y;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct MARGINS
        {
            public int Left;
            public int Right;
            public int Top;
            public int Bottom;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct ANIMATIONINFO
        {
            public uint cbSize;
            public int iMinAnimate;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct MOUSEINPUT
        {
            public int dx;
            public int dy;
            public uint mouseData;
            public uint dwFlags;
            public uint time;
            public IntPtr dwExtraInfo;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct KEYBDINPUT
        {
            public ushort wVk;
            public ushort wScan;
            public uint dwFlags;
            public uint time;
            public IntPtr dwExtraInfo;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct HARDWAREINPUT
        {
            public uint uMsg;
            public ushort wParamL;
            public ushort wParamH;
        }

        [StructLayout(LayoutKind.Explicit)]
        public struct INPUTUNION
        {
            [FieldOffset(0)] public MOUSEINPUT mi;
            [FieldOffset(0)] public KEYBDINPUT ki;
            [FieldOffset(0)] public HARDWAREINPUT hi;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct INPUT
        {
            public uint type;
            public INPUTUNION u;
        }

        public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

        [DllImport("user32.dll")]
        public static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")]
        public static extern IntPtr GetDC(IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);

        [DllImport("gdi32.dll")]
        public static extern IntPtr CreateCompatibleDC(IntPtr hdc);

        [DllImport("gdi32.dll")]
        public static extern bool DeleteDC(IntPtr hdc);

        [DllImport("gdi32.dll")]
        public static extern IntPtr CreateCompatibleBitmap(IntPtr hdc, int nWidth, int nHeight);

        [DllImport("gdi32.dll")]
        public static extern IntPtr SelectObject(IntPtr hdc, IntPtr hgdiobj);

        [DllImport("gdi32.dll")]
        public static extern bool DeleteObject(IntPtr hObject);

        [DllImport("gdi32.dll")]
        public static extern bool BitBlt(IntPtr hdcDest, int nXDest, int nYDest, int nWidth, int nHeight,
            IntPtr hdcSrc, int nXSrc, int nYSrc, int dwRop);

        [DllImport("gdi32.dll")]
        public static extern int GetDeviceCaps(IntPtr hdc, int nIndex);

        [DllImport("user32.dll")]
        public static extern int GetSystemMetrics(int nIndex);

        [DllImport("user32.dll")]
        public static extern uint GetCaretBlinkTime();

        [DllImport("user32.dll")]
        public static extern uint GetDoubleClickTime();

        [DllImport("user32.dll")]
        public static extern bool SystemParametersInfo(uint uiAction, uint uiParam, ref bool pvParam, uint fWinIni);

        [DllImport("user32.dll", EntryPoint = "SystemParametersInfo")]
        public static extern bool SystemParametersInfoUInt(uint uiAction, uint uiParam, ref uint pvParam, uint fWinIni);

        [DllImport("user32.dll", EntryPoint = "SystemParametersInfo")]
        public static extern bool SystemParametersInfoAnim(uint uiAction, uint uiParam, ref ANIMATIONINFO pvParam, uint fWinIni);

        [DllImport("user32.dll")]
        public static extern IntPtr GetForegroundWindow();

        [DllImport("user32.dll")]
        public static extern bool IsWindowVisible(IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern bool IsIconic(IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern bool IsZoomed(IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern IntPtr FindWindow(string lpClassName, string lpWindowName);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern IntPtr FindWindowEx(IntPtr hwndParent, IntPtr hwndChildAfter, string lpszClass, string lpszWindow);

        [DllImport("user32.dll")]
        public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

        [DllImport("user32.dll")]
        public static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);

        [DllImport("user32.dll")]
        public static extern bool ClientToScreen(IntPtr hWnd, ref POINT lpPoint);

        [DllImport("user32.dll")]
        public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

        [DllImport("user32.dll")]
        public static extern uint SendInput(uint nInputs, INPUT[] pInputs, int cbSize);

        [DllImport("user32.dll")]
        public static extern bool SetCursorPos(int X, int Y);

        [DllImport("user32.dll")]
        public static extern bool SetForegroundWindow(IntPtr hWnd);

        [DllImport("dwmapi.dll")]
        public static extern int DwmIsCompositionEnabled(out bool pfEnabled);

        [DllImport("dwmapi.dll")]
        public static extern int DwmGetColorizationColor(out uint pcrColorization, out bool pfOpaqueBlend);

        [DllImport("dwmapi.dll")]
        public static extern int DwmGetWindowAttribute(IntPtr hwnd, int dwAttribute, out RECT pvAttribute, int cbAttribute);

        [DllImport("dwmapi.dll")]
        public static extern int DwmExtendFrameIntoClientArea(IntPtr hWnd, ref MARGINS pMarInset);

        [DllImport("uxtheme.dll", CharSet = CharSet.Unicode)]
        public static extern IntPtr OpenThemeData(IntPtr hwnd, string pszClassList);

        [DllImport("uxtheme.dll")]
        public static extern int CloseThemeData(IntPtr hTheme);

        [DllImport("uxtheme.dll")]
        public static extern int GetThemeTransitionDuration(IntPtr hTheme, int iPartId, int iStateIdFrom,
            int iStateIdTo, int iPropId, out uint pdwDuration);

        [DllImport("uxtheme.dll")]
        public static extern int GetThemeInt(IntPtr hTheme, int iPartId, int iStateId, int iPropId, out int piVal);

        [DllImport("uxtheme.dll")]
        public static extern int GetThemeColor(IntPtr hTheme, int iPartId, int iStateId, int iPropId, out uint pColor);

        [DllImport("uxtheme.dll")]
        public static extern int GetThemeMargins(IntPtr hTheme, IntPtr hdc, int iPartId, int iStateId, int iPropId,
            IntPtr prc, out MARGINS pMargins);
    }

    internal static class JsonOut
    {
        public static string Escape(string s)
        {
            if (s == null) return "null";
            StringBuilder sb = new StringBuilder(s.Length + 8);
            sb.Append('"');
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\b': sb.Append("\\b"); break;
                    case '\f': sb.Append("\\f"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 32)
                            sb.AppendFormat(CultureInfo.InvariantCulture, "\\u{0:x4}", (int)c);
                        else
                            sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
            return sb.ToString();
        }

        public static string Serialize(object obj, int indent)
        {
            if (obj == null) return "null";
            if (obj is bool) return ((bool)obj) ? "true" : "false";
            if (obj is int || obj is uint || obj is long || obj is ulong || obj is short || obj is byte)
                return Convert.ToString(obj, CultureInfo.InvariantCulture);
            if (obj is double)
                return ((double)obj).ToString("0.###", CultureInfo.InvariantCulture);
            if (obj is float)
                return ((float)obj).ToString("0.###", CultureInfo.InvariantCulture);
            if (obj is string)
                return Escape((string)obj);

            string pad = new string(' ', indent * 2);
            string padNext = new string(' ', (indent + 1) * 2);

            IDictionary<string, object> dict = obj as IDictionary<string, object>;
            if (dict != null)
            {
                if (dict.Count == 0) return "{}";
                StringBuilder sb = new StringBuilder();
                sb.Append("{\n");
                int idx = 0;
                foreach (KeyValuePair<string, object> kv in dict)
                {
                    if (idx++ > 0) sb.Append(",\n");
                    sb.Append(padNext).Append(Escape(kv.Key)).Append(": ");
                    sb.Append(Serialize(kv.Value, indent + 1));
                }
                sb.Append('\n').Append(pad).Append('}');
                return sb.ToString();
            }

            System.Collections.IEnumerable list = obj as System.Collections.IEnumerable;
            if (list != null)
            {
                List<string> items = new List<string>();
                foreach (object item in list)
                    items.Add(Serialize(item, indent + 1));
                if (items.Count == 0) return "[]";
                StringBuilder sb = new StringBuilder();
                sb.Append("[\n");
                for (int i = 0; i < items.Count; i++)
                {
                    if (i > 0) sb.Append(",\n");
                    sb.Append(padNext).Append(items[i]);
                }
                sb.Append('\n').Append(pad).Append(']');
                return sb.ToString();
            }

            return Escape(obj.ToString());
        }

        public static void WriteJson(string path, object obj)
        {
            string dir = Path.GetDirectoryName(path);
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                Directory.CreateDirectory(dir);
            File.WriteAllText(path, Serialize(obj, 0) + "\n", new UTF8Encoding(false));
        }
    }

    internal static class TarPacker
    {
        public static void PackDirectory(string srcDir, string tarPath)
        {
            string parent = Path.GetDirectoryName(tarPath);
            if (!string.IsNullOrEmpty(parent) && !Directory.Exists(parent))
                Directory.CreateDirectory(parent);

            string[] files = Directory.GetFiles(srcDir);
            Array.Sort(files, StringComparer.OrdinalIgnoreCase);

            using (FileStream fs = new FileStream(tarPath, FileMode.Create, FileAccess.Write))
            {
                byte[] zeroBlock = new byte[512];
                for (int idx = 0; idx < files.Length; idx++)
                {
                    string f = files[idx];
                    string name = Path.GetFileName(f);
                    byte[] payload = File.ReadAllBytes(f);
                    byte[] hdr = new byte[512];

                    byte[] nameBytes = Encoding.UTF8.GetBytes(name);
                    int nLen = Math.Min(99, nameBytes.Length);
                    Array.Copy(nameBytes, 0, hdr, 0, nLen);

                    WriteOctal(hdr, 100, 8, 0644);
                    WriteOctal(hdr, 108, 8, 0);
                    WriteOctal(hdr, 116, 8, 0);
                    WriteOctal(hdr, 124, 12, payload.Length);
                    WriteOctal(hdr, 136, 12, 1700000000);
                    for (int k = 148; k < 156; k++) hdr[k] = (byte)' ';
                    hdr[156] = (byte)'0';
                    byte[] ustar = Encoding.ASCII.GetBytes("ustar\000");
                    Array.Copy(ustar, 0, hdr, 257, Math.Min(8, ustar.Length));

                    long sum = 0;
                    for (int k = 0; k < 512; k++) sum += hdr[k];
                    WriteOctal(hdr, 148, 7, sum);
                    hdr[155] = (byte)' ';

                    fs.Write(hdr, 0, 512);
                    if (payload.Length > 0)
                    {
                        fs.Write(payload, 0, payload.Length);
                        int rem = payload.Length % 512;
                        if (rem != 0) fs.Write(zeroBlock, 0, 512 - rem);
                    }
                }
                fs.Write(zeroBlock, 0, 512);
                fs.Write(zeroBlock, 0, 512);
            }
        }

        private static void WriteOctal(byte[] buf, int offset, int width, long value)
        {
            string s = Convert.ToString(value, 8);
            int pad = width - 1 - s.Length;
            if (pad < 0) pad = 0;
            for (int i = 0; i < pad; i++) buf[offset + i] = (byte)'0';
            for (int i = 0; i < s.Length && (pad + i) < (width - 1); i++)
                buf[offset + pad + i] = (byte)s[i];
            buf[offset + width - 1] = 0;
        }
    }

    internal static class InputHelper
    {
        public static void KeyDown(ushort vk, bool extended)
        {
            Native.INPUT[] inp = new Native.INPUT[1];
            inp[0].type = Native.INPUT_KEYBOARD;
            inp[0].u.ki.wVk = vk;
            inp[0].u.ki.dwFlags = extended ? Native.KEYEVENTF_EXTENDEDKEY : 0;
            Native.SendInput(1, inp, Marshal.SizeOf(typeof(Native.INPUT)));
        }

        public static void KeyUp(ushort vk, bool extended)
        {
            Native.INPUT[] inp = new Native.INPUT[1];
            inp[0].type = Native.INPUT_KEYBOARD;
            inp[0].u.ki.wVk = vk;
            inp[0].u.ki.dwFlags = Native.KEYEVENTF_KEYUP | (extended ? Native.KEYEVENTF_EXTENDEDKEY : 0);
            Native.SendInput(1, inp, Marshal.SizeOf(typeof(Native.INPUT)));
        }

        public static void SendChord(ushort[] keys, int holdMs)
        {
            for (int i = 0; i < keys.Length; i++)
            {
                bool ext = IsExtendedKey(keys[i]);
                KeyDown(keys[i], ext);
                Thread.Sleep(25);
            }
            if (holdMs > 0) Thread.Sleep(holdMs);
            for (int i = keys.Length - 1; i >= 0; i--)
            {
                bool ext = IsExtendedKey(keys[i]);
                KeyUp(keys[i], ext);
                Thread.Sleep(25);
            }
        }

        private static bool IsExtendedKey(ushort vk)
        {
            return vk == Native.VK_LWIN || vk == Native.VK_LEFT || vk == Native.VK_UP ||
                   vk == Native.VK_RIGHT || vk == Native.VK_DOWN;
        }

        public static void MoveMouse(int x, int y)
        {
            int sw = Native.GetSystemMetrics(0);
            int sh = Native.GetSystemMetrics(1);
            if (sw <= 1) sw = 2560;
            if (sh <= 1) sh = 1440;
            int ax = (int)Math.Round(x * 65535.0 / (sw - 1));
            int ay = (int)Math.Round(y * 65535.0 / (sh - 1));
            Native.INPUT[] inp = new Native.INPUT[1];
            inp[0].type = Native.INPUT_MOUSE;
            inp[0].u.mi.dx = ax;
            inp[0].u.mi.dy = ay;
            inp[0].u.mi.dwFlags = Native.MOUSEEVENTF_MOVE | Native.MOUSEEVENTF_ABSOLUTE;
            Native.SendInput(1, inp, Marshal.SizeOf(typeof(Native.INPUT)));
            Native.SetCursorPos(x, y);
        }

        public static void ClickMouse(int x, int y, bool rightButton)
        {
            MoveMouse(x, y);
            Thread.Sleep(40);
            Native.INPUT[] inp = new Native.INPUT[2];
            inp[0].type = Native.INPUT_MOUSE;
            inp[0].u.mi.dwFlags = rightButton ? Native.MOUSEEVENTF_RIGHTDOWN : Native.MOUSEEVENTF_LEFTDOWN;
            inp[1].type = Native.INPUT_MOUSE;
            inp[1].u.mi.dwFlags = rightButton ? Native.MOUSEEVENTF_RIGHTUP : Native.MOUSEEVENTF_LEFTUP;
            Native.SendInput(2, inp, Marshal.SizeOf(typeof(Native.INPUT)));
        }

        public static void DragMouse(int x1, int y1, int x2, int y2, int steps, int stepMs)
        {
            MoveMouse(x1, y1);
            Thread.Sleep(40);
            Native.INPUT[] down = new Native.INPUT[1];
            down[0].type = Native.INPUT_MOUSE;
            down[0].u.mi.dwFlags = Native.MOUSEEVENTF_LEFTDOWN;
            Native.SendInput(1, down, Marshal.SizeOf(typeof(Native.INPUT)));
            Thread.Sleep(40);
            if (steps < 2) steps = 2;
            for (int i = 1; i <= steps; i++)
            {
                int cx = x1 + (int)Math.Round((x2 - x1) * (double)i / steps);
                int cy = y1 + (int)Math.Round((y2 - y1) * (double)i / steps);
                MoveMouse(cx, cy);
                Thread.Sleep(stepMs);
            }
            Native.INPUT[] up = new Native.INPUT[1];
            up[0].type = Native.INPUT_MOUSE;
            up[0].u.mi.dwFlags = Native.MOUSEEVENTF_LEFTUP;
            Native.SendInput(1, up, Marshal.SizeOf(typeof(Native.INPUT)));
        }

        public static ushort ParseKeyToken(string tok)
        {
            string u = tok.Trim().ToUpperInvariant();
            if (u == "WIN" || u == "LWIN" || u == "SUPER") return Native.VK_LWIN;
            if (u == "CTRL" || u == "CONTROL") return Native.VK_CONTROL;
            if (u == "ALT") return Native.VK_MENU;
            if (u == "SHIFT") return Native.VK_SHIFT;
            if (u == "TAB") return Native.VK_TAB;
            if (u == "ESC" || u == "ESCAPE") return Native.VK_ESCAPE;
            if (u == "ENTER" || u == "RETURN") return Native.VK_RETURN;
            if (u == "SPACE") return Native.VK_SPACE;
            if (u == "LEFT") return Native.VK_LEFT;
            if (u == "UP") return Native.VK_UP;
            if (u == "RIGHT") return Native.VK_RIGHT;
            if (u == "DOWN") return Native.VK_DOWN;
            if (u == "F4") return Native.VK_F4;
            if (u.Length == 1 && ((u[0] >= 'A' && u[0] <= 'Z') || (u[0] >= '0' && u[0] <= '9')))
                return (ushort)u[0];
            return 0;
        }
    }

    internal static class ScreenCapture
    {
        public static void CaptureRectToPng(int x, int y, int w, int h, string outPath)
        {
            string dir = Path.GetDirectoryName(outPath);
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                Directory.CreateDirectory(dir);

            IntPtr hdcSrc = Native.GetDC(IntPtr.Zero);
            IntPtr hdcDest = Native.CreateCompatibleDC(hdcSrc);
            IntPtr hBmp = Native.CreateCompatibleBitmap(hdcSrc, w, h);
            IntPtr hOld = Native.SelectObject(hdcDest, hBmp);
            try
            {
                Native.BitBlt(hdcDest, 0, 0, w, h, hdcSrc, x, y, Native.SRCCOPY | Native.CAPTUREBLT);
                using (Bitmap bmp = Image.FromHbitmap(hBmp))
                {
                    bmp.Save(outPath, ImageFormat.Png);
                }
            }
            finally
            {
                Native.SelectObject(hdcDest, hOld);
                Native.DeleteObject(hBmp);
                Native.DeleteDC(hdcDest);
                Native.ReleaseDC(IntPtr.Zero, hdcSrc);
            }
        }

        public static void CaptureFullScreen(string outPath)
        {
            int sw = Native.GetSystemMetrics(0);
            int sh = Native.GetSystemMetrics(1);
            CaptureRectToPng(0, 0, sw, sh, outPath);
        }
    }

    internal class CalibBgForm : Form
    {
        public int HalfW;
        public int HalfH;
        public int StepX;

        public CalibBgForm(int x, int y, int w, int h)
        {
            this.FormBorderStyle = FormBorderStyle.None;
            this.StartPosition = FormStartPosition.Manual;
            this.Bounds = new Rectangle(x, y, w, h);
            this.ShowInTaskbar = false;
            this.TopMost = false;
            this.DoubleBuffered = true;
            this.HalfW = w / 2;
            this.HalfH = h / 2;
            this.StepX = w / 4;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            int w = this.ClientSize.Width;
            int h = this.ClientSize.Height;
            int hw = w / 2;
            int hh = h / 2;

            // Top-left: pure black (#000000), Top-right: pure white (#FFFFFF)
            g.FillRectangle(Brushes.Black, 0, 0, hw, hh);
            g.FillRectangle(Brushes.White, hw, 0, w - hw, hh);

            // Bottom-left: sharp vertical 1px black|white step at x = w/4 for PSF/blur sigma inversion
            int stepX = hw / 2;
            g.FillRectangle(Brushes.Black, 0, hh, stepX, h - hh);
            g.FillRectangle(Brushes.White, stepX, hh, hw - stepX, h - hh);

            // Bottom-right: RGB color verification swatches (mid-gray, pure red, pure green, pure blue)
            int rw = (w - hw) / 3;
            g.FillRectangle(new SolidBrush(Color.FromArgb(200, 40, 40)), hw, hh, rw, h - hh);
            g.FillRectangle(new SolidBrush(Color.FromArgb(40, 180, 60)), hw + rw, hh, rw, h - hh);
            g.FillRectangle(new SolidBrush(Color.FromArgb(40, 100, 220)), hw + rw * 2, hh, w - (hw + rw * 2), h - hh);
        }
    }

    internal class CalibGlassForm : Form
    {
        public CalibGlassForm(int x, int y, int w, int h)
        {
            this.Text = "Aero7 Calibration Glass";
            this.StartPosition = FormStartPosition.Manual;
            this.Bounds = new Rectangle(x, y, w, h);
            this.BackColor = Color.Black;
            this.ShowInTaskbar = false;
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            Native.MARGINS m = new Native.MARGINS();
            m.Left = -1;
            m.Right = -1;
            m.Top = -1;
            m.Bottom = -1;
            Native.DwmExtendFrameIntoClientArea(this.Handle, ref m);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.Clear(Color.Black);
        }
    }

    internal static class Program
    {
        private static Dictionary<string, object> RectToDict(Native.RECT r)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["left"] = r.Left;
            d["top"] = r.Top;
            d["right"] = r.Right;
            d["bottom"] = r.Bottom;
            d["width"] = r.Right - r.Left;
            d["height"] = r.Bottom - r.Top;
            return d;
        }

        private static Dictionary<string, object> InspectWindow(IntPtr hwnd)
        {
            Dictionary<string, object> info = new Dictionary<string, object>();
            info["hwnd"] = string.Format("0x{0:X}", hwnd.ToInt64());

            StringBuilder title = new StringBuilder(256);
            Native.GetWindowText(hwnd, title, title.Capacity);
            info["title"] = title.ToString();

            StringBuilder cls = new StringBuilder(128);
            Native.GetClassName(hwnd, cls, cls.Capacity);
            info["class_name"] = cls.ToString();

            uint pid;
            Native.GetWindowThreadProcessId(hwnd, out pid);
            info["pid"] = pid;
            try
            {
                Process p = Process.GetProcessById((int)pid);
                info["process"] = p.ProcessName;
            }
            catch
            {
                info["process"] = "";
            }

            info["visible"] = Native.IsWindowVisible(hwnd);
            info["minimized"] = Native.IsIconic(hwnd);
            info["maximized"] = Native.IsZoomed(hwnd);

            Native.RECT wr;
            if (Native.GetWindowRect(hwnd, out wr))
                info["window_rect"] = RectToDict(wr);

            Native.RECT cr;
            if (Native.GetClientRect(hwnd, out cr))
            {
                Native.POINT pt = new Native.POINT();
                pt.X = 0;
                pt.Y = 0;
                Native.ClientToScreen(hwnd, ref pt);
                Native.RECT scr = new Native.RECT();
                scr.Left = pt.X;
                scr.Top = pt.Y;
                scr.Right = pt.X + (cr.Right - cr.Left);
                scr.Bottom = pt.Y + (cr.Bottom - cr.Top);
                info["client_rect"] = RectToDict(scr);
            }

            Native.RECT ext;
            if (Native.DwmGetWindowAttribute(hwnd, Native.DWMWA_EXTENDED_FRAME_BOUNDS, out ext, Marshal.SizeOf(typeof(Native.RECT))) == 0)
                info["dwm_extended_frame_bounds"] = RectToDict(ext);

            Native.RECT cap;
            if (Native.DwmGetWindowAttribute(hwnd, Native.DWMWA_CAPTION_BUTTON_BOUNDS, out cap, Marshal.SizeOf(typeof(Native.RECT))) == 0)
                info["dwm_caption_button_bounds"] = RectToDict(cap);

            return info;
        }

        private static Dictionary<string, object> CollectInspectSnapshot()
        {
            Dictionary<string, object> root = new Dictionary<string, object>();
            IntPtr hdc = Native.GetDC(IntPtr.Zero);
            int dpiX = Native.GetDeviceCaps(hdc, Native.LOGPIXELSX);
            int dpiY = Native.GetDeviceCaps(hdc, Native.LOGPIXELSY);
            Native.ReleaseDC(IntPtr.Zero, hdc);

            root["screen_width"] = Native.GetSystemMetrics(0);
            root["screen_height"] = Native.GetSystemMetrics(1);
            root["dpi_x"] = dpiX;
            root["dpi_y"] = dpiY;
            root["scale_pct"] = (int)Math.Round(dpiX * 100.0 / 96.0);

            IntPtr fg = Native.GetForegroundWindow();
            if (fg != IntPtr.Zero)
                root["foreground_window"] = InspectWindow(fg);

            IntPtr tray = Native.FindWindow("Shell_TrayWnd", null);
            if (tray != IntPtr.Zero)
            {
                Dictionary<string, object> trayInfo = InspectWindow(tray);
                IntPtr notify = Native.FindWindowEx(tray, IntPtr.Zero, "TrayNotifyWnd", null);
                if (notify != IntPtr.Zero)
                {
                    Native.RECT nr;
                    if (Native.GetWindowRect(notify, out nr))
                        trayInfo["tray_notify_rect"] = RectToDict(nr);
                }
                IntPtr startBtn = Native.FindWindow("Button", "Start");
                if (startBtn == IntPtr.Zero)
                    startBtn = Native.FindWindow("Button", "\u5f00\u59cb");
                if (startBtn != IntPtr.Zero)
                {
                    Native.RECT sr;
                    if (Native.GetWindowRect(startBtn, out sr))
                        trayInfo["start_orb_rect"] = RectToDict(sr);
                }
                root["taskbar"] = trayInfo;
            }

            IntPtr startMenu = Native.FindWindow("DV2ControlHost", null);
            if (startMenu != IntPtr.Zero && Native.IsWindowVisible(startMenu))
                root["start_menu"] = InspectWindow(startMenu);

            List<object> topWindows = new List<object>();
            Native.EnumWindows(delegate(IntPtr hWnd, IntPtr lParam)
            {
                if (!Native.IsWindowVisible(hWnd)) return true;
                Native.RECT r;
                if (!Native.GetWindowRect(hWnd, out r)) return true;
                if ((r.Right - r.Left) < 40 || (r.Bottom - r.Top) < 30) return true;
                StringBuilder sb = new StringBuilder(128);
                Native.GetWindowText(hWnd, sb, sb.Capacity);
                if (sb.Length == 0) return true;
                topWindows.Add(InspectWindow(hWnd));
                return true;
            }, IntPtr.Zero);
            root["visible_windows"] = topWindows;
            return root;
        }

        private static bool GetSpiBool(uint action)
        {
            bool v = false;
            Native.SystemParametersInfo(action, 0, ref v, 0);
            return v;
        }

        private static uint GetSpiUInt(uint action)
        {
            uint v = 0;
            Native.SystemParametersInfoUInt(action, 0, ref v, 0);
            return v;
        }

        private static int RunUxTheme(string outJson)
        {
            Dictionary<string, object> root = new Dictionary<string, object>();
            root["os_version"] = Environment.OSVersion.VersionString;

            IntPtr hdc = Native.GetDC(IntPtr.Zero);
            int dpiX = Native.GetDeviceCaps(hdc, Native.LOGPIXELSX);
            int dpiY = Native.GetDeviceCaps(hdc, Native.LOGPIXELSY);
            Native.ReleaseDC(IntPtr.Zero, hdc);

            Dictionary<string, object> metrics = new Dictionary<string, object>();
            metrics["screen_width"] = Native.GetSystemMetrics(0);
            metrics["screen_height"] = Native.GetSystemMetrics(1);
            metrics["dpi_x"] = dpiX;
            metrics["dpi_y"] = dpiY;
            metrics["scale_pct"] = (int)Math.Round(dpiX * 100.0 / 96.0);
            metrics["sm_cycaption"] = Native.GetSystemMetrics(4);
            metrics["sm_cxsizeframe"] = Native.GetSystemMetrics(32);
            metrics["sm_cysizeframe"] = Native.GetSystemMetrics(33);
            metrics["sm_cxpaddedborder"] = Native.GetSystemMetrics(92);
            metrics["sm_cxicon"] = Native.GetSystemMetrics(11);
            metrics["sm_cyicon"] = Native.GetSystemMetrics(12);
            metrics["sm_cxsmicon"] = Native.GetSystemMetrics(49);
            metrics["sm_cysmicon"] = Native.GetSystemMetrics(50);
            metrics["sm_cxvscroll"] = Native.GetSystemMetrics(2);
            metrics["sm_cyhscroll"] = Native.GetSystemMetrics(3);
            metrics["sm_cymenu"] = Native.GetSystemMetrics(15);
            metrics["caret_blink_ms"] = Native.GetCaretBlinkTime();
            metrics["double_click_ms"] = Native.GetDoubleClickTime();
            root["system_metrics"] = metrics;

            // SystemParametersInfo animation & visual effect flags
            Dictionary<string, object> spi = new Dictionary<string, object>();
            spi["menu_animation"] = GetSpiBool(0x1002);
            spi["menu_fade"] = GetSpiBool(0x1012);
            spi["menu_show_delay_ms"] = GetSpiUInt(0x006A);
            spi["combobox_animation"] = GetSpiBool(0x1004);
            spi["listbox_smooth_scrolling"] = GetSpiBool(0x1006);
            spi["selection_fade"] = GetSpiBool(0x1014);
            spi["tooltip_animation"] = GetSpiBool(0x1016);
            spi["tooltip_fade"] = GetSpiBool(0x1018);
            spi["cursor_shadow"] = GetSpiBool(0x101A);
            spi["drop_shadow"] = GetSpiBool(0x1024);
            spi["client_area_animation"] = GetSpiBool(0x1042);
            spi["ui_effects"] = GetSpiBool(0x103E);
            spi["mouse_hover_time_ms"] = GetSpiUInt(0x0066);
            spi["caret_width_px"] = GetSpiUInt(0x2006);

            Native.ANIMATIONINFO ai = new Native.ANIMATIONINFO();
            ai.cbSize = (uint)Marshal.SizeOf(typeof(Native.ANIMATIONINFO));
            Native.SystemParametersInfoAnim(0x0048, ai.cbSize, ref ai, 0);
            spi["window_min_max_animate"] = (ai.iMinAnimate != 0);
            root["spi_visual_effects"] = spi;

            // DWM live state + registry values
            Dictionary<string, object> dwm = new Dictionary<string, object>();
            bool dwmEnabled = false;
            Native.DwmIsCompositionEnabled(out dwmEnabled);
            dwm["composition_enabled"] = dwmEnabled;
            uint color = 0;
            bool opaque = false;
            if (Native.DwmGetColorizationColor(out color, out opaque) == 0)
            {
                dwm["colorization_argb_hex"] = string.Format("0x{0:X8}", color);
                dwm["opaque_blend"] = opaque;
            }
            try
            {
                using (RegistryKey rk = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\DWM"))
                {
                    if (rk != null)
                    {
                        Dictionary<string, object> regDict = new Dictionary<string, object>();
                        foreach (string name in rk.GetValueNames())
                        {
                            object val = rk.GetValue(name);
                            if (val is int) regDict[name] = (int)val;
                            else if (val != null) regDict[name] = val.ToString();
                        }
                        dwm["registry"] = regDict;
                    }
                }
            }
            catch { }
            root["dwm"] = dwm;

            // Query UxTheme transition durations across core Win7 Aero control classes
            Form dummy = new Form();
            IntPtr hwnd = dummy.Handle;
            Dictionary<string, object> transitions = new Dictionary<string, object>();
            try
            {
                string[,] probes = new string[,] {
                    { "Button", "1", "PushButton" },
                    { "Button", "2", "RadioButton" },
                    { "Button", "3", "CheckBox" },
                    { "Button", "6", "CommandLink" },
                    { "Combobox", "1", "DropDownButton" },
                    { "Combobox", "4", "Border" },
                    { "Combobox", "5", "ReadOnly" },
                    { "Edit", "6", "EditBorderNoScroll" },
                    { "Tab", "1", "TabItem" },
                    { "Scrollbar", "1", "ArrowBtn" },
                    { "Scrollbar", "2", "ThumbBtnHorz" },
                    { "Scrollbar", "3", "ThumbBtnVert" },
                    { "Trackbar", "3", "Thumb" },
                    { "Progress", "5", "Fill" },
                    { "Progress", "11", "PulseOverlay" },
                    { "Menu", "14", "PopupItem" },
                    { "Toolbar", "1", "Button" },
                    { "Tooltip", "1", "Standard" },
                    { "Window", "15", "MinButton" },
                    { "Window", "17", "MaxButton" },
                    { "Window", "18", "CloseButton" },
                    { "Explorer::ListView", "1", "ListItem" },
                    { "Explorer::TreeView", "1", "TreeItem" },
                    { "Explorer::TreeView", "2", "Glyph" },
                    { "TaskBand2Composited::TaskBand2", "5", "TaskItemButton" },
                    { "TaskBand2", "5", "TaskItemButton" },
                    { "StartPanelComposited::StartPanelPriv", "1", "UserPane" }
                };

                for (int idx = 0; idx < probes.GetLength(0); idx++)
                {
                    string cls = probes[idx, 0];
                    int part = int.Parse(probes[idx, 1], CultureInfo.InvariantCulture);
                    string label = cls + "." + probes[idx, 2] + "(part=" + part + ")";

                    IntPtr hTheme = Native.OpenThemeData(hwnd, cls);
                    if (hTheme == IntPtr.Zero) continue;
                    try
                    {
                        Dictionary<string, object> partInfo = new Dictionary<string, object>();
                        int animDur = 0;
                        if (Native.GetThemeInt(hTheme, part, 0, Native.TMT_ANIMATIONDURATION, out animDur) == 0 && animDur > 0)
                            partInfo["animation_duration_ms"] = animDur;

                        Dictionary<string, object> pairs = new Dictionary<string, object>();
                        for (int sFrom = 1; sFrom <= 6; sFrom++)
                        {
                            for (int sTo = 1; sTo <= 6; sTo++)
                            {
                                if (sFrom == sTo) continue;
                                uint dur = 0;
                                if (Native.GetThemeTransitionDuration(hTheme, part, sFrom, sTo,
                                        Native.TMT_TRANSITIONDURATIONS, out dur) == 0 && dur > 0)
                                {
                                    pairs[sFrom + "->" + sTo] = dur;
                                }
                            }
                        }
                        if (pairs.Count > 0)
                            partInfo["transition_ms"] = pairs;
                        if (partInfo.Count > 0)
                            transitions[label] = partInfo;
                    }
                    finally
                    {
                        Native.CloseThemeData(hTheme);
                    }
                }
            }
            finally
            {
                dummy.Dispose();
            }
            root["uxtheme_transitions"] = transitions;

            JsonOut.WriteJson(outJson, root);
            Console.WriteLine("[Win7-Oracle] Exported UxTheme/SPI/DWM specs -> " + outJson + " (" + transitions.Count + " themed control parts)");
            return 0;
        }

        private static void TriggerSceneAction(string scene, string[] extra)
        {
            string s = scene.Trim().ToLowerInvariant();
            if (s == "none" || s == "current")
            {
                return;
            }
            else if (s == "esc")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_ESCAPE }, 40);
            }
            else if (s == "desktop")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN, (ushort)'D' }, 50);
            }
            else if (s == "start-menu")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN }, 50);
            }
            else if (s == "win-p")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN, (ushort)'P' }, 60);
            }
            else if (s == "run")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN, (ushort)'R' }, 60);
            }
            else if (s == "flip3d")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN, Native.VK_CONTROL, Native.VK_TAB }, 60);
            }
            else if (s == "win-up")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN, Native.VK_UP }, 50);
            }
            else if (s == "win-down")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN, Native.VK_DOWN }, 50);
            }
            else if (s == "win-left")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN, Native.VK_LEFT }, 50);
            }
            else if (s == "win-right")
            {
                InputHelper.SendChord(new ushort[] { Native.VK_LWIN, Native.VK_RIGHT }, 50);
            }
            else if (s == "explorer")
            {
                Process.Start("explorer.exe");
            }
            else if (s == "control-panel")
            {
                Process.Start("control.exe");
            }
            else if (s == "calc")
            {
                Process.Start("calc.exe");
            }
            else if (s == "notepad")
            {
                Process.Start("notepad.exe");
            }
            else if (s == "snipping")
            {
                Process.Start("SnippingTool.exe");
            }
            else if (s == "hover" && extra.Length >= 2)
            {
                InputHelper.MoveMouse(int.Parse(extra[0]), int.Parse(extra[1]));
            }
            else if (s == "click" && extra.Length >= 2)
            {
                InputHelper.ClickMouse(int.Parse(extra[0]), int.Parse(extra[1]), false);
            }
            else if (s == "rclick" && extra.Length >= 2)
            {
                InputHelper.ClickMouse(int.Parse(extra[0]), int.Parse(extra[1]), true);
            }
            else if (s == "drag" && extra.Length >= 4)
            {
                int steps = extra.Length >= 5 ? int.Parse(extra[4]) : 16;
                int stepMs = extra.Length >= 6 ? int.Parse(extra[5]) : 18;
                InputHelper.DragMouse(int.Parse(extra[0]), int.Parse(extra[1]),
                    int.Parse(extra[2]), int.Parse(extra[3]), steps, stepMs);
            }
            else if (s == "keys" && extra.Length >= 1)
            {
                List<ushort> codes = new List<ushort>();
                for (int i = 0; i < extra.Length; i++)
                {
                    ushort k = InputHelper.ParseKeyToken(extra[i]);
                    if (k != 0) codes.Add(k);
                }
                if (codes.Count > 0)
                    InputHelper.SendChord(codes.ToArray(), 50);
            }
            else if (s == "close-apps")
            {
                string[] procs = new string[] { "calc", "notepad", "SnippingTool", "mspaint" };
                for (int i = 0; i < procs.Length; i++)
                {
                    try
                    {
                        Process[] list = Process.GetProcessesByName(procs[i]);
                        for (int j = 0; j < list.Length; j++)
                        {
                            try { list[j].CloseMainWindow(); } catch { }
                        }
                    }
                    catch { }
                }
            }
            else
            {
                throw new ArgumentException("Unknown Win7 scene: " + scene);
            }
        }

        private static int RunScene(string scene, string outDir, string[] extra)
        {
            if (!Directory.Exists(outDir))
                Directory.CreateDirectory(outDir);

            bool holdAltTab = (scene.Trim().ToLowerInvariant() == "alt-tab");
            bool holdWinSpace = (scene.Trim().ToLowerInvariant() == "win-space");

            if (holdAltTab)
            {
                InputHelper.KeyDown(Native.VK_MENU, false);
                Thread.Sleep(40);
                InputHelper.KeyDown(Native.VK_TAB, false);
                Thread.Sleep(40);
                InputHelper.KeyUp(Native.VK_TAB, false);
                Thread.Sleep(550);
            }
            else if (holdWinSpace)
            {
                InputHelper.KeyDown(Native.VK_LWIN, true);
                Thread.Sleep(40);
                InputHelper.KeyDown(Native.VK_SPACE, false);
                Thread.Sleep(650);
            }
            else
            {
                TriggerSceneAction(scene, extra);
                Thread.Sleep(900);
            }

            string pngPath = Path.Combine(outDir, "win7_" + scene + ".png");
            string geoPath = Path.Combine(outDir, "win7_" + scene + ".geometry.json");
            try
            {
                ScreenCapture.CaptureFullScreen(pngPath);
                Dictionary<string, object> geo = CollectInspectSnapshot();
                geo["scene"] = scene;
                JsonOut.WriteJson(geoPath, geo);
            }
            finally
            {
                if (holdAltTab)
                {
                    InputHelper.KeyDown(Native.VK_ESCAPE, false);
                    Thread.Sleep(30);
                    InputHelper.KeyUp(Native.VK_ESCAPE, false);
                    Thread.Sleep(30);
                    InputHelper.KeyUp(Native.VK_MENU, false);
                }
                else if (holdWinSpace)
                {
                    InputHelper.KeyUp(Native.VK_SPACE, false);
                    Thread.Sleep(30);
                    InputHelper.KeyUp(Native.VK_LWIN, true);
                }
            }

            Console.WriteLine("[Win7-Oracle] Scene '" + scene + "' captured -> " + pngPath);
            return 0;
        }

        private static int RunMotion(string scene, string outDir, int rx, int ry, int rw, int rh,
            int durationMs, int triggerDelayMs, string[] extra)
        {
            if (!Directory.Exists(outDir))
                Directory.CreateDirectory(outDir);

            int sw = Native.GetSystemMetrics(0);
            int sh = Native.GetSystemMetrics(1);
            if (rx < 0) rx = 0;
            if (ry < 0) ry = 0;
            if (rw <= 0 || rx + rw > sw) rw = sw - rx;
            if (rh <= 0 || ry + rh > sh) rh = sh - ry;
            if (durationMs < 200) durationMs = 200;
            if (durationMs > 5000) durationMs = 5000;

            int maxFrames = Math.Min(180, Math.Max(16, (durationMs / 15) + 12));
            List<Bitmap> frames = new List<Bitmap>(maxFrames);
            List<double> timestamps = new List<double>(maxFrames);

            IntPtr hdcSrc = Native.GetDC(IntPtr.Zero);
            IntPtr hdcDest = Native.CreateCompatibleDC(hdcSrc);
            IntPtr hBmp = Native.CreateCompatibleBitmap(hdcSrc, rw, rh);
            IntPtr hOld = Native.SelectObject(hdcDest, hBmp);

            bool triggered = false;
            double actualTriggerMs = -1.0;
            Stopwatch swTimer = new Stopwatch();
            Thread triggerThread = null;

            try
            {
                swTimer.Start();
                while (swTimer.Elapsed.TotalMilliseconds < durationMs && frames.Count < maxFrames)
                {
                    double nowMs = swTimer.Elapsed.TotalMilliseconds;
                    if (!triggered && nowMs >= triggerDelayMs)
                    {
                        triggered = true;
                        actualTriggerMs = nowMs;
                        triggerThread = new Thread(delegate()
                        {
                            try { TriggerSceneAction(scene, extra); } catch { }
                        });
                        triggerThread.IsBackground = true;
                        triggerThread.Start();
                    }

                    Native.BitBlt(hdcDest, 0, 0, rw, rh, hdcSrc, rx, ry, Native.SRCCOPY | Native.CAPTUREBLT);
                    Bitmap frameCopy = Image.FromHbitmap(hBmp);
                    frames.Add(frameCopy);
                    timestamps.Add(Math.Round(swTimer.Elapsed.TotalMilliseconds, 2));

                    double elapsedAfter = swTimer.Elapsed.TotalMilliseconds - nowMs;
                    int sleepMs = (int)(16.0 - elapsedAfter);
                    if (sleepMs > 1) Thread.Sleep(sleepMs);
                }
                swTimer.Stop();
            }
            finally
            {
                if (triggerThread != null) triggerThread.Join(1500);
                Native.SelectObject(hdcDest, hOld);
                Native.DeleteObject(hBmp);
                Native.DeleteDC(hdcDest);
                Native.ReleaseDC(IntPtr.Zero, hdcSrc);
            }

            List<object> frameEntries = new List<object>();
            for (int i = 0; i < frames.Count; i++)
            {
                string fname = string.Format(CultureInfo.InvariantCulture, "frame_{0:0000}.png", i);
                string fpath = Path.Combine(outDir, fname);
                frames[i].Save(fpath, ImageFormat.Png);
                frames[i].Dispose();

                Dictionary<string, object> fe = new Dictionary<string, object>();
                fe["index"] = i;
                fe["file"] = fname;
                fe["t_ms"] = timestamps[i];
                frameEntries.Add(fe);
            }

            double totalSpanMs = (timestamps.Count >= 2) ? (timestamps[timestamps.Count - 1] - timestamps[0]) : durationMs;
            double measuredFps = (totalSpanMs > 0 && timestamps.Count > 1) ? ((timestamps.Count - 1) * 1000.0 / totalSpanMs) : 0.0;

            Dictionary<string, object> manifest = new Dictionary<string, object>();
            manifest["host"] = "win7";
            manifest["scene"] = scene;
            manifest["screen_width"] = sw;
            manifest["screen_height"] = sh;
            Dictionary<string, object> roi = new Dictionary<string, object>();
            roi["x"] = rx;
            roi["y"] = ry;
            roi["w"] = rw;
            roi["h"] = rh;
            manifest["roi"] = roi;
            manifest["duration_ms"] = durationMs;
            manifest["trigger_delay_ms"] = triggerDelayMs;
            manifest["actual_trigger_ms"] = Math.Round(actualTriggerMs, 2);
            manifest["frame_count"] = frames.Count;
            manifest["measured_fps"] = Math.Round(measuredFps, 2);
            manifest["frames"] = frameEntries;

            string manPath = Path.Combine(outDir, "motion_manifest.json");
            JsonOut.WriteJson(manPath, manifest);
            Console.WriteLine(string.Format(CultureInfo.InvariantCulture,
                "[Win7-Oracle] Motion '{0}' captured {1} frames @ {2:0.0} fps -> {3}",
                scene, frames.Count, measuredFps, manPath));
            return 0;
        }

        private static int RunCalibrate(string outDir)
        {
            if (!Directory.Exists(outDir))
                Directory.CreateDirectory(outDir);

            int sw = Native.GetSystemMetrics(0);
            int sh = Native.GetSystemMetrics(1);
            int bgW = 800;
            int bgH = 600;
            int bgX = (sw - bgW) / 2;
            int bgY = (sh - bgH) / 2;

            int glW = 640;
            int glH = 440;
            int glX = bgX + (bgW - glW) / 2;
            int glY = bgY + (bgH - glH) / 2;

            CalibBgForm bg = new CalibBgForm(bgX, bgY, bgW, bgH);
            CalibGlassForm gl = new CalibGlassForm(glX, glY, glW, glH);
            bg.TopMost = true;
            gl.TopMost = true;
            try
            {
                bg.Show();
                gl.Show();
                gl.BringToFront();
                Native.SetForegroundWindow(gl.Handle);
                Application.DoEvents();
                Thread.Sleep(500);
                Application.DoEvents();

                string activePng = Path.Combine(outDir, "win7_glass_calib_active.png");
                ScreenCapture.CaptureRectToPng(bgX, bgY, bgW, bgH, activePng);

                // Steal foreground focus using an off-region tiny window so gl remains above bg but enters true unfocused (:backdrop) DWM state
                Form focusStealer = new Form();
                focusStealer.Text = "FocusStealer";
                focusStealer.StartPosition = FormStartPosition.Manual;
                focusStealer.Bounds = new Rectangle(20, 20, 140, 60);
                focusStealer.ShowInTaskbar = false;
                focusStealer.TopMost = true;
                try
                {
                    focusStealer.Show();
                    Native.SetForegroundWindow(focusStealer.Handle);
                    Application.DoEvents();
                    Thread.Sleep(550);
                    Application.DoEvents();

                    string backdropPng = Path.Combine(outDir, "win7_glass_calib_backdrop.png");
                    ScreenCapture.CaptureRectToPng(bgX, bgY, bgW, bgH, backdropPng);
                }
                finally
                {
                    focusStealer.Close();
                    focusStealer.Dispose();
                }

                // Compute exact relative coordinates inside the captured 800x600 calibration PNG
                int gx = glX - bgX;
                int gy = glY - bgY;
                int midX = bgW / 2;
                int midY = bgH / 2;
                int stepX = midX / 2;

                Dictionary<string, object> meta = new Dictionary<string, object>();
                meta["image_width"] = bgW;
                meta["image_height"] = bgH;
                meta["active_png"] = "win7_glass_calib_active.png";
                meta["backdrop_png"] = "win7_glass_calib_backdrop.png";

                Dictionary<string, object> glassBox = new Dictionary<string, object>();
                glassBox["x"] = gx;
                glassBox["y"] = gy;
                glassBox["w"] = glW;
                glassBox["h"] = glH;
                meta["glass_window_box"] = glassBox;

                // Safe interior sampling rectangles (inside glass client area, away from borders and titlebar)
                int safeTop = gy + 64;
                int safeH = Math.Max(40, (midY - 24) - safeTop);
                Dictionary<string, object> blackPatch = new Dictionary<string, object>();
                blackPatch["x"] = gx + 40;
                blackPatch["y"] = safeTop;
                blackPatch["w"] = Math.Max(60, (midX - 30) - (gx + 40));
                blackPatch["h"] = safeH;
                meta["black_glass_patch"] = blackPatch;

                Dictionary<string, object> whitePatch = new Dictionary<string, object>();
                whitePatch["x"] = midX + 30;
                whitePatch["y"] = safeTop;
                whitePatch["w"] = Math.Max(60, (gx + glW - 40) - (midX + 30));
                whitePatch["h"] = safeH;
                meta["white_glass_patch"] = whitePatch;

                // Horizontal scanline strip crossing the 1px vertical Black|White step at x = stepX
                Dictionary<string, object> stepStrip = new Dictionary<string, object>();
                stepStrip["x"] = stepX - 40;
                stepStrip["y"] = midY + 40;
                stepStrip["w"] = 80;
                stepStrip["h"] = Math.Max(40, (gy + glH - 30) - (midY + 40));
                stepStrip["step_x_rel"] = 40;
                meta["step_edge_strip"] = stepStrip;

                // DWM colorization live metadata
                uint color = 0;
                bool opaque = false;
                if (Native.DwmGetColorizationColor(out color, out opaque) == 0)
                {
                    meta["dwm_colorization_argb_hex"] = string.Format("0x{0:X8}", color);
                    meta["dwm_opaque_blend"] = opaque;
                }

                string metaPath = Path.Combine(outDir, "win7_glass_calib_meta.json");
                JsonOut.WriteJson(metaPath, meta);
                Console.WriteLine("[Win7-Oracle] Glass optical calibration captured -> " + metaPath);
            }
            finally
            {
                gl.Close();
                gl.Dispose();
                bg.Close();
                bg.Dispose();
            }
            return 0;
        }

        private static void WriteLog(string msg)
        {
            try
            {
                string logPath = Path.Combine(Path.GetTempPath(), "aero7_win7_oracle.log");
                File.AppendAllText(logPath, DateTime.Now.ToString("HH:mm:ss.fff ") + msg + "\r\n", new UTF8Encoding(false));
            }
            catch { }
            try { Console.WriteLine(msg); } catch { }
        }

        private static void MaybePackTar(string dirPath)
        {
            string tarPath = dirPath.TrimEnd('\\', '/') + ".tar";
            TarPacker.PackDirectory(dirPath, tarPath);
        }

        [STAThread]
        public static int Main(string[] args)
        {
            Native.SetProcessDPIAware();
            if (args.Length < 1)
            {
                WriteLog("Usage: aero7_win7_oracle <uxtheme|inspect|scene|motion|calibrate> ...");
                return 2;
            }

            string cmd = args[0].Trim().ToLowerInvariant();
            try
            {
                if (cmd == "uxtheme" && args.Length >= 2)
                {
                    int rc = RunUxTheme(args[1]);
                    WriteLog("uxtheme OK -> " + args[1]);
                    return rc;
                }
                else if (cmd == "inspect" && args.Length >= 2)
                {
                    JsonOut.WriteJson(args[1], CollectInspectSnapshot());
                    WriteLog("inspect OK -> " + args[1]);
                    return 0;
                }
                else if (cmd == "scene" && args.Length >= 3)
                {
                    string[] extra = new string[Math.Max(0, args.Length - 3)];
                    for (int i = 3; i < args.Length; i++) extra[i - 3] = args[i];
                    int rc = RunScene(args[1], args[2], extra);
                    MaybePackTar(args[2]);
                    WriteLog("scene OK -> " + args[2] + ".tar");
                    return rc;
                }
                else if (cmd == "motion" && args.Length >= 9)
                {
                    string[] extra = new string[Math.Max(0, args.Length - 9)];
                    for (int i = 9; i < args.Length; i++) extra[i - 9] = args[i];
                    int rc = RunMotion(
                        args[1], args[2],
                        int.Parse(args[3], CultureInfo.InvariantCulture),
                        int.Parse(args[4], CultureInfo.InvariantCulture),
                        int.Parse(args[5], CultureInfo.InvariantCulture),
                        int.Parse(args[6], CultureInfo.InvariantCulture),
                        int.Parse(args[7], CultureInfo.InvariantCulture),
                        int.Parse(args[8], CultureInfo.InvariantCulture),
                        extra
                    );
                    MaybePackTar(args[2]);
                    WriteLog("motion OK -> " + args[2] + ".tar");
                    return rc;
                }
                else if (cmd == "calibrate" && args.Length >= 2)
                {
                    int rc = RunCalibrate(args[1]);
                    MaybePackTar(args[1]);
                    WriteLog("calibrate OK -> " + args[1] + ".tar");
                    return rc;
                }
                else
                {
                    WriteLog("Invalid arguments for command: " + cmd);
                    return 2;
                }
            }
            catch (Exception ex)
            {
                WriteLog("[Win7-Oracle ERROR] " + ex.ToString());
                return 1;
            }
        }
    }
}
