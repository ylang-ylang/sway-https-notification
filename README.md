# Sway Remote Notify

通过加密的 HTTPS 连接向 Sway 桌面发送通知的工具。

## 特点

✅ **HTTPS 加密传输** - 防止局域网嗅探
✅ **证书验证** - 使用 Git 中的公钥验证服务器身份，防止中间人攻击
✅ **零配置部署** - Remote 机器只需复制两个文件
✅ **支持 IP 访问** - 无需域名
✅ **开箱即用** - 首次运行自动生成证书
✅ **公钥提交** - server-cert.pem 提交到 Git，安全分发

## 快速开始

### Local 开发机（Sway 机器）

```bash
# 1. 启动服务（首次运行会自动生成证书）
systemctl --user enable --now sway-notify-server

# 2. 检查状态
systemctl --user status sway-notify-server

# 3. 本机测试
~/.config/sway/thirdparty-tool/sway-remote-notify/sway-notify-client.py \
  localhost "测试" "Hello HTTPS"
```

**首次启动输出：**
```
证书不存在，正在自动生成...
✓ 证书生成成功
  公钥: ~/.config/sway/thirdparty-tool/sway-remote-notify/server-cert.pem
  私钥: ~/.config/sway/thirdparty-tool/sway-remote-notify/server-key.pem
  有效期: 10 年

Sway Notification Server (HTTPS) running on port 8765
```

### Remote 远程机器

```bash
# 1. 复制客户端脚本和证书（两个文件都需要）
scp ylang@sway-machine:~/.config/sway/thirdparty-tool/sway-remote-notify/sway-notify-client.py \
    ~/bin/sway-notify

scp ylang@sway-machine:~/.config/sway/thirdparty-tool/sway-remote-notify/server-cert.pem \
    ~/bin/server-cert.pem

chmod +x ~/bin/sway-notify

# 2. 测试连接（替换为实际 IP）
~/bin/sway-notify 192.168.1.100 "测试" "远程通知"

# 3. 在 Claude Code Hook 中使用（见下方 Claude Code 集成章节）
```

**重要：** 客户端和证书必须在同一目录，客户端会自动查找并使用证书验证服务器。

## 使用示例

```bash
# 基本用法
sway-notify <host> <title> <message> [urgency]

# 普通通知
sway-notify 192.168.1.100 "构建完成" "项目编译成功"

# 紧急通知
sway-notify 192.168.1.100 "错误" "服务器宕机" critical

# 低优先级
sway-notify 192.168.1.100 "提醒" "记得喝水" low
```

## Claude Code 集成

Sway Remote Notify 支持作为 Claude Code 的 **PermissionRequest Hook**，实现远程授权控制。

### 工作原理

1. Claude Code 需要执行操作时触发 PermissionRequest hook
2. Hook 调用 `sway-notify-client` 并通过 stdin 传递权限请求 JSON
3. 客户端解析请求，向 Sway 桌面发送通知
4. 服务端显示通知，用户点击 Approve/Reject
5. 客户端收到用户决策，返回 JSON 给 Claude Code
6. Claude Code 根据决策执行或拒绝操作

### 智能重试机制

客户端内置智能重试，无需额外配置：

- **自动重试间隔**：1分钟 → 2分钟 → 5分钟 → 30分钟 → 1小时 → 2小时
- **每日重置**：每天 10:00 (UTC+8) 重试计数归零
- **最长等待**：7 天后自动放弃
- **状态持久化**：重启后继续重试

**使用场景：** 远程机器上的 Claude Code 需要批准，但你暂时离开桌面，重试机制会持续发送通知直到你回来批准。

### 配置方法

#### 1. 安装客户端

```bash
# 方法 1: 使用 uv（推荐）
uv tool install --from . sway-notify-client

# 方法 2: 使用 pip
pip install .

# 验证安装
which sway-notify-client
```

#### 2. 配置 Claude Code

编辑 `~/.claude/settings.json`（或项目的 `.claude/settings.json`）：

