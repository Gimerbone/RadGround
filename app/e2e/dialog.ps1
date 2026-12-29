# Answers the Windows file or folder dialog of one process: dialog.ps1 PID TEXT
# TEXT is typed into its name box and confirmed. Without TEXT the dialog is cancelled.
param([int]$Id, [string]$Text = '')
Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class Dialog {
  delegate bool Each(IntPtr window, IntPtr data);
  [DllImport("user32")] static extern bool EnumWindows(Each each, IntPtr data);
  [DllImport("user32")] static extern bool EnumChildWindows(IntPtr parent, Each each, IntPtr data);
  [DllImport("user32")] static extern uint GetWindowThreadProcessId(IntPtr window, out int id);
  [DllImport("user32")] static extern bool IsWindow(IntPtr window);
  [DllImport("user32")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32")] static extern bool IsWindowEnabled(IntPtr window);
  [DllImport("user32", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr window, StringBuilder name, int size);
  [DllImport("user32")] static extern int GetDlgCtrlID(IntPtr window);
  [DllImport("user32", CharSet = CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr w, string l);
  [DllImport("user32")] static extern bool PostMessage(IntPtr window, uint message, IntPtr w, IntPtr l);
  [DllImport("user32", CharSet = CharSet.Unicode, EntryPoint = "SendMessageW")] static extern IntPtr ReadText(IntPtr window, uint message, IntPtr size, StringBuilder text);
  static string TextOf(IntPtr window) { var text = new StringBuilder(260); ReadText(window, 0x000D, (IntPtr)260, text); return text.ToString(); }
  static string ClassOf(IntPtr window) { var name = new StringBuilder(64); GetClassName(window, name, 64); return name.ToString(); }
  /** The dialogs of the process and their boxes, buttons and messages, for when it does not work. */
  public static string Seen(int process) {
    var seen = new StringBuilder();
    EnumWindows((w, _) => {
      int id; GetWindowThreadProcessId(w, out id);
      if (id != process || !IsWindowVisible(w) || ClassOf(w) != "#32770") return true;
      seen.AppendLine("dialog: " + TextOf(w));
      EnumChildWindows(w, (c, __) => {
        string kind = ClassOf(c);
        if (kind == "Edit" || kind == "Button" || kind == "Static") seen.AppendLine("  " + kind + " " + GetDlgCtrlID(c) + (IsWindowVisible(c) ? "" : " hidden") + ": " + TextOf(c));
        return true;
      }, IntPtr.Zero);
      return true;
    }, IntPtr.Zero);
    return seen.Length > 0 ? seen.ToString() : "no dialog";
  }
  public static bool Answer(int process, string text) {
    IntPtr dialog = IntPtr.Zero, box = IntPtr.Zero;
    EnumWindows((w, _) => {
      int id; GetWindowThreadProcessId(w, out id);
      if (id == process && IsWindowVisible(w) && ClassOf(w) == "#32770") dialog = w;
      return dialog == IntPtr.Zero;
    }, IntPtr.Zero);
    if (dialog == IntPtr.Zero) return false;
    EnumChildWindows(dialog, (w, _) => {
      int id = GetDlgCtrlID(w); // the name box of the file dialog, and that of the folder dialog
      if (ClassOf(w) == "Edit" && IsWindowVisible(w) && (id == 1148 || id == 1152)) box = w;
      return box == IntPtr.Zero;
    }, IntPtr.Zero);
    if (box == IntPtr.Zero) return false;
    if (text != "") SendMessage(box, 0x000C, IntPtr.Zero, text);
    // Clicks the button like a person. The folder dialog sometimes ignores the bare OK command.
    IntPtr button = IntPtr.Zero;
    EnumChildWindows(dialog, (w, _) => {
      if (ClassOf(w) == "Button" && GetDlgCtrlID(w) == (text == "" ? 2 : 1) && IsWindowEnabled(w)) button = w;
      return button == IntPtr.Zero;
    }, IntPtr.Zero);
    if (button == IntPtr.Zero) return false;
    PostMessage(button, 0x00F5, IntPtr.Zero, IntPtr.Zero);
    for (int i = 0; i < 50 && IsWindow(dialog); i++) System.Threading.Thread.Sleep(100);
    System.Threading.Thread.Sleep(200); // until the app has heard of it
    return !IsWindow(dialog);
  }
}
'@
for ($i = 0; $i -lt 8; $i++) {
  if ([Dialog]::Answer($Id, $Text)) { exit 0 }
  Start-Sleep -Milliseconds 200
}
Write-Output ([Dialog]::Seen($Id))
exit 1
