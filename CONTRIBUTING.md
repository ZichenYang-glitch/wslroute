# Contributing to WSLRoute

[中文使用指南](README.md) · [English guide](README.en.md) · [设计与兼容性](DESIGN.md)

## 报告问题

请描述 Windows 端的模式、WSL 网络模式、发行版、Bash 版本、切换顺序、期望结果和实际结果。说明客户端通过交互式终端还是后台服务启动。建议提供脱敏后的 `wslroute status` 输出。如果问题仅在某个代理软件出现，请注明是否有 HTTP 端口，以及 TUN 路由是否带有网关。

请勿上传账户、密钥、完整日志、工作区标识、Shell 配置或安装备份。示例地址请用虚构值。请将实机结果与模拟测试分开标注。

## Reproduce a failure

Describe your Windows proxy mode, WSL networking mode, Linux distribution, Bash version and exact switch sequence. Include expected and observed behavior, how the client was launched and a redacted `wslroute status`. For client-specific issues, tell us whether the listener supports HTTP and whether the TUN route includes a gateway.

Keep credentials, account details, workspace IDs, full logs, shell profiles and backups private. Replace identifying network details with examples. Distinguish a real WSL test from simulated results.

## Test a change

From the checkout in Ubuntu or WSL, run as a regular user.

```bash
for file in wslroute hook.bash route.bash examples/multica/codex optional-systemd/aurora-wsl-tun-mtu; do
    bash -n "$file" || exit 1
done
python3 -IS test_wslroute.py
git diff --check
```

From Windows PowerShell or PowerShell 7, run the standalone fixture tests.

```powershell
.\tests\test-windows.ps1
```

The tests use temporary directories and local fixtures. No proxy subscription or model account is required. Keep new tests independent of external connectivity and the runner's real shell profile.

## Submit a change

- Explain the observation that led to the change and include a regression test when possible.
- Preserve custom proxy settings and leave uncertain route decisions unchanged.
- Document user-visible changes in both READMEs. Note any assumptions about TUN routing, process lifetime or Windows integration.
- State which tests you ran. For a host check, include whether a single Bash session survived proxy → TUN → proxy and whether a newly started process got the expected environment.
