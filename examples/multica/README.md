# Multica · Codex

[中文使用指南](../../README.md) · [English guide](../../README.en.md)

## 适用场景

如果 WSL 终端里的 Codex 能用，Multica 的新任务却仍然连接超时，先检查 Multica 后台启动时是否继承了过期的代理变量。多种原因都可能触发工作区路由超时，请先对比同一台机器上的 HTTP 与 WebSocket 诊断。

这个可选脚本让通过 `PATH` 查找 `codex` 的启动器在创建子进程时重新判断网络。它复用已安装的 WSLRoute，找到后面的真实 Codex 程序，再用 `exec` 原样传递参数。脚本不更改 Multica 服务本身的出口。由绝对路径启动的客户端会跳过它。

### 先测试，再启用

以下命令在 WSL 项目根目录执行。安装器默认不复制这个示例。请使用普通账户安装 WSLRoute，并确认 `type -aP codex` 列出了真实可执行文件的绝对路径。

```bash
type -aP codex
shim="$HOME/.local/libexec/wslroute-multica"
install -d -m 700 "$shim"
install -m 700 examples/multica/codex "$shim/codex"
PATH="$shim:$PATH" codex --version
PATH="$shim:$PATH" codex doctor --network-only --summary
```

最后一条命令会访问服务端点。路径仅对单次命令生效。请勿把示例安装到全局的 `/usr/local/bin/codex`，也不要覆盖原有 Codex 程序。

1. 用 `multica daemon status` 确认当前守护进程和任务状态。先让运行中的任务完成。
2. 手动前台运行时，在没有其他后台实例的情况下使用下方命令。
3. 如果由 systemd 用户服务启动，只在该服务的配置中把示例目录放到原有 `PATH` 最前面。保留原有的每个目录，特别是实际 Codex、Node 和 Multica 的目录。请勿把成品路径或日志复制到公开问题里。

```bash
PATH="$shim:$PATH" multica daemon start --foreground
```

对名为 `multica-daemon.service` 的用户服务，可用 `systemctl --user cat multica-daemon.service` 在本机核对现有路径，再通过 `systemctl --user edit multica-daemon.service` 增加独立配置。下方为格式示例，请按本机实际路径填写。systemd 的 `Environment=` 不会展开 `$PATH`。

```ini
[Service]
Environment="PATH=%h/.local/libexec/wslroute-multica:%h/.npm-global/bin:/usr/local/bin:/usr/bin:/bin"
```

只在确认没有运行中的任务且由该服务管理时，运行 `systemctl --user restart multica-daemon.service`，然后用 `multica daemon status` 核对注册状态。在 Windows 切换模式后新建任务验证。已运行的进程仍使用启动时的环境。

### 回退

手动运行时下次使用原始启动命令即可。systemd 模式下只移除自己增加的路径配置，保留其他服务设置，重新加载用户服务后在空闲时重启。最后可移除自己复制的示例文件。WSLRoute 主安装器不会管理示例目录。

## English

Use this optional launcher when a non-interactive Multica daemon starts Codex by name and misses the proxy changes in interactive Bash. The wrapper reads the installed WSLRoute policy for each new process and executes the next absolute `codex` on `PATH` with the original arguments. An absolute executable path configured in Multica bypasses this example. The daemon's own network settings and existing workers are unaffected.

Run the first command block from the repository root after installing WSLRoute. The network check contacts the configured provider. Keep the wrapper directory private to this launcher. After active work has finished, use the foreground command above with no other daemon running, or prepend the wrapper directory to the existing user service path in a systemd drop-in. Replace the illustrative path with the complete original path for your installation. Restart the service only while idle and check `multica daemon status`.

To roll back, restore the original foreground command or remove just the path override you added, reload the user units and restart the idle daemon. The example is separate from the WSLRoute installer.
