"""Cross-platform serial-port enumeration and conservative device selection."""
from __future__ import annotations

from serial.tools import list_ports


def enumerate_ports():
    return [{"device": port.device, "description": port.description or "",
             "hwid": port.hwid or "", "vid": port.vid, "pid": port.pid}
            for port in list_ports.comports()]


def choose_port(ports, requested=""):
    """Use explicit paths as-is; otherwise select only an unambiguous likely USB device."""
    if requested:
        match = next((port for port in ports if port["device"] == requested), None)
        if match is None:
            raise RuntimeError(f"Serial port not found: {requested}")
        return match["device"]
    if len(ports) == 1:
        return ports[0]["device"]

    likely = []
    for port in ports:
        metadata = " ".join((str(port.get("description", "")), str(port.get("hwid", "")))).lower()
        if "wio" in metadata or "seeed" in metadata:
            likely.append(port)
    if len(likely) == 1:
        return likely[0]["device"]

    usb = [port for port in ports if port.get("vid") is not None and port.get("pid") is not None]
    if len(usb) == 1:
        return usb[0]["device"]
    if not ports:
        raise RuntimeError("No serial ports detected")
    if len(ports) > 1:
        raise RuntimeError("Multiple serial ports detected; select the Wio Terminal explicitly")
    return ports[0]["device"]
