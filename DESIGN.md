# WSLRoute · 设计与兼容性

[使用手册](README.md) · [English guide](README.en.md)

## 处理的问题

在 WSL 2 镜像网络下，Windows 系统代理可以通过 `127.0.0.1` 提供服务。切到 TUN 时，该端口可能已关闭，Linux 的默认出口则变成镜像的虚拟网卡。已打开的 VS Code Server、Bash 和 Agent 后台仍可能保留启动时继承的代理变量。

WSLRoute 把同步点放在交互式 Bash 启动时和用户输入命令后。它管理通过标准环境变量选择代理的客户端。当前策略假定单个受信任的本地 HTTP 代理端口和一张能通过地址识别的 TUN 网卡。

## 数据流

```mermaid
flowchart TD
  A["启动 Bash 或输入下一条命令"] --> B{"路由缓存有效？"}
  B -- 是 --> C["复用最近的检测结果"]
  B -- 否 --> D["查询 IPv4 选路及设备地址"]
  D --> E{"匹配 TUN？"}
  E -- 是 --> F["tun"]
  E -- 否 --> G{"回环端口可连接？"}
  E -- 无法判断 --> H["unknown"]
  G -- 是 --> I["proxy"]
  G -- 拒绝连接 --> J["waiting"]
  G -- 无法判断 --> H
  F --> K["应用变量优先级"]
  I --> K
  C --> K
  J --> L["保留原环境"]
  H --> L
  K --> M["启动下一个进程"]
  L --> M
```

### 检测与决策

1. [probe.py](probe.py) 在本机查询 `ip -j -4 route get 1.1.1.1`。这个地址只用来查内核路由，不向它发送流量。按目标地址分流的场景下，该查询不能代表所有服务的实际出口。
2. 只有源 IPv4 地址匹配、没有中间网关、设备前缀也匹配时，才判定为 TUN。网卡编号变化不影响识别。匹配 TUN 时跳过端口检测。
3. 在其他正常出口下，仅探测配置中的一个回环端口。检测器只输出状态和端口号。[route.bash](route.bash) 校验后再使用，不把输出当成 Shell 代码执行。
4. `waiting` 和 `unknown` 下保留当前变量。这里没有阻断网络的策略。回环端口能接受连接也不能证明 Windows 上的进程身份或上游出口可用。

### 环境变量的优先顺序

暂停时不自动修改环境。自动模式下，已有自定义代理或只读设置优先，工具只清理自己识别的旧地址。在没有冲突时，代理模式同时设置大小写的 HTTP 和 HTTPS 变量，TUN 模式移除四项中的受管地址。没有配置绕过列表时添加本地地址，离开代理模式时只回收本 Shell 添加且未被用户改过的值。

`wslroute status` 展示检测结果和当前环境的摘要，不打印自定义代理内容。需要强制应用一次最新状态时，使用 `wslroute refresh`。

### Bash 集成

[hook.bash](hook.bash) 启动时执行一次同步，之后按以下顺序选择挂钩方式。

