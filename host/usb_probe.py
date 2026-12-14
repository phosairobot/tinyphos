#!/usr/bin/env python3
"""One direct hello/ACK check without the bridge or dashboard."""
import argparse
import json
import sys
import time
import uuid

from serial import Serial
from serial_ports import choose_port, enumerate_ports


def find_port(requested):
    return choose_port(enumerate_ports(), requested or "")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="serial port; auto-detect a USB modem by default")
    parser.add_argument("--timeout", type=float, default=30.0, help="ACK timeout in seconds (default: 30)")
    args = parser.parse_args()
    if args.timeout <= 0 or args.timeout > 30:
        parser.error("--timeout must be greater than zero and at most 30 seconds")

    try:
        port = find_port(args.port)
        print(f"PORT {port} baud=115200", flush=True)
        with Serial(port=port, baudrate=115200, timeout=0.1, write_timeout=1.0) as ser:
            print(f"OPEN dtr={ser.dtr} rts={ser.rts}", flush=True)
            print("SETTLE 2.00 s", flush=True)
            time.sleep(2.0)
            ser.reset_input_buffer()
            msg_id = uuid.uuid4().hex[:12]
            wire = (json.dumps({"v": 1, "id": msg_id, "type": "hello"}, separators=(",", ":")) + "\n").encode("ascii")
            started = time.monotonic()
            written = ser.write(wire)
            print(f"HELLO TX {wire!r} bytes={written}/{len(wire)}", flush=True)
            if written != len(wire):
                print("FAIL: partial hello write")
                return 1

            deadline = started + args.timeout
            rx = bytearray()
            while time.monotonic() < deadline:
                chunk = ser.read(128)
                if not chunk:
                    continue
                print(f"RAW RX {chunk!r} hex={chunk.hex()}", flush=True)
                rx.extend(chunk)
                if len(rx) > 2048:
                    raise RuntimeError("serial response exceeded line buffer")
                while b"\n" in rx:
                    raw, _, remainder = rx.partition(b"\n")
                    rx = bytearray(remainder)
                    line = raw.rstrip(b"\r")
                    print(f"RX LINE {line!r}", flush=True)
                    try:
                        response = json.loads(line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if not isinstance(response, dict) or response.get("id") != msg_id:
                        continue
                    latency = (time.monotonic() - started) * 1000.0
                    valid = (response.get("v") == 1 and response.get("type") == "ack" and
                             response.get("device") == "tinyPhos")
                    if valid:
                        print(f"PASS id={msg_id} latency_ms={latency:.2f} firmware={response.get('firmware')}")
                        return 0
                    print(f"FAIL id={msg_id} invalid ACK: {response!r}")
                    return 1
            print(f"TIMEOUT: no ACK for id={msg_id} after {args.timeout:g}s")
            return 1
    except Exception as exc:
        print(f"USB PROBE ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
