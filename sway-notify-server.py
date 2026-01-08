#!/usr/bin/env python3
"""
Sway Notification Server - HTTPS 版本
接收来自远程机器的通知请求并在 Sway 中显示
使用 HTTPS 加密传输
"""

import json
import subprocess
import ssl
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

PORT = 8765
CERT_DIR = Path.home() / '.config/sway/thirdparty-tool/sway-remote-notify'
CERT_FILE = CERT_DIR / 'server-cert.pem'
KEY_FILE = CERT_DIR / 'server-key.pem'


class NotificationHandler(BaseHTTPRequestHandler):
    """HTTP 请求处理器"""

    def do_POST(self):
        """处理 POST 请求"""
        try:
            # 读取请求
            content_length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(content_length)
            data = json.loads(body)

            # 提取参数
            title = data.get('title', 'Notification')
            message = data.get('message', '')
            urgency = data.get('urgency', 'normal')  # low, normal, critical

            if not message:
                self.send_error(400, 'message is required')
                return

            # 发送通知
            subprocess.run([
                'notify-send',
                '-u', urgency,
                title,
                message
            ], check=True)

            # 返回成功
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'OK')

            print(f"✓ {self.client_address[0]}: {title} - {message}")

        except json.JSONDecodeError:
            self.send_error(400, 'Invalid JSON')
        except Exception as e:
            self.send_error(500, str(e))

    def do_GET(self):
        """健康检查"""
        if self.path == '/health':
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'OK')
        else:
            self.send_error(404)

    def log_message(self, format, *args):
        """静默 HTTP 日志"""
        pass


def generate_certificate():
    """自动生成自签名证书"""
    import subprocess

    print('证书不存在，正在自动生成...')

    # 确保目录存在
    CERT_DIR.mkdir(parents=True, exist_ok=True)

    # 使用 openssl 生成证书
    try:
        subprocess.run([
            'openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
            '-keyout', str(KEY_FILE),
            '-out', str(CERT_FILE),
            '-days', '3650',
            '-subj', '/CN=sway-notify-server'
        ], check=True, capture_output=True, text=True)

        # 设置权限
        KEY_FILE.chmod(0o600)
        CERT_FILE.chmod(0o644)

        print(f'✓ 证书生成成功')
        print(f'  公钥: {CERT_FILE}')
        print(f'  私钥: {KEY_FILE}')
        print(f'  有效期: 10 年')
        print()

    except subprocess.CalledProcessError as e:
        print(f'错误: 证书生成失败')
        print(f'stderr: {e.stderr}')
        exit(1)
    except FileNotFoundError:
        print('错误: openssl 未安装')
        print('请安装: sudo pacman -S openssl')
        exit(1)


if __name__ == '__main__':
    # 检查并自动生成证书
    if not CERT_FILE.exists() or not KEY_FILE.exists():
        generate_certificate()

    # 创建 HTTPS 服务器
    server = HTTPServer(('0.0.0.0', PORT), NotificationHandler)

    # 配置 SSL
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(CERT_FILE, KEY_FILE)
    server.socket = context.wrap_socket(server.socket, server_side=True)

    print(f'Sway Notification Server (HTTPS) running on port {PORT}')
    print(f'证书: {CERT_FILE}')

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nServer stopped')
