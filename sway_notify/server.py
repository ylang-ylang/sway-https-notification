#!/usr/bin/env python3
"""
Sway Notification Server - Async HTTPS version
Receives notification requests from remote machines and displays them in Sway
Supports interactive notifications: shows swaynag for user approval/rejection after clicking notification
Supports concurrent notification processing
"""

import asyncio
import json
import os
import signal
import ssl
import subprocess
import threading
from pathlib import Path
from aiohttp import web
import dbus
import dbus.mainloop.glib
from gi.repository import GLib
from loguru import logger

# Configuration
PORT = 8765
CERT_DIR = Path.home() / '.config/sway/thirdparty-tool/sway-remote-notify'  # Keep original path
CERT_FILE = CERT_DIR / 'server-cert.pem'
KEY_FILE = CERT_DIR / 'server-key.pem'
PID_FILE = Path.home() / '.local/run/sway-remote-notify/server.pid'  # Separate PID location

# Store pending notification responses
# notification_id -> asyncio.Future
pending_notifications = {}


class NotificationManager:
    """Notification Manager - Handles D-Bus signals"""

    def __init__(self, loop):
        self.loop = loop  # asyncio event loop
        self.bus = None
        self.notify_interface = None

    def initialize(self):
        """Initialize D-Bus connection (in GLib thread)"""
        # Initialize D-Bus GLib main loop
        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        self.bus = dbus.SessionBus()

        # Get notification service
        notify = self.bus.get_object('org.freedesktop.Notifications',
                                      '/org/freedesktop/Notifications')
        self.notify_interface = dbus.Interface(notify, 'org.freedesktop.Notifications')

        # Connect to NotificationClosed signal
        self.bus.add_signal_receiver(
            self._on_notification_closed,
            signal_name='NotificationClosed',
            dbus_interface='org.freedesktop.Notifications'
        )

    def _on_notification_closed(self, notification_id, reason):
        """Handle NotificationClosed signal"""
        # If this is a notification we're tracking
        if notification_id in pending_notifications:
            future = pending_notifications[notification_id]

            # Set Future result in asyncio loop
            self.loop.call_soon_threadsafe(future.set_result, reason)

    async def send_notification(self, title, message, urgency='normal'):
        """
        Send notification and wait for user response

        Returns: ('approve'|'reject'|'timeout'|'dismiss')
        """
        # Send notification in GLib thread
        notification_id = await self.loop.run_in_executor(
            None,
            self.notify_interface.Notify,
            'sway-remote-notify',  # app_name
            0,                      # replaces_id
            '',                     # app_icon
            title,                  # summary
            message,                # body
            [],                     # actions (empty)
            {},                     # hints
            30000                   # timeout (30 seconds)
        )

        logger.info(f"Sent notification ID {notification_id}: {title}")

        # Create Future to wait for notification close
        future = self.loop.create_future()
        pending_notifications[notification_id] = future

        try:
            # Wait for notification to close (max 60 seconds)
            reason = await asyncio.wait_for(future, timeout=60.0)

            logger.info(f"Notification {notification_id} closed, reason: {reason}")

            # Handle based on close reason
            if reason == 2:  # User actively closed
                # Show swaynag to ask for approval/rejection
                result = await self._show_swaynag(title, message)
                return result
            elif reason == 1:  # Timeout
                logger.info(f"Notification {notification_id} timed out, auto-reject")
                return 'timeout'
            else:
                logger.info(f"Notification {notification_id} closed by other means, reject")
                return 'dismiss'

        except asyncio.TimeoutError:
            logger.warning(f"Waiting for notification {notification_id} response timed out")
            return 'timeout'

        finally:
            # Cleanup
            pending_notifications.pop(notification_id, None)

    async def _show_swaynag(self, title, message):
        """
        Show swaynag for user choice

        Returns: 'approve' or 'reject'
        """
        logger.info(f"Showing swaynag: {title}")

        # Create temporary file to store user choice
        import tempfile
        import os

        result_file = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.txt')
        result_file.close()
        result_path = result_file.name

        try:
            # Run swaynag with shell commands for buttons
            proc = await asyncio.create_subprocess_exec(
                'swaynag',
                '-m', f'{title}\n\n{message}',
                '-b', '✓ Approve', f'sh -c "echo approve > {result_path} && pkill -9 swaynag"',
                '-b', '✗ Reject', f'sh -c "echo reject > {result_path} && pkill -9 swaynag"'
            )

            # Wait for swaynag to exit
            await proc.wait()

            # Read result file
            try:
                with open(result_path, 'r') as f:
                    result = f.read().strip()

                if result == 'approve':
                    logger.info("User approved")
                    return 'approve'
                else:
                    logger.info("User rejected")
                    return 'reject'
            except FileNotFoundError:
                # User closed swaynag directly (Esc or close button)
                logger.info("User cancelled")
                return 'reject'

        finally:
            # Cleanup temporary file
            try:
                os.unlink(result_path)
            except:
                pass


