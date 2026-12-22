#!/usr/bin/env python3
"""WSL2 wrapper around counhopig/xiaomipad-8pro-macos-linux tools/installer/main.py.

Replaces POSIX /dev/ttyACM* with a Windows TCP loopback COM bridge (win-com-bridge.py)
and chunks tablet->host reads/downloads (128-256 KiB + gzip CRC retry) to prevent
Windows usbser.sys RX buffer drops while keeping official installer logic untouched.

Environment variables:
  UPSTREAM_REPO   Path to xiaomipad-8pro-macos-linux (default: ~/piano-macos/xiaomipad-8pro-macos-linux)
  WIN_PYTHON      WSL path to Windows python.exe with pyserial (default: python.exe)
  WIN_BRIDGE_PY   Windows path to win-com-bridge.py (required)
  BOARD           Optional board directory override (e.g., ~/piano-macos/board-piano-1.0.0)
"""
import base64
import binascii
from collections import deque
import gzip
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import time
import zlib

REPO = Path(os.environ.get('UPSTREAM_REPO', str(Path.home() / 'piano-macos/xiaomipad-8pro-macos-linux')))
WIN_PY = os.environ.get('WIN_PYTHON', 'python.exe')
WIN_BRIDGE = os.environ.get('WIN_BRIDGE_PY', '')

if not WIN_BRIDGE:
    sys.exit('Set WIN_BRIDGE_PY to the Windows path of scripts/win-com-bridge.py')

sys.path.insert(0, str(REPO / 'tools/installer'))
import transport


class WinSerial(transport.Serial):
    def __init__(self, path=None, timeout=120, serial=None):
        self.proc = subprocess.Popen(
            [WIN_PY, '-u', WIN_BRIDGE, serial or '', str(timeout)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        ready = self.proc.stderr.readline().decode(errors='replace').strip()
        if not ready.startswith('BRIDGE_READY '):
            rest = self.proc.stderr.read().decode(errors='replace').strip()
            self.proc.wait()
            raise TimeoutError(f'Windows serial bridge failed: {ready} {rest}'.strip())
        _, com_dev, tcp_port = ready.split()[:3]
        print(f'HOST BRIDGE_READY {com_dev} tcp://127.0.0.1:{tcp_port}', flush=True)
        self.sock = socket.create_connection(('127.0.0.1', int(tcp_port)), timeout=15)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock.setblocking(False)
        self.fd = self.sock.fileno()
        self.partial = b''
        self.lines = deque()
        self.sequence = 0

    def close(self):
        if getattr(self, 'sock', None) is not None:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        if getattr(self, 'proc', None) is not None:
            try:
                self.proc.stderr.close()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.proc = None

    def write(self, data, deadline):
        view = memoryview(data)
        while view:
            rem = deadline - time.monotonic()
            if rem <= 0 or not select.select([], [self.fd], [], rem)[1]:
                raise TimeoutError('Serial write timed out')
            written = self.sock.send(view)
            if not written:
                raise ConnectionError('Bridge socket closed')
            view = view[written:]

    def line(self, deadline):
        while not self.lines:
            rem = deadline - time.monotonic()
            if rem <= 0 or not select.select([self.fd], [], [], rem)[0]:
                raise TimeoutError('Serial response timed out')
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                raise ConnectionError('Installer serial disconnected')
            *complete, self.partial = (self.partial + chunk).split(b'\n')
            self.lines.extend(complete)
        return self.lines.popleft().rstrip(b'\r')

    def download(self, remote, local):
        """Chunked download (256 KiB) with gzip CRC verification + retries for Windows usbser.sys."""
        q = transport.quote(remote)
        size_out = self.run(
            f'if [ -b {q} ]; then blockdev --getsize64 {q}; else stat -c %s {q}; fi',
            quiet=True,
        )
        total = int(size_out.strip())
        chunk_bytes = 256 * 1024
        bs = 4096
        print(f'SERIAL download {remote} -> {local} ({total} bytes, chunked)', flush=True)
        out = bytearray()
        offset = 0
        while offset < total:
            want = min(chunk_bytes, total - offset)
            skip_blocks = offset // bs
            cnt = (want + bs - 1) // bs
            for attempt in range(6):
                try:
                    encoded = self.run(
                        f'dd if={q} bs={bs} skip={skip_blocks} count={cnt} 2>/dev/null '
                        f'| head -c {want} | gzip -c | base64',
                        timeout=120,
                        quiet=True,
                    )
                    piece = gzip.decompress(base64.b64decode(encoded))
                    if len(piece) != want:
                        raise OSError(f'short piece {len(piece)} != {want}')
                    out.extend(piece)
                    break
                except (binascii.Error, EOFError, OSError, zlib.error, RuntimeError) as exc:
                    if attempt == 5:
                        raise RuntimeError(
                            f'Download of {remote} failed at offset {offset}: {exc}'
                        ) from None
                    time.sleep(0.2)
            offset += want
        with Path(local).open('xb') as stream:
            stream.write(out)
            stream.flush()
            os.fsync(stream.fileno())


def main():
    transport.preflight = lambda: None
    transport.Serial = WinSerial

    import main as installer_main
    installer_main.Serial = WinSerial

    orig_read_macos = installer_main.Installer.read_macos

    def chunked_read_macos(self, blocks):
        blocks = sorted(set(blocks))
        result = {}
        batch_size = 32  # 128 KiB per read -> prevents Windows usbser.sys RX overflow
        for i in range(0, len(blocks), batch_size):
            batch = blocks[i:i + batch_size]
            for attempt in range(6):
                try:
                    result.update(orig_read_macos(self, batch))
                    break
                except RuntimeError as exc:
                    if 'Reading the macos partition failed' not in str(exc) or attempt == 5:
                        raise
                    time.sleep(0.2)
        return result

    installer_main.Installer.read_macos = chunked_read_macos
    sys.exit(installer_main.cli())


if __name__ == '__main__':
    main()
