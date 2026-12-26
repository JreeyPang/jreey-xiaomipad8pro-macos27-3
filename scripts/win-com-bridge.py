#!/usr/bin/env python3
"""Windows TCP loopback bridge for the Xiaomi Pad 8 Pro RAM installer USB ACM port (1d6b:0104).

Run with Windows Python (pyserial installed) when WSL2 uses networkingMode=mirrored and
usbipd is unavailable or blocked by host USB filter drivers (e.g., hrdevmon).
"""
import os
import queue
import socket
import sys
import threading
import time

try:
    import serial
    import serial.tools.list_ports
except ImportError as exc:
    sys.stderr.write(f'Missing pyserial in Windows Python: {exc}\n')
    sys.stderr.flush()
    sys.exit(1)


def main():
    target_serial = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None
    timeout = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0

    deadline = time.monotonic() + timeout
    port_dev = None
    while time.monotonic() < deadline:
        ports = [
            p for p in serial.tools.list_ports.comports()
            if (p.vid, p.pid) == (0x1D6B, 0x0104)
        ]
        if target_serial:
            matched = [
                p for p in ports
                if (p.serial_number or '').upper() == target_serial.upper()
            ]
            if matched:
                ports = matched
        if len(ports) == 1:
            port_dev = ports[0].device
            break
        time.sleep(0.5)

    if not port_dev:
        sys.stderr.write('TIMEOUT: Installer USB serial (1d6b:0104) did not appear\n')
        sys.stderr.flush()
        sys.exit(2)

    ser = None
    last_exc = None
    for _ in range(20):
        try:
            ser = serial.Serial(port_dev, 115200, timeout=0.02, write_timeout=60)
            break
        except (OSError, serial.SerialException) as exc:
            last_exc = exc
            time.sleep(0.5)
    if ser is None:
        sys.stderr.write(f'OPEN_ERR {port_dev}: {last_exc}\n')
        sys.stderr.flush()
        sys.exit(3)
    ser.set_buffer_size(rx_size=4 * 1024 * 1024, tx_size=262144)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    tcp_port = srv.getsockname()[1]

    sys.stderr.write(f'BRIDGE_READY {port_dev} {tcp_port}\n')
    sys.stderr.flush()

    srv.settimeout(30)
    conn, _ = srv.accept()
    srv.close()
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    stop = threading.Event()
    rx_q = queue.Queue()

    def com_rx():
        try:
            while not stop.is_set():
                waiting = ser.in_waiting
                data = ser.read(max(1, min(waiting, 65536)))
                if data:
                    rx_q.put(data)
        except Exception as exc:
            if not stop.is_set():
                sys.stderr.write(f'COM_RX_ERR: {exc}\n')
                sys.stderr.flush()
        finally:
            rx_q.put(None)
            stop.set()

    def tcp_tx():
        try:
            while True:
                data = rx_q.get()
                if data is None:
                    break
                conn.sendall(data)
        except Exception:
            pass
        finally:
            stop.set()

    t1 = threading.Thread(target=com_rx, daemon=True)
    t2 = threading.Thread(target=tcp_tx, daemon=True)
    t1.start()
    t2.start()

    try:
        while not stop.is_set():
            data = conn.recv(65536)
            if not data:
                break
            view = memoryview(data)
            while view:
                chunk = view[:65536]
                written = ser.write(chunk)
                if not written:
                    raise OSError('short serial write')
                view = view[written:]
    finally:
        stop.set()
        try:
            conn.close()
        except Exception:
            pass
        try:
            ser.close()
        except Exception:
            pass
        t1.join(timeout=2)
        t2.join(timeout=2)


if __name__ == '__main__':
    main()
