using System.Text;

namespace YuhubAccel;

internal static class Log
{
    private static readonly object Gate = new();

    public static void Write(string msg)
    {
        string line = $"{DateTime.Now:HH:mm:ss} {msg}";
        lock (Gate)
        {
            try
            {
                Paths.EnsureDir();
                string p = Paths.LogPath;
                try
                {
                    if (File.Exists(p) && new FileInfo(p).Length > 512 * 1024)
                        File.Move(p, p + ".old", true);
                }
                catch { }
                File.AppendAllText(p, line + "\r\n", new UTF8Encoding(false));
            }
            catch { }
            try { Console.WriteLine(line); } catch { }
        }
    }
}
