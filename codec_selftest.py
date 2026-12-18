# -*- coding: utf-8 -*-
"""屏幕共享内置 H.264 组件自检（`Yuhub.exe --codec-selftest <结果json路径>`）。

为什么需要打包后自检
--------------------
DLL 放进 exe 只是「文件在」，不等于「能加载」：版本错配、缺依赖、打包路径
写错都会让首次开房间失败。这里在进程内走真实调用：找到内置目录 →
`h264codec.available()` → 真编码几帧 → 真解码回 BGRA，任何一步失败都写进 JSON。
"""
import io
import json
import os
import tempfile
import time


def run(out_path):
    checks = []
    info = {}

    def add(name, passed, detail=""):
        checks.append({"name": name, "pass": bool(passed), "detail": str(detail)})

    old_la = os.environ.get("LOCALAPPDATA")
    old_ffdir = os.environ.get("YUHUB_FFMPEG_DIR")
    tmp = tempfile.mkdtemp(prefix="yuhub_codec_st_")
    try:
        # 屏蔽用户目录里的旧组件，确保测的是随包内置的那份
        os.environ["LOCALAPPDATA"] = tmp
        os.environ.pop("YUHUB_FFMPEG_DIR", None)

        import h264codec

        dirs = h264codec.candidate_dirs()
        info["candidate_dirs"] = dirs
        bundled = [d for d in dirs
                   if os.path.isdir(d)
                   and os.path.normcase(os.path.join("resources", "ffmpeg"))
                   in os.path.normcase(d)]
        add("候选目录包含随包内置 resources/ffmpeg", bool(bundled),
            "; ".join(bundled))

        d = h264codec.pick_dir()
        info["pick_dir"] = d
        add("pick_dir 找到内置 DLL 目录",
            bool(d) and os.path.normcase(os.path.join("resources", "ffmpeg"))
            in os.path.normcase(d), d)
        if not d:
            raise RuntimeError("没有找到内置 FFmpeg DLL 目录")

        names = sorted(n.lower() for n in os.listdir(d))
        need = ("avcodec-", "avutil-", "swscale-")
        for prefix in need:
            hits = [n for n in names if n.startswith(prefix) and n.endswith(".dll")]
            add("内置 %s*.dll 存在且非空" % prefix,
                bool(hits) and all(os.path.getsize(os.path.join(d, n)) > 0
                                   for n in hits), hits)
        add("内置 LGPL 许可证存在",
            os.path.isfile(os.path.join(d, "COPYING.LGPL"))
            or os.path.isfile(os.path.join(os.path.dirname(d), "COPYING.LGPL")),
            d)

        t0 = time.time()
        avail = h264codec.available()
        desc = h264codec.describe()
        info["describe"] = desc
        add("h264codec.available() 为真", avail, desc)
        if not avail:
            raise RuntimeError("内置组件不可用：" + desc)
        add("选中 h264_mf 编码器（Windows 自带）",
            "h264_mf" in desc, desc)

        w, h = 320, 240
        enc = h264codec.H264Encoder(w, h, fps=15, bitrate=500000,
                                    log=lambda _m: None)
        # 回归断言：time_base 必须真的写进 AVCodecContext == 1/fps。
        # 曾经 av_opt_set_q 第三个参数按指针传，x64 把指针当 {num,den} 解释，
        # 返回 -34、时基从未生效（默认 0/1），码率控制与时间轴都是错的。
        try:
            import ctypes
            import h264codec as _hc
            ctxp = ctypes.cast(enc._ctx,
                               ctypes.POINTER(_hc._AVCodecContextPrefix))
            tb_num = int(ctxp.contents.time_base.num)
            tb_den = int(ctxp.contents.time_base.den)
            add("编码器 time_base 正确写入（1/15）",
                tb_num == 1 and tb_den == 15, "%d/%d" % (tb_num, tb_den))
        except Exception as exc:                      # noqa: BLE001
            add("编码器 time_base 正确写入（1/15）", False, repr(exc))
        dec = h264codec.H264Decoder(log=lambda _m: None)
        packets = []
        for i in range(12):
            row = bytes(((x * 3 + i * 7) & 255 for x in range(w * 4)))
            packets.extend(enc.encode(row * h, w * 4))
        add("H.264 编码产出 Annex-B 包", len(packets) >= 6,
            "%d 包 / %d 字节" % (len(packets),
                                sum(len(p[0]) for p in packets)))

        frames = []
        for data, _key in packets:
            got = dec.decode(data)
            if got:
                frames.append(got)
        add("H.264 解码回 BGRA 帧", len(frames) >= 5,
            "%d 帧；首帧=%s" % (len(frames),
                               (frames[0][0], frames[0][1], len(frames[0][2]))
                               if frames else None))
        add("解码帧尺寸正确",
            bool(frames) and frames[0][0] == w and frames[0][1] == h
            and len(frames[0][2]) == w * h * 4, "期望 %dx%d BGRA" % (w, h))
        info["elapsed"] = round(time.time() - t0, 2)
    except Exception as exc:                          # noqa: BLE001
        import traceback
        add("自检自身未崩溃", False,
            "%s\n%s" % (exc, traceback.format_exc()))
    finally:
        if old_la is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = old_la
        if old_ffdir is None:
            os.environ.pop("YUHUB_FFMPEG_DIR", None)
        else:
            os.environ["YUHUB_FFMPEG_DIR"] = old_ffdir

    result = {
        "ok": bool(checks) and all(c["pass"] for c in checks),
        "checks": checks,
        "info": info,
    }
    info["passed"] = sum(1 for c in checks if c["pass"])
    info["total"] = len(checks)
    try:
        with io.open(out_path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
    except Exception:
        return 4
    return 0 if result["ok"] else 1