# Global notification manager
notification_manager = None
glib_thread = None


def run_glib_loop():
    """Run GLib main loop in separate thread"""
    loop = GLib.MainLoop()
    loop.run()


async def handle_notification(request):
    """Handle notification request"""
    try:
        data = await request.json()

        title = data.get('title', 'Notification')
        message = data.get('message', '')
        urgency = data.get('urgency', 'normal')

        if not message:
            return web.json_response({'error': 'message is required'}, status=400)

        # Send notification and wait for response (async, non-blocking)
        result = await notification_manager.send_notification(title, message, urgency)

        logger.info(f"✓ {request.remote}: {title} -> {result}")

        return web.json_response({
            'status': 'ok',
            'result': result
        })

    except json.JSONDecodeError:
        return web.json_response({'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return web.json_response({'error': str(e)}, status=500)


async def health_check(request):
    """Health check endpoint"""
    return web.Response(text='OK')


def generate_certificate():
    """Auto-generate self-signed certificate"""
    logger.info('Certificate not found, generating...')

    # Ensure directory exists
    CERT_DIR.mkdir(parents=True, exist_ok=True)

    # Generate certificate using openssl
    try:
        subprocess.run([
            'openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
            '-keyout', str(KEY_FILE),
            '-out', str(CERT_FILE),
            '-days', '3650',
            '-subj', '/CN=sway-notify-server'
        ], check=True, capture_output=True, text=True)

        # Set permissions
        KEY_FILE.chmod(0o600)
        CERT_FILE.chmod(0o644)

        logger.success(f'Certificate generated successfully')
        logger.info(f'  Public key: {CERT_FILE}')
        logger.info(f'  Private key: {KEY_FILE}')
        logger.info(f'  Valid for: 10 years')

    except subprocess.CalledProcessError as e:
        logger.error(f'Certificate generation failed')
        logger.error(f'stderr: {e.stderr}')
        exit(1)
    except FileNotFoundError:
        logger.error('openssl not installed')
        logger.info('Install with: sudo pacman -S openssl')
        exit(1)


def kill_existing_server():
    """Kill existing server if running"""
    if not PID_FILE.exists():
        return

    try:
        with open(PID_FILE, 'r') as f:
            old_pid = int(f.read().strip())

        # Check if process exists
        try:
            os.kill(old_pid, 0)  # Test if process exists
            logger.warning(f"Found existing server (PID: {old_pid}), killing it...")
            os.kill(old_pid, signal.SIGTERM)

            # Wait a bit for graceful shutdown
            import time
            time.sleep(0.5)

            # Force kill if still alive
            try:
                os.kill(old_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass  # Already dead

            logger.info("Old server killed")
        except ProcessLookupError:
            # Process doesn't exist, just clean up PID file
            pass

    except (ValueError, FileNotFoundError):
        pass
    finally:
        # Remove stale PID file
        try:
            PID_FILE.unlink()
        except FileNotFoundError:
            pass


def write_pid_file():
    """Write current process PID to file"""
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(PID_FILE, 'w') as f:
        f.write(str(os.getpid()))


def cleanup_pid_file():
    """Remove PID file on exit"""
    try:
        PID_FILE.unlink()
    except FileNotFoundError:
        pass


async def async_main():
    """Async main function"""
    global notification_manager, glib_thread

    # Kill existing server if any
    kill_existing_server()

    # Write our PID
    write_pid_file()

    # Check and auto-generate certificate
    if not CERT_FILE.exists() or not KEY_FILE.exists():
        generate_certificate()

    # Get current asyncio loop
    loop = asyncio.get_event_loop()

    # Start GLib main loop thread
    glib_thread = threading.Thread(target=run_glib_loop, daemon=True)
    glib_thread.start()

    # Wait for GLib thread to start
    await asyncio.sleep(0.5)

    # Initialize notification manager
    notification_manager = NotificationManager(loop)
    await loop.run_in_executor(None, notification_manager.initialize)

    # Create web application
    app = web.Application()
    app.router.add_post('/', handle_notification)
    app.router.add_get('/health', health_check)

    # Configure SSL
    ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ssl_context.load_cert_chain(CERT_FILE, KEY_FILE)

    # Start server
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', PORT, ssl_context=ssl_context)
    await site.start()

    logger.success(f'Sway Notification Server (Async HTTPS) running on port {PORT}')
    logger.info(f'Certificate: {CERT_FILE}')
    logger.info('Supports concurrent notification processing')

    # Keep running
    try:
        await asyncio.Event().wait()
    except KeyboardInterrupt:
        logger.info('\nServer stopped')


def main():
    """Command line entry point"""
    asyncio.run(async_main())


if __name__ == '__main__':
    main()



