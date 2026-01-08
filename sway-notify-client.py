#!/usr/bin/env python3
"""
Sway Notification Client - HTTPS 版本
从远程机器向 Sway 发送通知
使用 Git 中的公钥（server-cert.pem）验证服务器身份
"""

import json
import ssl
import sys
from pathlib import Path
import urllib.request
import urllib.error


# 查找证书文件位置
def find_cert_file():
    """
    查找 server-cert.pem 位置
    优先级：
    1. 脚本同目录
    2. ~/.config/sway/thirdparty-tool/sway-remote-notify/
    """
    script_dir = Path(__file__).parent
    cert_locations = [
        script_dir / 'server-cert.pem',  # 和客户端脚本同目录
        Path.home() / '.config/sway/thirdparty-tool/sway-remote-notify/server-cert.pem'
    ]

    for cert_path in cert_locations:
        if cert_path.exists():
            return cert_path

    return None


def send_notification(host: str, title: str, message: str, urgency: str = 'normal'):
    """
    发送通知到 Sway 机器

    Args:
        host: Sway 机器地址（IP 或域名）
        title: 通知标题
        message: 通知内容
        urgency: 紧急程度 (low, normal, critical)

    Returns:
        bool: 是否成功
    """
    url = f'https://{host}:8765'

    data = {
        'title': title,
        'message': message,
        'urgency': urgency
    }

    # 查找证书文件
    cert_file = find_cert_file()
    if not cert_file:
        print('错误: 找不到 server-cert.pem', file=sys.stderr)
        print('请确保：', file=sys.stderr)
        print('  1. server-cert.pem 和客户端脚本在同一目录', file=sys.stderr)
        print('  2. 或者证书在 ~/.config/sway/thirdparty-tool/sway-remote-notify/', file=sys.stderr)
        return False

    try:
        # 使用指定证书验证服务器（防止中间人攻击）
        ssl_context = ssl.create_default_context(cafile=str(cert_file))

        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode(),
            headers={'Content-Type': 'application/json'},
            method='POST'
        )

        with urllib.request.urlopen(req, timeout=5, context=ssl_context) as response:
            if response.status == 200:
                return True
            else:
                print(f'Error: HTTP {response.status}', file=sys.stderr)
                return False

    except ssl.SSLError as e:
        print(f'SSL 错误: {e}', file=sys.stderr)
        print('提示: 服务器证书可能已更新，请重新复制 server-cert.pem', file=sys.stderr)
        return False
    except urllib.error.URLError as e:
        print(f'Error: {e.reason}', file=sys.stderr)
        return False
    except Exception as e:
        print(f'Error: {e}', file=sys.stderr)
        return False


def main():
    """命令行入口"""
    if len(sys.argv) < 3:
        print('Usage: sway-notify-client.py <host> <title> <message> [urgency]')
        print('Example: sway-notify-client.py 192.168.1.100 "Claude Code" "需要批准" critical')
        sys.exit(1)

    host = sys.argv[1]
    title = sys.argv[2]
    message = sys.argv[3]
    urgency = sys.argv[4] if len(sys.argv) > 4 else 'normal'

    if send_notification(host, title, message, urgency):
        print(f'✓ Notification sent to {host}')
        sys.exit(0)
    else:
        print(f'✗ Failed to send notification', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
