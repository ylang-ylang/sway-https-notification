#!/usr/bin/env python3
"""
Sway Notification Client - HTTPS version
Send notifications to Sway from remote machines
Uses public key (server-cert.pem) from Git to verify server identity
"""

import json
import ssl
import sys
from pathlib import Path
import urllib.request
import urllib.error


# Find certificate file location
def find_cert_file():
    """
    Find server-cert.pem location
    Priority:
    1. Same directory as script
    2. ~/.config/sway/thirdparty-tool/sway-remote-notify/
    """
    script_dir = Path(__file__).parent
    cert_locations = [
        script_dir / 'server-cert.pem',  # Same directory as client script
        Path.home() / '.config/sway/thirdparty-tool/sway-remote-notify/server-cert.pem'
    ]

    for cert_path in cert_locations:
        if cert_path.exists():
            return cert_path

    return None


def send_notification(host: str, title: str, message: str, urgency: str = 'normal'):
    """
    Send notification to Sway machine

    Args:
        host: Sway machine address (IP or domain)
        title: Notification title
        message: Notification content
        urgency: Urgency level (low, normal, critical)

    Returns:
        bool: Whether successful
    """
    url = f'https://{host}:8765'

    data = {
        'title': title,
        'message': message,
        'urgency': urgency
    }

    # Find certificate file
    cert_file = find_cert_file()
    if not cert_file:
        print('Error: server-cert.pem not found', file=sys.stderr)
        print('Please ensure:', file=sys.stderr)
        print('  1. server-cert.pem is in the same directory as the client script', file=sys.stderr)
        print('  2. or certificate is in ~/.config/sway/thirdparty-tool/sway-remote-notify/', file=sys.stderr)
        return False

    try:
        # Use specified certificate to verify server (prevent MITM attacks)
        ssl_context = ssl.create_default_context(cafile=str(cert_file))
        # Disable hostname verification (for LAN environment, IP doesn't match cert CN)
        ssl_context.check_hostname = False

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
        print(f'SSL error: {e}', file=sys.stderr)
        print('Hint: Server certificate may have been updated, please copy server-cert.pem again', file=sys.stderr)
        return False
    except urllib.error.URLError as e:
        print(f'Error: {e.reason}', file=sys.stderr)
        return False
    except Exception as e:
        print(f'Error: {e}', file=sys.stderr)
        return False


def main():
    """Command line entry point"""
    if len(sys.argv) < 3:
        print('Usage: sway-notify-client.py <host> <title> <message> [urgency]')
        print('Example: sway-notify-client.py 192.168.1.100 "Claude Code" "Needs approval" critical')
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
