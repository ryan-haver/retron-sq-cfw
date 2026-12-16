"""ELF32 ARM loader and per-provider versioned-symbol closure (no execution)."""

import os
import struct
from collections import deque
from pathlib import Path, PurePosixPath

# Reuse the repository's recovery ELF audit (3418cf9f9) without a runtime branch dependency.
from release_image import digest, require


def string(data, offset):
    return data[offset : data.index(b"\0", offset)].decode("ascii")


def uleb(data, pos):
    value = shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, pos
        shift += 7
        require(shift < 64, "bad ARM attribute integer")


def arm_attributes(data):
    if not data:
        return {}
    require(data[0] == 65, "unknown ARM attributes format")
    pos = 1
    result = {}
    while pos < len(data):
        length = struct.unpack_from("<I", data, pos)[0]
        end = pos + length
        require(length >= 5 and end <= len(data), "bad attributes vendor length")
        vendor = string(data, pos + 4)
        p = pos + 5 + len(vendor)
        while p < end and vendor == "aeabi":
            start = p
            kind, p = uleb(data, p)
            size = struct.unpack_from("<I", data, p)[0]
            p += 4
            stop = start + size
            require(p <= stop <= end, "bad attributes subsection")
            if kind != 1:
                p = stop
                continue
            while p < stop:
                tag, p = uleb(data, p)
                if tag in (4, 5, 65, 67) or (tag >= 32 and tag % 2 and tag != 64):
                    value = string(data, p)
                    p += len(value) + 1
                elif tag == 32:
                    number, p = uleb(data, p)
                    value = string(data, p)
                    p += len(value) + 1
                    value = [number, value]
                else:
                    value, p = uleb(data, p)
                result[tag] = value
            p = stop
        pos = end
    return result


class ELF:
    def __init__(self, data, name="ELF"):
        require(data[:7] == b"\x7fELF\x01\x01\x01", f"{name}: requires little-endian ELF32")
        h = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
        (
            self.kind,
            machine,
            _,
            _,
            phoff,
            shoff,
            self.flags,
            _,
            phsize,
            phnum,
            shsize,
            shnum,
            shstr,
        ) = h
        require(machine == 40 and self.kind in (2, 3), f"{name}: not ARM executable/shared object")
        require((self.flags & 0xFF000000) == 0x05000000, f"{name}: not ARM EABI5")
        require(not self.flags & 0x200, f"{name}: soft-float ELF ABI")
        self.interpreter = None
        for i in range(phnum):
            p = struct.unpack_from("<IIIIIIII", data, phoff + i * phsize)
            if p[0] == 3:
                self.interpreter = data[p[1] : p[1] + p[4]].rstrip(b"\0").decode()
        sections = [
            struct.unpack_from("<IIIIIIIIII", data, shoff + i * shsize) for i in range(shnum)
        ]
        require(sections and shstr < len(sections), f"{name}: section tables required for audit")
        names = sections[shstr]
        names = data[names[4] : names[4] + names[5]]
        sec = {string(names, s[0]): data[s[4] : s[4] + s[5]] for s in sections if s[1] != 8}
        dynstr = sec.get(".dynstr", b"\0")
        self.needed = []
        self.paths = []
        self.soname = None
        for tag, value in struct.iter_unpack("<iI", sec.get(".dynamic", b"")):
            if tag == 1:
                self.needed.append(string(dynstr, value))
            if tag == 14:
                self.soname = string(dynstr, value)
            if tag in (15, 29):
                search = string(dynstr, value)
                if search:
                    self.paths.extend(search.split(":"))
        self.attributes = arm_attributes(sec.get(".ARM.attributes", b""))
        # DSO flags may omit hard-float while attributes prove VFP arguments.
        require(
            self.flags & 0x400 or self.attributes.get(28) == 1,
            f"{name}: hard-float calling convention not established",
        )
        cpu = self.attributes.get(6)
        require(cpu is None or cpu <= 10, f"{name}: CPU newer than ARMv7")
        require(self.attributes.get(28, 1) == 1, f"{name}: incompatible VFP argument convention")
        self.verneed = {}
        self.verdef = {}
        needs = sec.get(".gnu.version_r", b"")
        p = 0
        while p < len(needs):
            version, count, file, aux, nxt = struct.unpack_from("<HHIII", needs, p)
            require(version == 1, f"{name}: unknown version need format")
            q = p + aux
            for _ in range(count):
                _, flags, index, vname, anext = struct.unpack_from("<IHHII", needs, q)
                self.verneed[index & 0x7FFF] = (string(dynstr, file), string(dynstr, vname), flags)
                q += anext
            if not nxt:
                break
            p += nxt
        defs = sec.get(".gnu.version_d", b"")
        p = 0
        while p < len(defs):
            version, _, index, _, _, aux, nxt = struct.unpack_from("<HHHHIII", defs, p)
            require(version == 1, f"{name}: unknown version definition format")
            vname, _ = struct.unpack_from("<II", defs, p + aux)
            self.verdef[index & 0x7FFF] = string(dynstr, vname)
            if not nxt:
                break
            p += nxt
        versions = sec.get(".gnu.version", b"")
        self.imports = []
        self.exports = set()
        self.default_exports = set()
        for i, sym in enumerate(struct.iter_unpack("<IIIBBH", sec.get(".dynsym", b""))):
            offset, _, _, info, visibility, section = sym
            binding = info >> 4
            if not offset or binding not in (1, 2, 10):
                continue
            name = string(dynstr, offset)
            index = struct.unpack_from("<H", versions, i * 2)[0] if versions else 1
            if section:
                if visibility & 3 in (0, 3):
                    self.exports.add((name, self.verdef.get(index & 0x7FFF)))
                    if not index & 0x8000:
                        self.default_exports.add(name)
            else:
                self.imports.append((name, self.verneed.get(index & 0x7FFF), binding == 2))


