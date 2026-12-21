#!/usr/bin/env python3
"""
Watch for Xiaomi Pad 8 Pro macOS kernel USB monitor (Sm8750Dwc3, VID:PID 1209:0001 MI_00),
wait until macOS reaches the target uptime (so desktop + org.piano.boot-healthy have genuinely
cleared PMIC SDAM2 guard counters), and send `reset fastboot` so the tablet reboots straight
into ABL fastboot without manual button timing.

This works around the boot-arg merge order where ADT /chosen/piano-boot-args (piano-reset-to=normal)
overrides CommandLine's piano-reset-to=bootloader during RAM UEFI trial boot, while preserving
100% genuine SDAM2 boot-guard verification.

Requires: pyserial (`pip install pyserial`).
"""
import argparse
import re
import sys
import time
import serial
import serial.tools.list_ports


def ts() -> str:
    return time.strftime("%H:%M:%S")


def find_monitor_port():
    ports = [p for p in serial.tools.list_ports.comports() if (p.vid, p.pid) == (0x1209, 0x0001)]
    if not ports:
        return None
    for p in ports:
        if "MI_00" in (p.hwid or "").upper():
            return p
    ports.sort(key=lambda p: (p.hwid or "", p.device))
    return ports[0]


def send_cmd(ser: serial.Serial, cmd: str, wait_s: float = 2.0) -> str:
    ser.reset_input_buffer()
    ser.write((cmd + "\n").encode("ascii"))
    ser.flush()
    end = time.monotonic() + wait_s
    buf = bytearray()
    while time.monotonic() < end:
        n = ser.in_waiting
        chunk = ser.read(n if n > 0 else 1)
        if chunk:
            buf.extend(chunk)
            if b"piano> " in buf and len(buf) > len(cmd) + 2:
                break
    return buf.decode("utf-8", "replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="Trigger `reset fastboot` over Sm8750Dwc3 USB monitor after macOS desktop boot.")
    parser.add_argument("--wait-port", type=float, default=420.0, help="Seconds to wait for USB 1209:0001 MI_00 (default: 420)")
    parser.add_argument("--min-uptime", type=float, default=110.0, help="Minimum macOS uptime in seconds before reset fastboot (default: 110)")
    parser.add_argument("--max-wait-reset", type=float, default=150.0, help="Fallback max seconds after port appears (default: 150)")
    args = parser.parse_args()

    print(f"[{ts()}] Waiting for macOS USB monitor 1209:0001 MI_00...", flush=True)
    deadline = time.monotonic() + args.wait_port
    port = None
    while time.monotonic() < deadline:
        port = find_monitor_port()
        if port is not None:
            break
        time.sleep(2)

    if port is None:
        print(f"[{ts()}] Timed out waiting for 1209:0001", flush=True)
        return 1

    print(f"[{ts()}] Found {port.device} ({port.hwid}); waiting 5s to settle...", flush=True)
    appeared = time.monotonic()
    time.sleep(5)

    try:
        with serial.Serial(port.device, 115200, timeout=0.5, write_timeout=5) as ser:
            send_cmd(ser, "live off", 2.0)
            args_out = send_cmd(ser, "args", 2.5)
            print(f"[{ts()}] kernel boot-args sample -> {args_out.strip()[:300]}", flush=True)

            while True:
                up_out = send_cmd(ser, "uptime", 2.0)
                m = re.search(r"(\d+\.\d+)\s*s", up_out)
                elapsed = time.monotonic() - appeared
                if m:
                    up = float(m.group(1))
                    print(f"[{ts()}] macOS uptime={up:.1f}s (target >= {args.min_uptime:.0f}s)", flush=True)
                    if up >= args.min_uptime:
                        break
                else:
                    print(f"[{ts()}] uptime raw={up_out!r} (elapsed={elapsed:.1f}s)", flush=True)
                    if elapsed >= args.min_uptime + 5.0:
                        break
                if elapsed >= args.max_wait_reset:
                    break
                time.sleep(5)

            print(f"[{ts()}] Sending `reset fastboot`...", flush=True)
            try:
                rst_out = send_cmd(ser, "reset fastboot", 5.0)
                print(f"[{ts()}] reset fastboot -> {rst_out.strip()}", flush=True)
            except serial.SerialException as exc:
                # Expected when the tablet reboots into ABL fastboot immediately and drops USB serial.
                print(f"[{ts()}] Serial disconnected immediately after reset command (expected reboot): {exc}", flush=True)
    except serial.SerialException as exc:
        print(f"[{ts()}] Serial error: {exc}", flush=True)
        return 1

    print(f"[{ts()}] Done; tablet should now be entering ABL fastboot.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