```json
{
  "hooks": {
    "PermissionRequest": [
      {
        "matcher": "*",
        "hooks": [
          {
            "type": "command",
            "command": "sway-notify-client --claude-hook 192.168.1.100",
            "timeout": 120
          }
        ]
      }
    ]
  }
}
```

**重要参数说明：**
- `--claude-hook`：明确标识为 Claude Code hook 模式
- `192.168.1.100`：替换为你的 Sway 机器 IP 地址
- `timeout: 120`：hook 超时时间（秒），建议至少 120 秒
- `matcher: "*"`：匹配所有工具调用

#### 3. 显示信息

通知会显示以下信息：

```
标题: Claude Code Permission
内容:
[项目名称] 工具名
命令/描述（前 200 字符）
```

**示例：**
```
Claude Code Permission
[stow_claude_code_cfg] Bash
git push origin main
```

### 环境变量

客户端自动读取以下 Claude Code 环境变量：

- `CLAUDE_PROJECT_DIR`：项目目录路径（用于提取项目名称）

### Hook 模式检测

客户端通过 `--claude-hook` 参数明确区分运行模式：

```bash
# Hook 模式（Claude Code 集成）
sway-notify-client --claude-hook 192.168.1.100 < stdin

# CLI 模式（命令行使用）
sway-notify-client 192.168.1.100 "标题" "消息"
```

### 测试 Hook

```bash
# 模拟 Claude Code 权限请求
echo '{
  "tool_name": "Bash",
  "tool_input": {
    "command": "git push origin main",
    "description": "Push commits to remote"
  }
}' | sway-notify-client --claude-hook 127.0.0.1
```

**预期输出：**
```
2024-01-08 10:30:15 | INFO     | Permission request from project: stow_claude_code_cfg
2024-01-08 10:30:15 | INFO     | Tool: Bash
2024-01-08 10:30:15 | INFO     | Command: git push origin main
2024-01-08 10:30:15 | INFO     | Sending notification to 127.0.0.1, waiting for response...
2024-01-08 10:30:20 | SUCCESS  | Received response: approve
2024-01-08 10:30:20 | SUCCESS  | Permission approved for: Bash
{"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
```

### 决策响应格式

客户端返回标准 Claude Code hook 响应：

**批准：**
```json
{
  "hookSpecificOutput": {
    "hookEventName": "PermissionRequest",
    "decision": {
      "behavior": "allow"
    }
  }
}
```

**拒绝：**
```json
{
  "hookSpecificOutput": {
    "hookEventName": "PermissionRequest",
    "decision": {
      "behavior": "deny"
    }
  }
}
```

### 多机器配置

每台机器在自己的 `settings.json` 中配置各自的 Sway 主机地址：

```bash
# Remote Machine A -> Sway Host 192.168.1.100
{
  "hooks": {
    "PermissionRequest": [
      {
        "matcher": "*",
        "hooks": [{"type": "command", "command": "sway-notify-client --claude-hook 192.168.1.100", "timeout": 120}]
      }
    ]
  }
}

# Remote Machine B -> Sway Host 192.168.1.101
{
  "hooks": {
    "PermissionRequest": [
      {
        "matcher": "*",
        "hooks": [{"type": "command", "command": "sway-notify-client --claude-hook 192.168.1.101", "timeout": 120}]
      }
    ]
  }
}
```

### 故障排查

**Hook 未触发：**
```bash
# 检查 Claude Code 权限配置
cat ~/.claude/settings.json

# 检查客户端可执行
which sway-notify-client

# 手动测试
echo '{"tool_name":"Test","tool_input":{}}' | sway-notify-client --claude-hook 127.0.0.1
```

**连接失败：**
```bash
# 检查网络连通性
ping 192.168.1.100
nc -zv 192.168.1.100 8765

# 检查证书
ls -l $(dirname $(which sway-notify-client))/server-cert.pem
```

**日志查看：**
- 客户端日志自动输出到 stderr
- 服务端日志：`journalctl --user -u sway-notify-server -f`

## API 参考

**端点:** `https://<host>:8765`
**Method:** `POST`
**Content-Type:** `application/json`

**请求体：**
```json
{
  "title": "通知标题",
  "message": "通知内容（必填）",
  "urgency": "normal"
}
```

