using System.Runtime.InteropServices;

namespace YuhubAccel;

internal static class Dns
{
    [DllImport("dnsapi.dll", EntryPoint = "DnsFlushResolverCache", SetLastError = true)]
    private static extern int DnsFlushResolverCacheNative();

    public static void Flush()
    {
        try { DnsFlushResolverCacheNative(); } catch { }
    }
}
