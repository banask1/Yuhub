// YuhubAccel · 运行期文件路径（支持环境变量覆盖，便于自检/隔离测试）
using System.IO;

namespace YuhubAccel;

internal static class Paths
{
    public static string Dir
    {
        get
        {
            string? over = Environment.GetEnvironmentVariable("YUHUB_ACCEL_DIR");
            if (!string.IsNullOrWhiteSpace(over)) return over!;
            return Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Yuhub", "accel");
        }
    }

    public static string EnsureDir()
    {
        try { Directory.CreateDirectory(Dir); } catch { }
        return Dir;
    }

    public static string StatusPath => Path.Combine(Dir, "status.json");
    public static string CachePath => Path.Combine(Dir, "nodes.txt");
    public static string LogPath => Path.Combine(Dir, "serve.log");
    public static string DirtyPath => Path.Combine(Dir, "hosts_dirty");

    //: 可由环境变量 YUHUB_ACCEL_HOSTS 指向临时文件（仅自检用）
    public static string SystemHostsPath =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System),
                     "drivers", "etc", "hosts");

    public static string HostsPath
    {
        get
        {
            string? over = Environment.GetEnvironmentVariable("YUHUB_ACCEL_HOSTS");
            return !string.IsNullOrWhiteSpace(over) ? over! : SystemHostsPath;
        }
    }
}
