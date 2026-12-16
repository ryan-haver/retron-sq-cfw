"""Show USB identifiers, power requests and interfaces on Windows.

Select VID:PID pairs or compare before and after attaching one device. Only
hub information and standard descriptor reads are issued. USB path strings
and serial numbers are never included in the output. See docs/SQ-USB-HUBS.md.
"""
import argparse
import ctypes as C
from ctypes import wintypes as W
import re
import struct
import sys
import uuid


# WDK usbioctl.h and usbiodef.h. These four GET requests use METHOD_BUFFERED.
NODE_INFO, DESCRIPTOR, CONNECTION, CONNECTION_V2 = 258, 260, 274, 279
HUB_GUID = uuid.UUID("f18a0e88-c30c-11d0-8815-00a0c906bed8").bytes_le
DEVICE_ID = re.compile(r"vid_([0-9a-f]{4})&pid_([0-9a-f]{4})", re.I)
SPEED_NAMES = ("low", "full", "high", "SuperSpeed or faster")


def parse_config(data, speed):
    """Decode one configuration. bMaxPower is a descriptor, not a measurement."""
    if (not 9 <= len(data) <= 16384 or data[:2] != b"\x09\x02"
            or struct.unpack_from("<H", data, 2)[0] != len(data)):
        raise ValueError("invalid configuration length")
    interfaces = []
    pos = 0
    while pos < len(data):
        size = data[pos]
        if size < 2 or pos + size > len(data):
            raise ValueError("invalid descriptor length")
        if data[pos + 1] == 4:
            if size < 9:
                raise ValueError("short interface descriptor")
            iface = data[pos:pos + size]
            interfaces.append(f"{iface[2]}.{iface[3]}={iface[5:8].hex('/')}")
        pos += size
    if speed is None:
        power = f"unknown (raw {data[8]})"
    else:
        power = f"{data[8] * (8 if speed == 3 else 2)} mA"
    summary = " ".join(interfaces[:24]) or "none"
    if len(interfaces) > 24:
        summary += " ..."
    return f"config={data[5]} attributes={data[7]:02x} request={power} interfaces={summary}"


def link_speed(raw, v2_flags):
    # The older EX structure cannot reliably distinguish USB 2 from USB 3.
    # V2 bits 0/2 report operating speed. Bits 1/3 only report capability.
    if v2_flags is not None and v2_flags & 5:
        return 3
    if raw in (0, 1) or (raw == 2 and v2_flags is not None):
        return raw
    return None


def hub_paths():
    cfg = C.WinDLL("cfgmgr32")
    guid = C.create_string_buffer(HUB_GUID)
    count = W.ULONG()
    # CM_GET_DEVICE_INTERFACE_LIST_PRESENT, no historical instances.
    for _ in range(3):
        result = cfg.CM_Get_Device_Interface_List_SizeW(C.byref(count), guid, None, 0)
        if result or not 1 <= count.value <= 1024 * 1024:
            raise OSError("cannot size hub list")
        names = C.create_unicode_buffer(count.value)
        result = cfg.CM_Get_Device_Interface_ListW(guid, None, names, count.value, 0)
        if result == 0:
            return sorted(name for name in names[:].split("\0") if name)
        if result != 0x1A:  # CR_BUFFER_SMALL, e.g. a hub was just connected
            break
    raise OSError("cannot read hub list")


