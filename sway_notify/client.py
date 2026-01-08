#!/usr/bin/env python3
"""
Sway Notification Client - HTTPS version with retry mechanism
Send notifications to Sway from remote machines with intelligent retry
Uses public key (server-cert.pem) from Git to verify server identity
Supports Claude Code PermissionRequest hook integration
"""

import json
import ssl
import sys
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
import urllib.request
import urllib.error
from loguru import logger


# Configuration
TIMEZONE = timezone(timedelta(hours=8))  # UTC+8 (China Standard Time)
RESET_HOUR = 10  # Daily reset at 10:00 (UTC+8)
MAX_DAYS = 7  # Give up after 7 days
RETRY_INTERVALS = [60, 120, 300, 1800, 3600, 7200]  # 1min, 2min, 5min, 30min, 1h, 2h
STATE_DIR = Path.home() / '.local/state/sway-remote-notify'


class NotificationState:
    """Manages notification retry state"""

    def __init__(self, identifier: str):
        self.identifier = identifier
        self.state_file = STATE_DIR / f"{identifier}.json"
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.state = self._load_state()

    def _load_state(self):
        """Load state from file"""
        if not self.state_file.exists():
            now = datetime.now(TIMEZONE)
            return {
                'retry_count': 0,
                'start_date': now.isoformat(),
                'last_reset_date': now.date().isoformat()
            }

        try:
            with open(self.state_file, 'r') as f:
                return json.load(f)
        except:
            now = datetime.now(TIMEZONE)
            return {
                'retry_count': 0,
                'start_date': now.isoformat(),
                'last_reset_date': now.date().isoformat()
            }

    def _save_state(self):
        """Save state to file"""
        with open(self.state_file, 'w') as f:
            json.dump(self.state, f, indent=2)

    def should_continue(self):
        """Check if should continue retrying"""
        start_date = datetime.fromisoformat(self.state['start_date'])
        now = datetime.now(TIMEZONE)
        days_elapsed = (now - start_date).days

        if days_elapsed >= MAX_DAYS:
            logger.warning(f"Reached maximum retry period ({MAX_DAYS} days), giving up")
            return False

        return True

    def check_daily_reset(self):
        """Check and perform daily reset if needed"""
        now = datetime.now(TIMEZONE)
        last_reset_date = datetime.fromisoformat(self.state['last_reset_date']).date()
        today = now.date()

        # If it's a new day and current time is past reset hour (UTC+8)
        if today > last_reset_date and now.hour >= RESET_HOUR:
            logger.info("Daily reset at 10:00 (UTC+8), resetting retry count")
            self.state['retry_count'] = 0
            self.state['last_reset_date'] = today.isoformat()
            self._save_state()

    def get_retry_interval(self):
        """Get current retry interval in seconds"""
        retry_count = self.state['retry_count']
        if retry_count >= len(RETRY_INTERVALS):
            return None  # No more retries
        return RETRY_INTERVALS[retry_count]

    def increment_retry(self):
        """Increment retry count"""
        self.state['retry_count'] += 1
        self._save_state()

    def clear(self):
        """Clear state (when notification is approved/rejected)"""
        if self.state_file.exists():
            self.state_file.unlink()


def find_cert_file():
    """
    Find server-cert.pem location
    Priority:
    1. Same directory as script
    2. ~/.config/sway/thirdparty-tool/sway-remote-notify/
    """
    script_dir = Path(__file__).parent
    cert_locations = [
        script_dir / 'server-cert.pem',
        Path.home() / '.config/sway/thirdparty-tool/sway-remote-notify/server-cert.pem'
    ]

    for cert_path in cert_locations:
        if cert_path.exists():
            return cert_path

    return None


def send_notification_with_wait(host: str, title: str, message: str, urgency: str = 'normal', timeout: int = 120):
    """
    Send notification and wait for user response

    Args:
        host: Sway machine address
        title: Notification title
        message: Notification content
        urgency: Urgency level
        timeout: Wait timeout in seconds (should be > 60s to allow user response)

    Returns:
        str: 'approve', 'reject', 'timeout', 'dismiss', or None (on error)
    """
    url = f'https://{host}:8765'

    data = {
        'title': title,
        'message': message,
        'urgency': urgency
    }

    cert_file = find_cert_file()
    if not cert_file:
        logger.error('server-cert.pem not found')
        logger.info('Please ensure:')
        logger.info('  1. server-cert.pem is in the same directory as the client script')
        logger.info('  2. or certificate is in ~/.config/sway/thirdparty-tool/sway-remote-notify/')
        return None

    try:
        ssl_context = ssl.create_default_context(cafile=str(cert_file))
        ssl_context.check_hostname = False

        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode(),
            headers={'Content-Type': 'application/json'},
            method='POST'
        )

        logger.info(f"Sending notification to {host}, waiting for response...")

        with urllib.request.urlopen(req, timeout=timeout, context=ssl_context) as response:
            if response.status == 200:
                result_data = json.loads(response.read().decode())
                result = result_data.get('result', 'unknown')
                logger.success(f"Received response: {result}")
                return result
            else:
                logger.error(f'HTTP {response.status}')
                return None

    except ssl.SSLError as e:
        logger.error(f'SSL error: {e}')
        logger.info('Hint: Server certificate may have been updated')
        return None
    except urllib.error.URLError as e:
        if 'timed out' in str(e.reason):
            logger.warning(f'Request timed out after {timeout}s')
            return 'timeout'
        logger.error(f'Connection error: {e.reason}')
        return None
    except Exception as e:
        logger.error(f'Unexpected error: {e}')
        return None