def resolve(root, virtual):
    """Resolve absolute target links inside root, never through the host root."""
    parts = deque(PurePosixPath("/" + str(virtual).lstrip("/")).parts[1:])
    resolved = []
    hops = 0
    while parts:
        part = parts.popleft()
        if part in ("", "."):
            continue
        if part == "..":
            require(resolved, f"link escapes root: {virtual}")
            resolved.pop()
            continue
        candidate = root.joinpath(*resolved, part)
        if candidate.is_symlink():
            hops += 1
            require(hops <= 40, f"symlink cycle: {virtual}")
            target = PurePosixPath(os.readlink(candidate))
            if target.is_absolute():
                resolved = []
                target = target.relative_to("/")
            parts.extendleft(reversed(target.parts))
        else:
            resolved.append(part)
    return root.joinpath(*resolved)


def closure(root, entrypoints):
    root = Path(root)
    objects = {}
    edges = {}
    pending = list(entrypoints)

    def load(path):
        file = resolve(root, path)
        require(file.is_file(), f"missing loader object: {path}")
        key = "/" + file.relative_to(root).as_posix()
        if key not in objects:
            objects[key] = ELF(file.read_bytes(), key)
            pending.append(key)
        return key

    roots = [load(p) for p in entrypoints]
    visited = set()
    while pending:
        key = load(pending.pop())
        if key in visited:
            continue
        visited.add(key)
        obj = objects[key]
        edges[key] = {}
        # All release binaries must use the pinned runtime's standard library
        # search. A build-host RPATH must never satisfy a target dependency.
        require(not obj.paths, f"{key}: unexpected RPATH/RUNPATH: {obj.paths}")
        search = ["/lib", "/usr/lib", "/lib/arm-linux-gnueabihf", "/usr/lib/arm-linux-gnueabihf"]
        if key.startswith("/usr/lib/libretro/"):
            require(
                obj.kind == 3
                and {"retro_init", "retro_run", "retro_api_version"} <= obj.default_exports,
                f"{key}: missing libretro entry points",
            )
        for needed in obj.needed:
            require("/" not in needed, f"unsupported slash DT_NEEDED: {needed}")
            found = [f"{d}/{needed}" for d in search if resolve(root, f"{d}/{needed}").is_file()]
            require(found, f"{key}: missing DT_NEEDED {needed}")
            provider = load(found[0])
            edges[key][needed] = provider
        if obj.interpreter:
            require(obj.interpreter == "/lib/ld-linux-armhf.so.3", f"{key}: wrong interpreter")
            load(obj.interpreter)

    # Each root has its own loader scope; libraries cannot borrow symbols from
    # unrelated helpers. Core/GPU dlopen groups explicitly include RetroArch.
    def scope(start):
        found = set()
        todo = [start]
        while todo:
            key = todo.pop()
            if key in found:
                continue
            found.add(key)
            todo.extend(edges.get(key, {}).values())
            if objects[key].interpreter:
                todo.append(load(objects[key].interpreter))
        return found

    main = load("/usr/bin/retroarch") if "/usr/bin/retroarch" in entrypoints else None
    checks = []
    checked = set()
    for entry, root_key in zip(entrypoints, roots):
        group = scope(root_key)
        if main and (
            "libretro/" in entry
            or any(x in entry for x in ["libEGL", "libGLES", "libgbm", "libmali", "libMali"])
        ):
            group |= scope(main)
        available = set().union(*(objects[k].default_exports for k in group))
        for key in group:
            obj = objects[key]
            for provider_name, version, _ in obj.verneed.values():
                provider_key = edges[key].get(provider_name)
                require(provider_key, f"{key}: version provider not in DT_NEEDED: {provider_name}")
                require(
                    version in objects[provider_key].verdef.values(),
                    f"{key}: {provider_name} does not define {version}",
                )
            for symbol, need, weak in obj.imports:
                if need:
                    provider_name, version, _ = need
                    provider_key = edges[key].get(provider_name)
                    require(provider_key, f"{key}: unknown provider for {symbol}@{version}")
                    require(
                        weak or (symbol, version) in objects[provider_key].exports,
                        f"{key}: missing {provider_name}:{symbol}@{version}",
                    )
                else:
                    require(
                        weak or symbol in available,
                        f"{key}: unresolved symbol {symbol} in {entry} scope",
                    )
            if key not in checked:
                checked.add(key)
                checks.append(
                    {
                        "path": key,
                        "sha256": digest(root / key.lstrip("/")),
                        "flags": hex(obj.flags),
                        "arm_attributes": obj.attributes,
                        "dependencies": edges[key],
                        "imports_checked": len(obj.imports),
                        "version_requirements": list(obj.verneed.values()),
                    }
                )
    return {
        "roots": entrypoints,
        "objects": checks,
        "limitation": "Static loader closure; target dlopen/backend execution and hardware remain unproven.",
    }