class Hub:
    def __init__(self, path):
        k = C.WinDLL("kernel32", use_last_error=True)
        create = k.CreateFileW
        create.restype = W.HANDLE
        create.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
        self.close = k.CloseHandle
        self.close.argtypes = [W.HANDLE]
        self.control = k.DeviceIoControl
        self.control.restype = W.BOOL
        self.control.argtypes = [W.HANDLE, W.DWORD, C.c_void_p, W.DWORD, C.c_void_p,
                                 W.DWORD, C.POINTER(W.DWORD), C.c_void_p]
        # Zero desired access, share read/write, OPEN_EXISTING.
        self.handle = create(path, 0, 3, None, 3, 0, None)
        if self.handle == C.c_void_p(-1).value:
            raise C.WinError(C.get_last_error())

    def get(self, request, payload, size):
        if request not in (NODE_INFO, DESCRIPTOR, CONNECTION, CONNECTION_V2):
            raise ValueError("unsupported hub query")
        buf = C.create_string_buffer(payload, size)
        got = W.DWORD()
        if not self.control(self.handle, 0x220000 + request * 4, buf, size, buf, size,
                            C.byref(got), None):
            raise C.WinError(C.get_last_error())
        return buf.raw[:got.value]

    def config(self, port, index):
        def fetch(length):
            # USB_DESCRIPTOR_REQUEST and standard GET_DESCRIPTOR(CONFIGURATION).
            req = struct.pack("<IBBHHH", port, 0x80, 6, 0x0200 | index, 0, length)
            data = self.get(DESCRIPTOR, req, length + 12)[12:]
            if len(data) != length or data[:2] != b"\x09\x02":
                raise ValueError("configuration unavailable")
            return data

        size = struct.unpack_from("<H", fetch(9), 2)[0]
        if not 9 <= size <= 16384:
            raise ValueError("invalid size")
        return fetch(size)

    def speed(self, port, raw):
        try:
            reply = self.get(CONNECTION_V2, struct.pack("<4I", port, 16, 4, 0), 16)
        except OSError:
            reply = b""
        return link_speed(raw, reply[12] if len(reply) == 16 else None)


def scan(ids, baseline=None):
    """Keep connection keys in memory only. An empty ids set means comparison."""
    seen = set()
    shown = failed = 0
    for path in hub_paths():
        match = DEVICE_ID.search(path)
        parent = ":".join(match.groups()).lower() if match else "root"
        try:
            hub = Hub(path)
        except OSError:
            failed += 1
            continue
        try:
            info = hub.get(NODE_INFO, b"", 76)
            if len(info) < 76 or not 1 <= info[6] <= 127:
                failed += 1
                continue
            if parent in ids or (baseline is not None and path not in baseline):
                flags = struct.unpack_from("<H", info, 7)[0]
                print(f"hub={parent} ports={info[6]} characteristics={flags:04x}")
            seen.add(path)
            for port in range(1, info[6] + 1):
                try:
                    data = hub.get(CONNECTION, struct.pack("<I", port), 4096)
                except OSError:
                    failed += 1
                    continue
                if len(data) < 35 or data[4:6] != b"\x12\x01":
                    continue
                vid, pid, rev = struct.unpack_from("<3H", data, 12)
                device = f"{vid:04x}:{pid:04x}"
                key = (path, port, device, rev)
                seen.add(key)
                if not (device in ids or (baseline is not None and key not in baseline)):
                    continue
                speed = hub.speed(port, data[23])
                name = SPEED_NAMES[speed] if speed is not None else "unknown"
                print(f"parent={parent} port={port} id={device} rev={rev:04x} "
                      f"class={data[8:11].hex('/')} active={data[22]} speed={name}")
                shown += 1
                for index in range(min(data[21], 8)):
                    try:
                        print("  " + parse_config(hub.config(port, index), speed))
                    except (OSError, ValueError):
                        print(f"  configuration index {index} unavailable")
                        failed += 1
                if data[21] > 8:
                    print("  further configurations omitted")
        except OSError:
            failed += 1
        finally:
            hub.close(hub.handle)
    if failed:
        print(f"Incomplete USB inventory ({failed} unavailable queries)", file=sys.stderr)
    return seen, shown, failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", metavar="VID:PID", type=str.lower)
    parser.add_argument("--new", action="store_true", help="compare before and after attachment")
    args = parser.parse_args()
    if bool(args.ids) == args.new or any(not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{4}", value)
                                       for value in args.ids):
        parser.error("use --new or one or more USB IDs such as 0b95:1780")
    if sys.platform != "win32":
        parser.error("run on Windows")
    baseline = None
    if args.new:
        input("With the device to inspect disconnected, press Enter. ")
        baseline, _, errors = scan(set())
        if not baseline or errors:
            parser.error("incomplete baseline, try explicit VID:PID filters")
        input("Connect just that device, wait for enumeration, then press Enter. ")
    _, shown, errors = scan(set(args.ids), baseline)
    if not shown:
        print("No matching connected USB device descriptors found.")
    return 0 if shown and not errors else 1


if __name__ == "__main__":
    sys.exit(main())
