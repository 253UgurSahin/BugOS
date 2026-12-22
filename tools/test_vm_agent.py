#!/usr/bin/env python3
"""tools/vm_agent.py: runs a command in the test VM through QEMU's guest agent (used by update-test.yml).

A stand-in for the agent answers on a UNIX socket, as the real one does: one answer per question, in order. Checks:
  1. the output and the exit code of the command come through;
  2. B613: an answer to an earlier question that was given up on (a slow VM) is still in the line: it is thrown away,
     and the answer to the next question is not mixed up with it;
  3. a command that goes on too long ends with 124.
Run: python3 tools/test_vm_agent.py
"""
import base64
import json
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors = 0


def check(good: bool, what: str) -> None:
    global errors
    errors += not good
    print(f"{'OK   ' if good else 'FAIL '} {what}")


def run(late: list[dict], ends: bool = True, timeout: int = 20) -> subprocess.CompletedProcess:
    """vm_agent.py against an agent that first still has these late answers to give."""
    with tempfile.TemporaryDirectory() as folder:
        path = f"{folder}/qga.sock"
        server = socket.socket(socket.AF_UNIX)
        server.bind(path)
        server.listen(1)

        def agent() -> None:
            line, _ = server.accept()
            f = line.makefile("rw")
            for answer in late:
                f.write(json.dumps(answer) + "\n")
            f.flush()
            for question in f:
                q = json.loads(question)
                answer = {"guest-sync": lambda q=q: q["arguments"]["id"],
                          "guest-exec": lambda: {"pid": 7},
                          "guest-exec-status": lambda: {"exited": True, "exitcode": 3,
                                                        "out-data": base64.b64encode(b"hello\n").decode()}
                          if ends else {"exited": False}}[q["execute"]]()
                f.write(json.dumps({"return": answer}) + "\n")
                try:
                    f.flush()
                except OSError:
                    return
        threading.Thread(target=agent, daemon=True).start()
        try:
            return subprocess.run([sys.executable, str(ROOT / "tools/vm_agent.py"), path, "--timeout", str(timeout), "--",
                                   "echo hello; exit 3"], capture_output=True, text=True, timeout=40)
        finally:
            server.close()


r = run([])
check((r.returncode, r.stdout) == (3, "hello\n"), f"the output and the exit code come through ({r.returncode}, {r.stdout!r})")
r = run([{"return": {"exited": False}}, {"return": {"pid": 5}}])
check((r.returncode, r.stdout) == (3, "hello\n"),
      f"late answers to an earlier question are thrown away ({r.returncode}, {r.stdout!r}, {r.stderr[-90:]!r})")
r = run([], ends=False, timeout=2)
check(r.returncode == 124 and "still running after 2 s" in r.stderr, f"a command that goes on too long: 124 ({r.returncode})")
print(f"{errors} failure(s).")
sys.exit(1 if errors else 0)
