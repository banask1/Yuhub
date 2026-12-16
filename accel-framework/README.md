# YuhubAccel · GitHub 直连 hosts 加速引擎（v2）

由旧版「本地 443 MITM 反向代理」推翻重做而来。当前只做 A 方案：**GitHub 直连 hosts 加速**；
不再需要安装本机 CA、不监听 443、不过代理流量，浏览器直接连通过复验的 GitHub 边缘 IP。

流程参考 [FastGithub](https://github.com/Yoolk233/FastGithub)（MIT License，Copyright (c) Yoolk233）：

1. 候选 IP = 内置 GitHub IP 池 + 阿里 DNS / 腾讯 DoH 解析结果（不使用被污染的系统 DNS）；
2. TCP 443 并发初筛（1.2 秒超时），按延迟取前 6 个；
3. TLS 握手 + HTTP GET 复验：`github.com` 用 `/login` 且要求页面内容含 github/octocat，
   其余路径 `/`；网页型域名（github.com / api.github.com / gist.github.com / github.io）
   必须 2xx~3xx（GOOD），资源类域名放行 403/404（WEAK）；
4. 只把通过复验的 IP 写入 hosts 标记块（`# >>> YuhubAccel v1 >>>` … `# <<< YuhubAccel <<<`），
   写入后刷新系统 DNS 缓存并立即复验 5 个核心域名；
5. 常驻 `serve`：每 45 秒巡检核心域名，失效节点自动重新测速并重写 hosts；
   每 5 秒检查 hosts 加速块是否被其它程序改写/删除，掉了按当前映射补回；
6. hosts 首次修改前备份为 `hosts.yuhubaccel.bak`；与其它软件（如 Steam++）冲突的同域名行
   临时加 `#YHA# ` 注释，停止/还原时原样放开。

## 文件落点

```
%LOCALAPPDATA%\Yuhub\accel\
    status.json   给 Yuhub 界面轮询的实时状态（state/message/domains[host,ip,ms,state]）
    nodes.txt     最近一次写入的 host→ip 缓存
    serve.log     引擎日志
    hosts_dirty   写 hosts 成功后的脏标记；正常 hosts-clean 后删除
```

## 命令

```
YuhubAccel.exe serve [--no-hosts] [--once]
YuhubAccel.exe apply [--no-hosts]
YuhubAccel.exe probe
YuhubAccel.exe hosts-clean
YuhubAccel.exe status
YuhubAccel.exe selftest
```

## 注意

- 写系统 `hosts` 需要管理员权限；Yuhub.exe 以管理员启动，由它拉起引擎。
- 旧的多平台本地代理实现（Steam/Discord 等 + CA/域前置）已停用并归档在 `legacy-proxy/`，
  不参与编译；B 方案可在此基础上做「直连 hosts 优先 + 仅 SNI 阻断域名走域前置代理」。
- 参考项目 FastGithub 为 MIT 许可；本目录实现为非商用内部重写，保留来源说明。