def send_with_retry(host: str, title: str, message: str, urgency: str = 'normal', identifier: str = None):
    """
    Send notification with intelligent retry mechanism

    Args:
        host: Sway machine address
        title: Notification title
        message: Notification content
        urgency: Urgency level
        identifier: Unique identifier for this notification (for state tracking)

    Returns:
        bool: True if approved, False otherwise
    """
    if not identifier:
        identifier = f"{host}_{title}_{int(time.time())}"

    state = NotificationState(identifier)

    # Check if should continue (within 7 days)
    if not state.should_continue():
        return False

    # Check daily reset
    state.check_daily_reset()

    while True:
        # Send notification and wait for response
        result = send_notification_with_wait(host, title, message, urgency, timeout=120)

        if result == 'approve':
            logger.success("User approved the request")
            state.clear()
            return True

        if result == 'reject':
            logger.info("User rejected the request")
            state.clear()
            return False

        # Get retry interval
        retry_interval = state.get_retry_interval()

        if retry_interval is None:
            logger.warning("Exhausted all retry intervals for today")
            return False

        # Log retry info
        retry_count = state.state['retry_count']
        interval_mins = retry_interval / 60
        logger.info(f"No response (result: {result}), retry {retry_count + 1} in {interval_mins:.0f} minute(s)")

        # Wait for retry interval
        time.sleep(retry_interval)

        # Increment retry count
        state.increment_retry()

        # Check if should continue before next retry
        if not state.should_continue():
            logger.warning("Reached maximum retry period, giving up")
            return False

        # Check daily reset before next retry
        state.check_daily_reset()


def main():
    """Command line entry point"""

    # Check if running in Claude Code hook mode (--hook flag or exactly 1 arg with stdin)
    if len(sys.argv) == 2 and not sys.stdin.isatty():
        # Hook mode: sway-notify-client <host> < stdin
        claude_hook_mode()
        return

    # Normal CLI mode
    if len(sys.argv) < 3:
        logger.error('Usage: sway-notify-client <host> <title> <message> [urgency] [identifier]')
        logger.info('Example: sway-notify-client 192.168.1.100 "Claude Code" "Needs approval" critical my-task-123')
        logger.info('Hook mode: sway-notify-client <host> < stdin')
        sys.exit(1)

    host = sys.argv[1]
    title = sys.argv[2]
    message = sys.argv[3]
    urgency = sys.argv[4] if len(sys.argv) > 4 else 'normal'
    identifier = sys.argv[5] if len(sys.argv) > 5 else None

    if send_with_retry(host, title, message, urgency, identifier):
        logger.success("Request approved")
        sys.exit(0)
    else:
        logger.error("Request not approved")
        sys.exit(1)


def claude_hook_mode():
    """
    Claude Code PermissionRequest hook mode
    Reads permission request from stdin (JSON), sends notification, returns decision

    Usage: sway-notify-client <host> (reads permission request from stdin)
    """
    try:
        import os

        # Get host from command line argument
        if len(sys.argv) < 2:
            logger.error("Claude hook mode requires host argument")
            logger.error("Usage: sway-notify-client <host> < stdin")
            sys.exit(0)

        host = sys.argv[1]

        # Read permission request from stdin
        request = json.load(sys.stdin)

        # Extract information from Claude request
        tool_name = request.get('tool_name', 'Unknown')
        tool_input = request.get('tool_input', {})
        command = tool_input.get('command', '')
        description = tool_input.get('description', '')

        # Get project directory from environment
        project_dir = os.environ.get('CLAUDE_PROJECT_DIR', 'Unknown')
        project_name = Path(project_dir).name if project_dir != 'Unknown' else 'Unknown'

        # Construct detailed message with project info and command
        if command:
            # Show project name and command for Bash tools
            message = f"[{project_name}] {tool_name}\n{command[:200]}"
        elif description:
            message = f"[{project_name}] {tool_name}\n{description[:200]}"
        else:
            message = f"[{project_name}] {tool_name} operation"

        # Log the request details
        logger.info(f"Permission request from project: {project_name}")
        logger.info(f"Tool: {tool_name}")
        if command:
            logger.info(f"Command: {command}")

        # Send notification and wait for response
        identifier = f"claude-permission-{int(time.time())}"
        approved = send_with_retry(host, "Claude Code Permission", message, "critical", identifier)

        # Return decision to Claude Code
        if approved:
            decision = {
                "hookSpecificOutput": {
                    "hookEventName": "PermissionRequest",
                    "decision": {
                        "behavior": "allow"
                    }
                }
            }
            logger.success(f"Permission approved for: {tool_name}")
            print(json.dumps(decision))
            sys.exit(0)
        else:
            decision = {
                "hookSpecificOutput": {
                    "hookEventName": "PermissionRequest",
                    "decision": {
                        "behavior": "deny"
                    }
                }
            }
            logger.warning(f"Permission denied for: {tool_name}")
            print(json.dumps(decision))
            sys.exit(0)

    except Exception as e:
        logger.error(f"Claude hook mode error: {e}")
        # On error, let user decide manually (return nothing)
        sys.exit(0)


if __name__ == '__main__':
    main()