| 状态 | 行为 |
| --- | --- |
| `bash-preexec` | 复用已经加载的 [bash-preexec](https://github.com/rcaloras/bash-preexec) |
| `preexec` | 用提示符钩子标记新输入，只在新提示符后的首条命令前刷新，避免对同一行中的每个子命令重复探测 |
| `prompt` | 已有 DEBUG trap 或启用调试时，保留原钩子，改在显示提示符时刷新 |
| `startup` | 仅启动时同步，适用于 `bash -ic` 之类的命令字符串或无法安全添加钩子的环境 |
| `standalone` | [独立入口](wslroute) 支持在脚本里运行单条命令，不尝试修改父 Shell |

短缓存复用本机检测结果。每次自动刷新都会比较 `/proc/net/route` 快照，变化时跳过缓存。稳定状态的缓存上限为 3 秒，未确定时为 350 毫秒。手动刷新和单次命令入口会重新检测。

### Codex 的常驻后台

Codex 可能把任务交给已经启动的后台。普通 CLI 启动时，如果采用了受管系统代理，则传入 `--no-daemon`。指定远端、显式独立模式和管理命令保留原有参数。此处的兼容逻辑只适用于支持该选项的 Codex 版本。Windows 桌面端的 [系统代理选项](https://github.com/openai/codex/blob/main/codex-rs/http-client/README.md) 由桌面端自行管理。

### 非交互式启动器

守护进程启动子进程时，可能完全绕过 Bash 启动文件。[Multica 示例](examples/multica/) 只加入该服务的 `PATH`，在启动每个新 Codex 进程前加载已安装的 `route.bash`，同步一次，再用 `exec` 传递原始参数和标准输入输出。这样不需要在服务进程中安装提示符钩子。父进程的网络连接以及已经启动的任务不受这次同步影响。若启动器使用绝对路径或自己的网络设置，请先检查它的启动配置。

### 安装边界

[manage.py](manage.py) 只管理当前用户的 Bash 启动块、命令链接和安装目录。它先检查目标目录和旧配置，备份原始启动文件，再用同目录临时文件替换 `~/.bashrc`。卸载只恢复受管代码块，保留后来加入的其他内容。运行中的进程和系统服务不在用户层安装范围内。

## 可选系统服务

[optional-systemd](optional-systemd/) 是独立的 Aurora Slim 参考实现，针对网卡地址 `172.19.0.1/30`。**修改用户配置文件不会同步修改这两个服务。** 只有在确认当前机器存在相应问题后才考虑单独部署。

| 服务 | 用途 | 影响和限制 |
| --- | --- | --- |
| [aurora-wsl-tun-mtu](optional-systemd/aurora-wsl-tun-mtu) | 监听网卡和路由事件，将符合条件且 MTU 高于 1280 的镜像网卡调到 1280 | 这是一个保守的兼容值，可能影响吞吐。停止服务不会主动升高已有网卡的 MTU |
| [aurora-wsl-tun-dns](optional-systemd/aurora-wsl-tun-dns) | 匹配 TUN 时，在 WSL 自动生成的单一 `10.255.255.254` DNS 前插入 `172.19.0.2` | 涉及 `/mnt/wsl/resolv.conf`，可能影响其他发行版。仅处理特定的自动生成格式，停止时删除自己的标记和条目 |

两个服务都需要系统权限。若使用企业 VPN、自定义 DNS、多发行版或不同的 TUN 地址，先评估影响。用户层可以独立运行，不要求安装这两个服务。

## 取舍与相关项目

- [WSL autoProxy](https://learn.microsoft.com/en-us/windows/wsl/troubleshooting) 负责将 Windows 的代理环境带入 WSL。[已有进程保留旧变量的社区报告](https://github.com/microsoft/WSL/issues/41505) 展示了为何还要处理长时间运行的终端。
- [direnv](https://direnv.net/) 适合按项目目录切换环境。网络切换时终端的工作目录通常不会变。
- [WSL2Proxy](https://github.com/wizcas/wsl2proxy) 解决 Windows 宿主机地址和代理配置问题。镜像模式可直接使用回环地址。
- [antissh](https://github.com/ccpopy/antissh) 专门处理 Antigravity 组件的代理。若单个应用完全忽略环境变量，可以单独评估这类工具。
- [Antlane](https://github.com/lprensoft/antlane) 和 [wsl-netguard](https://github.com/shanlvb/wsl-netguard) 在系统流量层管理代理。WSLRoute 的目标是复用既有代理，不引入第二个代理内核或防火墙规则。

## 验证清单

在普通 WSL 或 Ubuntu 账户下运行 `python3 -IS test_wslroute.py`。测试使用临时用户目录、模拟客户端和交互式伪终端，覆盖路由匹配、代理优先级、缓存失效、命令参数和退出码、部署与卸载、DNS 标记恢复。测试副本模拟内核版本和路由响应，用回环套接字验证端口的拒绝与监听状态。生产安装器仍检查 WSL 内核和普通用户身份。Windows 离线测试使用 PowerShell 函数模拟注册表、路由表和端口归属。

真实网络验收时，保持同一个 Bash 打开，分别进入系统代理、TUN，再切回系统代理。每次确认以下几项。

1. `wslroute status` 的模式、钩子和变量数量符合预期。若尚在等待，先让 Windows 代理完成切换。
2. `wslroute doctor` 显示预期的 IPv4 默认路由和 DNS。若未部署可选服务，显示 inactive 可能符合预期。
3. 使用 [Check-Aurora.ps1](Check-Aurora.ps1) 对照 Windows 和 WSL 的 HTTPS 及 WebSocket。代理的 CONNECT 成功、目标 TLS 握手成功、服务完成鉴权分别是三个不同的结果。
4. 用实际客户端确认新会话。若只有旧进程仍失败，重启对应的后台后再测。请勿将含有代理凭据、会话令牌或个人路径的完整日志上传到问题记录。
