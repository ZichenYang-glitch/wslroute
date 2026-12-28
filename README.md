# WSLRoute

[![CI](https://github.com/ZichenYang-glitch/wslroute/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ZichenYang-glitch/wslroute/actions/workflows/ci.yml) · [MIT](LICENSE)

**在 WSL 里切换系统代理和 TUN，继续用同一个 Bash 终端。**

[English](README.en.md) · [设计与兼容性](DESIGN.md) · [排查连接问题](#排查连接问题) · [卸载](#卸载)

当 Windows 关闭本地 HTTP 代理、切到 TUN 时，已经打开的 VS Code 终端可能还在把请求发往旧端口。反过来，切回系统代理时，旧终端又可能缺少代理变量。

WSLRoute 在 Bash 启动时和下一条命令执行前检查本机路由。它只调整当前 Shell 的代理环境，让后续启动的 `curl`、Git、Codex、Antigravity CLI 等工具可以沿用同一套规则。用户层不需要 sudo，不启动代理服务器，也不修改 Windows 网络设置。

## 先看效果

下面是同一终端切换 Aurora Slim 模式前后的示例。中间的操作是在 Windows 中完成的。

```console
$ wslroute status
mode=proxy  environment=proxy  hook=preexec  paused=0
configured_endpoint=http://127.0.0.1:29290  matched_http_vars=4/4

$ # 在 Windows 中切到 TUN，等虚拟网卡就绪
$ wslroute status
mode=tun  environment=none  hook=preexec  paused=0
configured_endpoint=http://127.0.0.1:29290  matched_http_vars=0/4
```

`configured_endpoint` 显示工具识别的地址。判断当前有没有使用这个地址，看 `environment` 和 `matched_http_vars`。已经运行的客户端、后台进程和现有连接不会被强制切换。

## 快速开始

已验证的环境为 Windows 11、WSL 2 镜像网络、Ubuntu 24.04、Bash 5.2、Python 3.12 和 iproute2。默认配置对应 Aurora Slim。更换代理客户端时，请在安装前[核对 TUN 地址和 HTTP 端口](#适配其他代理客户端)。

**1. 在 WSL 中检查环境**

```bash
wslinfo --networking-mode
ip -4 route show default
python3 --version
```

预期网络模式为 `mirrored`。在这种模式下，WSL 可以通过 `127.0.0.1` 访问 Windows 上的本地代理。可参考 [Microsoft 的 WSL 网络说明](https://learn.microsoft.com/zh-cn/windows/wsl/networking)。

**2. 获取源码并预检**

在 WSL 中用普通用户运行。也可以[下载源码 ZIP](https://github.com/ZichenYang-glitch/wslroute/archive/refs/heads/main.zip)，解压后在源码目录执行预检。

```bash
git clone https://github.com/ZichenYang-glitch/wslroute.git
cd wslroute
python3 -IS manage.py install --dry-run
```

**3. 安装并打开一个新的 Bash 终端**

```bash
python3 -IS manage.py install
```

安装器会备份 `~/.bashrc`，检查语法后加入一段带标记的启动代码。遇到完全匹配的旧版 Aurora 规则时自动迁移。遇到改过的旧规则或目标文件冲突时停止，避免覆盖本地改动。

在新开的终端里确认结果。

```bash
wslroute status
wslroute doctor
```

之后直接使用平时的命令即可。已经加载 WSLRoute 的 Bash 可以保留，切换网络时无需重启 WSL。

## 日常使用

| 需求 | 命令 |
| --- | --- |
| 看当前模式、环境变量覆盖数和钩子类型 | `wslroute status` |
| 检查配置、默认路由、DNS 和可选服务 | `wslroute doctor` |
| 切换后立即重新判断，跳过缓存 | `wslroute refresh` |
| 暂停自动更新，保留现有变量 | `wslroute pause` |
| 恢复并立即刷新 | `wslroute resume` |
| 单独为某条命令判断网络 | `wslroute run -- agy models` |
| 查看命令列表 | `wslroute help` |

在没有加载交互配置的任务或脚本里，可以用绝对路径运行单条命令。

```bash
"$HOME/.local/bin/wslroute" run -- curl -I https://example.com
```

`pause`、`resume` 和 `refresh` 需要由当前交互式 Bash 加载的函数执行。暂停期间如果要改代理，可以先运行 `wslroute pause`，再自行导出或清除变量。

## 判断规则

| 模式 | 判断条件 | 处理 |
| --- | --- | --- |
| `tun` | IPv4 实际出口是直连设备，源地址和前缀与设定的 TUN 匹配 | 清除指向受管端口的 HTTP 和 HTTPS 变量，交由系统路由处理 |
| `proxy` | 当前走其他正常出口，指定的本地 TCP 端口可连接 | 补齐大小写共四个代理变量，手动代理优先 |
| `waiting` | 当前走其他出口，本地端口拒绝连接 | 保留现有变量，等待下一次检查 |
| `unknown` | 选路不明确、读取配置失败或探测超时 | 保留现有变量，建议运行 `wslroute doctor` |

- **手动代理优先。** 若存在其他非空 HTTP、HTTPS 或 ALL_PROXY 设置，工具保留自定义值，只清理与受管地址相同的竞争项。手动设置成同一个地址时，工具无法区分其来源。
- **保留绕过列表。** 已有的 `NO_PROXY` 和 `no_proxy` 保持原样。两项都不存在时，系统代理模式会为 `localhost`、`127.0.0.1` 和 `::1` 增加绕过项。
- **限定信任范围。** 用户层只连接指定的回环端口，无法校验监听进程身份、Windows 代理开关或上游节点质量。仅在信任该端口归属的环境中使用。工具不提供断网保护，未配置代理的程序在切换期间可能直接联网。
- **不依赖网卡名称。** 通过内核选路和地址前缀识别 TUN。网卡从 `eth5` 变成其他编号也可以继续识别。

## 适配其他代理客户端

核心逻辑按 IPv4 路由和本地端口判断，不读取客户端品牌或进程名。其他客户端需要同时满足两个条件。

- 系统代理模式提供 WSL 可访问的 `127.0.0.1` HTTP 代理端口，或支持 HTTP 的混合端口。仅提供 SOCKS 的端口不适用。
- TUN 模式下，`ip -4 route get 1.1.1.1` 的 `src` 是 TUN 网卡地址，且该条路由不带 `via`。用 `ip -4 addr show` 核对对应网卡的前缀长度。按目标分流或经网关转发的 TUN 可能不符合这一条件。

下面是默认值。使用默认值时无需创建配置文件。需要调整时，在 `~/.config/wslroute/config.json` 中填写实际的 TUN 网卡 IPv4 地址和 Windows 本地 HTTP 代理端口。

```json
{
  "tun_address": "172.19.0.1/30",
  "http_port": 29290
}
```

例如，实际地址为 `198.18.0.1/30`、端口为 `7890` 时，分别替换这两项。`tun_address` 必须同时包含 IPv4 地址和数字前缀，`http_port` 必须是 1 到 65535 之间的整数。代理主机固定为 `127.0.0.1`。修改端口前请清理旧端口留下的手动设置，修改后新开终端。该配置只影响用户层。

## 排查连接问题

| 现象 | 建议 |
| --- | --- |
| 新终端提示找不到命令 | 确认在交互式 Bash 里运行，检查 `~/.bashrc` 是否加载了工具，以及 `~/.local/bin` 是否在 PATH 中 |
| 出现 `waiting` 或连接被拒绝 | 等 Windows 代理端口启动，再执行 `wslroute refresh`。核对实际端口是否与配置一致 |
| 状态为 `hook=prompt` | 已有调试钩子时改用提示符刷新。若在终端空闲时切换网络，先按一次回车，或执行 `wslroute refresh` |
| 只有一个 Agent 无法连接 | 检查它自身的代理配置、登录状态和常驻后台。重启受影响的客户端即可 |
| `CONNECT 200` 后仍然握手失败 | 这只说明本地代理接受了隧道请求。继续检查 TLS、上游节点和目标服务 |
| TUN 下域名解析慢 | 用 `wslroute doctor` 核对 DNS，再对比同一地址的默认请求和 `curl -4`。可选模块说明见下文 |

**Codex 兼容处理**在代理模式下生效，普通 Codex 交互和执行命令会使用 `--no-daemon`，避免复用继承旧代理的后台。已指定远程连接、独立模式或后台管理命令时保留原参数。其他程序直接继承环境，无需列入名单。是否采用标准代理变量取决于各自的网络库。

### Multica 等后台启动器

已经运行的守护进程不会读取交互式 Bash 的新变量。若终端能用而 Multica 的 Codex 连接超时，可以查看 [Multica 启动示例](examples/multica/)。它让后续启动的 `codex app-server` 单独判断当前出口。示例需要手动启用，默认安装不改变后台服务。

### Windows 双端自检

在项目目录下打开允许执行该脚本的 Windows PowerShell 或 PowerShell 7。只查看 Windows 模式时，无需安装 Codex，也不会启动 WSL 或发起外部请求。

```powershell
.\Check-Aurora.ps1 -ModeOnly
.\Check-Aurora.ps1 -ModeOnly -ProxyPort 7890 -TunAlias 'OtherTun' -ProxyProcessName 'ExampleClient'
```

第二行演示如何传入你自己的端口、Windows 接口别名和进程名（不含 `.exe`）。脚本独立读取 Windows 设置，不加载 WSL 的 JSON。它识别单一的 `127.0.0.1:端口` 系统代理和指定网卡的 IPv4 默认路由。代理与 TUN 同时开启时返回 `conflict`。监听进程未匹配时返回 `waiting`。PAC、按协议配置代理和拆分默认路由超出自检范围。

如果 Windows 和 WSL 都装有支持 `doctor --network-only` 的 Codex，可省略 `-ModeOnly` 执行双端检查。

```powershell
.\Check-Aurora.ps1 -Distro Ubuntu-24.04
```

只有明确识别到 `proxy` 或 `tun` 才会继续检查 WSL 路由，并访问 Codex 服务端点。这不会发送模型对话。请分别查看 HTTP 与 WebSocket 行，退出码为 0 时也可能有警告。

### 可选的 DNS 与 MTU 服务

[optional-systemd](optional-systemd/) 保存面向 Aurora Slim 的两个系统服务参考实现。**默认安装不会启用或更改这些服务。** 它们使用固定地址及独立配置，需要系统级权限。在其他机器上部署前，请特别留意 `/mnt/wsl/resolv.conf` 可能由多个发行版共享。详细行为见[设计与兼容性](DESIGN.md#可选系统服务)。

## 测试与卸载

在 WSL 或 Ubuntu 中以普通用户从源码目录运行离线测试。测试使用临时用户目录、交互式 Bash、模拟路由和真实回环端口，不需要模型账户。

```bash
python3 -IS test_wslroute.py
```

Windows 离线测试可运行 `.\tests\test-windows.ps1`。[CI](https://github.com/ZichenYang-glitch/wslroute/actions/workflows/ci.yml) 在Ubuntu 22.04、24.04 和两种 PowerShell 中执行测试。Windows 测试模拟注册表、路由和监听进程。实际 WSL 镜像网络、代理节点和服务端 TLS 需要按[实机清单](DESIGN.md#验证清单)另行验证。

### 卸载

```bash
wslroute uninstall
```

卸载会移除用户层程序及受管启动代码，恢复迁移前的规则，保留后续添加的其他 Bash 配置。关闭当前标签页并新开终端即可。升级到不同版本前先卸载旧版。

若 Bash 启动异常，可以从不加载个人配置的 Shell 里执行恢复。

```bash
/bin/bash --noprofile --norc
"$HOME/.local/bin/wslroute" uninstall
```

| 路径 | 用途 |
| --- | --- |
| `~/.local/bin/wslroute` | 独立命令入口 |
| `~/.local/share/wslroute/` | 用户程序 |
| `~/.config/wslroute/config.json` | 可选配置 |
| `~/.local/state/wslroute/` | 安装前的 Bash 配置备份，卸载后保留 |

备份可能含有个人环境设置，提交问题时请勿上传。建议提供 WSL 版本、网络模式、Bash 版本和经脱敏的 `wslroute status` 输出。

## 许可

本项目使用 [MIT 许可证](LICENSE)。欢迎参考[贡献指南](CONTRIBUTING.md)提交兼容性测试和问题报告。