**urgency 选项:** `low`, `normal`, `critical`

## 文件说明

```
sway-remote-notify/
├── sway-notify-server.py    # 服务端（首次运行自动生成证书）
├── sway-notify-client.py    # 客户端（复制到 Remote 机器）
├── generate-cert.sh          # 手动生成证书（可选）
├── .gitignore                # 忽略私钥
├── server-cert.pem           # 公钥（提交到 Git ✅）
├── server-key.pem            # 私钥（不提交，自动生成 ❌）
└── README.md                 # 本文档
```

### 为什么公钥提交到 Git？

- ✅ **方便分发** - 其他开发机可以直接使用
- ✅ **安全** - 公钥是公开的，不涉及安全问题
- ✅ **减少配置** - 无需手动复制证书文件

### 私钥安全

- 🔐 `server-key.pem` 已添加到 `.gitignore`
- 🔐 首次运行时自动生成
- 🔐 权限自动设置为 600（只有所有者可读）

## 安全说明

### 安全特性

✅ **加密传输** - TLS 加密，防止被动嗅探
✅ **证书验证** - 客户端验证服务器证书，防止中间人攻击
✅ **公钥分发** - 通过 Git 安全分发证书
✅ **自动密钥交换** - TLS 自动处理会话密钥

### 工作原理

```
1. 服务端首次启动生成证书对（公钥 + 私钥）
2. 公钥（server-cert.pem）提交到 Git
3. 远程机器从 Git 获取公钥
4. 客户端使用公钥验证服务器身份
5. TLS 握手建立加密连接
```

### 安全限制

⚠️ **无身份认证** - 任何持有证书的人都可发送通知
⚠️ **证书更新** - 重新生成证书后需要重新分发公钥

### 对比其他方案

| 方案 | 加密 | 防嗅探 | 防中间人 | 配置复杂度 |
|------|------|--------|----------|-----------|
| **当前方案（证书验证）** | ✅ | ✅ | ✅ | ⭐⭐ |
| 禁用证书验证 | ✅ | ✅ | ❌ | ⭐ |
| CA 签名证书 | ✅ | ✅ | ✅ | ⭐⭐⭐⭐ |
| HTTP 明文 | ❌ | ❌ | ❌ | ⭐ |

### 适用场景

✅ 家庭/办公室内网
✅ 受信任的局域网环境
✅ 主要防护被动嗅探

### 不适用场景

❌ 公共 WiFi
❌ 不可信网络
❌ 需要强身份认证的场景

## 故障排查

### 服务端问题

```bash
# 查看日志
journalctl --user -u sway-notify-server -f

# 检查证书
ls -l ~/.config/sway/thirdparty-tool/sway-remote-notify/*.pem

# 重新生成证书
rm ~/.config/sway/thirdparty-tool/sway-remote-notify/server-*.pem
systemctl --user restart sway-notify-server

# 手动运行调试
python3 ~/.config/sway/thirdparty-tool/sway-remote-notify/sway-notify-server.py
```

### 客户端问题

```bash
# 测试连通性
nc -zv <sway-host> 8765

# SSL 连接测试
openssl s_client -connect <sway-host>:8765

# 检查防火墙
sudo firewall-cmd --list-ports  # Fedora
sudo ufw status                  # Ubuntu
```

### 通知不显示

```bash
# 检查 notify-send
which notify-send
notify-send "测试" "Hello"

# 检查 Wayland 环境
echo $WAYLAND_DISPLAY
```

## Systemd 服务

位置：`~/.config/systemd/user/sway-notify-server.service`

```bash
# 启动服务
systemctl --user start sway-notify-server

# 开机自启
systemctl --user enable sway-notify-server

# 查看状态
systemctl --user status sway-notify-server

# 查看日志
journalctl --user -u sway-notify-server -f

# 重启服务
systemctl --user restart sway-notify-server
```

## 依赖

- Python 3 (标准库)
- `openssl` (生成证书)
- `notify-send` (libnotify)
- Sway/Wayland 环境

## 许可证

MIT
