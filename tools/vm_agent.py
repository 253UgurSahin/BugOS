#!/usr/bin/env python3
"""vm_agent.py SOCKET [--timeout N] [--ping] [-- COMMAND]: run a bash command in a QEMU VM as root.

Talks to the QEMU guest agent (qemu-ga) over its UNIX socket, so the VM needs no SSH, no user and no network.
Used by .github/workflows/update-test.yml.

  --ping       wait until the guest agent answers (up to --timeout seconds), then exit 0 (or 1)
  --timeout N  seconds to wait for the command (default 600); exit 124 when it is still running
The command's stdout and stderr are printed, and its exit code is this script's exit code.
"""
import base64
import json
import socket
import sys
import time


def connect(path: str, timeout: float):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    s.connect(path)
    return s, s.makefile("rw")


def call(f, msg: dict) -> dict:
    f.write(json.dumps(msg) + "\n")
    f.flush()
    return answer(f)


def answer(f) -> dict:
    while True:
        line = f.readline()
        if not line:
            raise ConnectionError("guest agent closed the connection")
        reply = json.loads(line)
        if "return" in reply or "error" in reply:
            return reply


def sync(f) -> None:
    # Answers to earlier calls that were given up on (a slow VM) can still come: throw them away. Ask once and read on:
    # asking again for each of them left answers in the line that the next call took for its own (B613).
    token = int(time.time() * 1000) % 2_000_000_000
    reply = call(f, {"execute": "guest-sync", "arguments": {"id": token}})
    while reply.get("return") != token:
        reply = answer(f)


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    path, args = args[0], args[1:]
    timeout, ping, cmd = 600, False, ""
    while args:
        a = args.pop(0)
        if a == "--timeout":
            timeout = int(args.pop(0))
        elif a == "--ping":
            ping = True
        elif a == "--":
            cmd = " ".join(args)
            break
    end = time.time() + timeout

    if ping:
        while time.time() < end:
            try:
                s, f = connect(path, 10)
                sync(f)
                s.close()
                return 0
            except (OSError, ConnectionError, ValueError):
                time.sleep(5)
        return 1

    s, f = connect(path, 60)
    sync(f)
    reply = call(f, {"execute": "guest-exec",
                     "arguments": {"path": "/bin/bash", "arg": ["-c", cmd], "capture-output": True}})
    if "error" in reply:
        print(f"guest agent refused the command: {reply['error']}", file=sys.stderr)
        return 1
    pid = reply["return"]["pid"]
    while time.time() < end:
        st = call(f, {"execute": "guest-exec-status", "arguments": {"pid": pid}})["return"]
        if st.get("exited"):
            for key, stream in (("out-data", sys.stdout), ("err-data", sys.stderr)):
                if st.get(key):
                    stream.write(base64.b64decode(st[key]).decode(errors="replace"))
            stream.flush()
            return int(st.get("exitcode", 1))
        time.sleep(1)
    print(f"still running after {timeout} s", file=sys.stderr)
    return 124


if __name__ == "__main__":
    sys.exit(main())
