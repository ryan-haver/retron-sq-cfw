"""Pair a diagnostic card with the PC and run only the SQ bench commands."""
import argparse
import base64
import binascii
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_sq_reports import read_export
import sq_live

COMMANDS = ("status", "progress", "inputs", "reports", "report-start", "report-ready",
            "report-late", "report-cart", "report-reset", "report-fault", "report-exit",
            "test-link")
HOME = Path.home() / ".ssh" / "retron-sq-bench"
ALIAS = "retron-sq-bench"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical_key(data):
    fields = data.split()
    require(len(fields) >= 2 and fields[0] == b"ssh-ed25519" and len(fields[1]) == 68,
            "Expected an Ed25519 public key.")
    blob = base64.b64decode(fields[1], validate=True)
    require(len(blob) == 51 and blob.startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"),
            "Invalid public key format.")
    return b"ssh-ed25519 " + fields[1] + b"\n"


def setup(folder, ip):
    sq_live.private_address(ip)
    if os.name == "nt" and sys.version_info < (3, 13):
        raise ValueError("Use Python 3.13+ to create a private key folder on Windows.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-C", "SQ bench",
                    "-N", "", "-f", str(folder / "id_ed25519")], check=True, timeout=20)
    public = canonical_key((folder / "id_ed25519.pub").read_bytes())
    with (folder / "SQ-SSH.PUB").open("xb") as file:
        file.write(public)
    sq_live.prepare(ip, folder / "SQ-LIVE.TXT")
    print("For restricted SSH also copy SQ-SSH.PUB. Never copy id_ed25519 to the card.")


def host_code(key):
    return hashlib.sha256(canonical_key(key)).hexdigest()[:16].upper()


def ssh_args(host, port, host_file, identity=None):
    opts = [
        "BatchMode=yes", "ConnectTimeout=6", "ConnectionAttempts=1",
        "HostKeyAlgorithms=ssh-ed25519", "HostKeyAlias=" + ALIAS,
        "HashKnownHosts=no", "UpdateHostKeys=no", "GlobalKnownHostsFile=none",
        'UserKnownHostsFile="' + host_file.resolve().as_posix() + '"',
        "IdentitiesOnly=yes", "IdentityAgent=none", "PasswordAuthentication=no",
        "KbdInteractiveAuthentication=no", "ForwardAgent=no", "ClearAllForwardings=yes",
        "RequestTTY=no", "LogLevel=ERROR", "StrictHostKeyChecking=" +
        ("yes" if identity else "accept-new"),
    ]
    args = ["ssh", "-F", "none", "-T", "-n", "-p", str(port)]
    if identity:
        args.extend(["-i", str(identity)])
        opts.append("PreferredAuthentications=publickey")
    else:
        # Initial key exchange with the single address visible on the SQ.
        # No client credential can be used until the display code matches.
        opts.extend(["IdentityFile=none", "PubkeyAuthentication=no",
                     "PreferredAuthentications=none"])
    for opt in opts:
        args.extend(["-o", opt])
    return args + ["sqbench@" + host]


def pairing_error(result):
    # Distinguish local setup from a missing connection. Never print arbitrary
    # terminal output or paths supplied by an unpaired peer or by SSH.
    message = (result.stderr or b"")[:4096].lower()
    for words, hint in (
        ((b"failed to add the host", b"could not create directory"),
         "SSH could not record the key. Check the PC bench folder."),
        ((b"bad configuration option", b"unsupported option", b"unknown option"),
         "Check the local OpenSSH client version and options."),
        ((b"connection refused",), "The diagnostic service refused the connection."),
        ((b"timed out", b"timeout"), "SSH timed out. Check the addresses and cable."),
        ((b"connection reset", b"connection closed", b"closed by remote host"),
         "The connection closed before SSH recorded a key."),
        ((b"no matching", b"unable to negotiate"),
         "The SSH client and device could not agree on the connection settings."),
    ):
        if any(word in message for word in words):
            return "No SQ key received. " + hint
    return "No SQ key received. Check the displayed IP, PC address and cable."


def verify_host(folder, host, code, port=2222):
    require(re.fullmatch(r"[0-9A-F]{16}", code), "Enter the 16 hex digits from SQ Check.")
    with tempfile.TemporaryDirectory(prefix="verify-", dir=folder) as tmp:
        candidate = Path(tmp) / "host"
        result = subprocess.run(ssh_args(host, port, candidate) + ["status"],
                                capture_output=True, timeout=15)
        if result.returncode != 255 or not candidate.is_file():
            raise ValueError(pairing_error(result))
        line = candidate.read_bytes()
        require(len(line) < 160 and len(line.splitlines()) == 1 and
                line.startswith(ALIAS.encode() + b" "), "Unexpected SSH host record.")
        key = canonical_key(line.split(b" ", 1)[1])
        require(host_code(key) == code, "SQ display code mismatch. No client key was used.")
        record = Path(tmp) / "paired"
        record.write_bytes(ALIAS.encode() + b" " + key)
        os.replace(record, folder / "known_hosts")
        target = Path(tmp) / "address"
        target.write_text(host + "\n", encoding="ascii")
        os.replace(target, folder / "address")


