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

# 3. 在 Claude Code Hook 中使用
# ~/.config/claude-code/settings.json:
{
  "hooks": {
    "user-prompt-submit": {
      "command": "~/bin/sway-notify 192.168.1.100 'Claude Code' '等待批准' critical"
    }
  }
}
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