def request(folder, command, port=2222, host=None):
    require(command in COMMANDS, "Unknown bench command.")
    if host is None:
        host = sq_live.private_address((folder / "address").read_text(encoding="ascii").strip())
    identity = folder / "id_ed25519"
    known = folder / "known_hosts"
    require(known.is_file() and identity.is_file(), "Pair with the displayed host code first.")
    result = subprocess.run(ssh_args(host, port, known, identity) + [command],
                            capture_output=True, timeout=22)
    if result.returncode == 3:
        raise ValueError(f"{command} is unavailable on this boot.")
    require(result.returncode == 0,
            f"SQ {command} failed ({result.returncode}). Check the cable and pair again after a cold boot.")
    require(len(result.stdout) <= 127000, "Unexpected diagnostic size.")
    return result.stdout


def parse_report_index(data):
    """Read the fixed set of per-boot report names and their SHA-256 hashes."""
    require(len(data) <= 1024, "Oversized report index.")
    index = data.splitlines()
    require(0 < len(index) <= 7, "No completed reports are available yet.")
    phases = {}
    for entry in index:
        row = re.fullmatch(rb"([a-f0-9]{64})  (START|READY|LATE|CART|FAULT|RESET|EXIT)", entry)
        require(row, "Unexpected report index.")
        phase = row[2].decode("ascii")
        require(phase not in phases, "Duplicate report slot.")
        phases[phase] = row[1].decode("ascii")
    return phases


def export_reports(folder, output, fetch=request):
    # Verify the complete set before publishing it. An updated slot requires
    # another read, never a mix of files from two generations.
    index = parse_report_index(fetch(folder, "reports"))
    results = {}
    boot = None
    for phase, digest in index.items():
        data = fetch(folder, "report-" + phase.lower())
        require(hashlib.sha256(data).hexdigest() == digest, "A report changed. Retry the export.")
        match = re.match(rb"RetroN SQ report v1\nboot=([1-9][0-9]{0,8})\nphase=([A-Z]+)\n", data)
        require(match and match[2].decode("ascii") == phase and data.endswith(b"\n[end]\n") and b"\0" not in data,
                "Unexpected report contents.")
        number = int(match[1])
        require(boot is None or number == boot, "The SQ boot number changed.")
        boot = number
        name = f"boot-{boot:04d}-{phase.lower()}.txt"
        results[name] = data
    require(parse_report_index(fetch(folder, "reports")) == index,
            "Report list changed during the export. Retry the export.")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (output / "SHA256SUMS.txt").open("xb") as manifest:
        for name, data in results.items():
            with (output / name).open("xb") as dest:
                dest.write(data)
            manifest.write(f"{hashlib.sha256(data).hexdigest()}  {name}\n".encode("ascii"))
    require(len(read_export(output)[boot]) == len(results), "Export verification failed.")
    print(f"Verified {len(results)} SQ reports from boot {boot} in {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="action", required=True)
    create = cmds.add_parser("prepare", help="create a dedicated local key and the two card files")
    create.add_argument("pc_ip")
    pair = cmds.add_parser("pair", help="confirm the address and per-boot code shown by SQ Check")
    pair.add_argument("sq_ip")
    pair.add_argument("code")
    export = cmds.add_parser("export", help="save the checked report set in a fresh directory")
    export.add_argument("directory", type=Path)
    for cmd in COMMANDS:
        cmds.add_parser(cmd)
    args = parser.parse_args()
    if args.action == "prepare":
        setup(HOME, args.pc_ip)
    elif args.action == "pair":
        host = sq_live.private_address(args.sq_ip)
        require(host != sq_live.config(HOME / "SQ-LIVE.TXT")[0], "Enter the SQ address.")
        verify_host(HOME, host, args.code.upper())
        print("Matched the host code on SQ Check.")
        print(request(HOME, "status").decode("ascii"))
    elif args.action == "export":
        export_reports(HOME, args.directory)
    else:
        # Escape control characters before writing received text to a terminal.
        data = request(HOME, args.action)
        print("".join(chr(b) if b in (9, 10) or 32 <= b < 127 else "?" for b in data), end="")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, binascii.Error, subprocess.SubprocessError) as error:
        sys.exit(f"SQ connection stopped. {error}")
