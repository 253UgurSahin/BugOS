#!/usr/bin/env python3
"""What is new in this BugOS: the list of changes that goes into the image (GitHub, .github/workflows/build.yml).

    python3 build_files/changes.py --version 2026.12.13 --revision <commit> \
        --previous docker://ghcr.io/253ugursahin/bugos:latest \
        --out build_files/changes.json --label-out /tmp/changes-label

Writes two things:
  - changes.json: this build's version, date and commit, and the commit subjects since the previous published BugOS.
    build.sh (system.sh) puts it in /usr/share/bugos/changes.json; Settings > Updates shows it as "What's new in your
    version".
  - a short form for the image label org.bugos.changes (JSON, well under the size labels can have). A computer reads
    the label of the AVAILABLE update with 'skopeo inspect' (bugos-updates zoek) without downloading the image, and
    Settings shows it as "What's in the update".

The previous BugOS: the commit in its org.opencontainers.image.revision label (this workflow sets it from now on).
Images from before that have no such label: then the commits since that image was built (its created date), and when
even that is not known, the last 20 commits. Nothing here may ever stop a build: when anything fails, the files are
still written, with an empty list.

Python standard library only (it runs on the GitHub runner before the image is built), plus git and skopeo.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

FORMAT = 1
MAX_COMMITS = 200        # in changes.json; what is left over is counted there ("more")
FALLBACK_COMMITS = 20    # when the previous BugOS is not known at all
LABEL_MAX_BYTES = 4000   # registries and podman take far more; small keeps 'skopeo inspect' small
LABEL_MAX_ITEMS = 40
SUBJECT_MAX = 120

# Only changes to the product itself are listed. A commit that touches nothing but the files below (working rules for
# the people and tools that build BugOS, docs, reports, tests, CI, the website, generated translation and search files)
# is left out, and so is a subject about those rules, tests or CI, or one that names a piece of code (bugos_pictures).
NOT_PRODUCT = re.compile(r"^(CLAUDE\.md|AGENTS\.md|[^/]+\.md|docs/|tools/|\.github/|\.claude/|forge-work/|e2e/|website/"
                         r"|system_files/usr/share/bugos/translations/template\.json"
                         r"|system_files/usr/share/bugos/settings-index\.json)")
NOT_PRODUCT_SUBJECT = re.compile(r"CLAUDE\.md|AGENTS\.md|\bAI agents?\b|working rules|^(fix )?tests?\b(?! page)|\bin CI\b"
                                 r"|\b[a-z]+_[a-z]", re.I)

# What some commits say in front: the kind and the number of what they solve, "fix(B746): Win+D shows the desktop".
KIND = re.compile(r"^(fix|feat|perf|docs?|tests?|chore|refactor|ci|build|style)(?:\(([^()]*)\))?!?:\s+(?=\S)")
KINDS_FOR_PEOPLE = ("fix", "feat", "perf")
NUMBERS = re.compile(r"[A-Z]\d+(\s*,\s*[A-Z]\d+)*")


def run(cmd: list[str], timeout: int = 120) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def previous_image(ref: str) -> dict:
    """The labels and build date of the previous BugOS on the registry ({} when it cannot be read)."""
    if not ref:
        return {}
    out = run(["skopeo", "inspect", "--no-tags", ref], timeout=180)
    try:
        data = json.loads(out or "")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def is_commit(rev: str, repo: str) -> bool:
    return bool(rev) and run(["git", "-C", repo, "cat-file", "-e", f"{rev}^{{commit}}"]) is not None


def is_ancestor(old: str, new: str, repo: str) -> bool:
    try:
        return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", old, new],
                              capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def for_people(subject: str) -> str:
    """The subject as Settings shows it: what changed, without the kind and the number in front (B753). An area that
    is named there stays: 'perf(files): a folder opens sooner' is 'Files: a folder opens sooner'."""
    m = KIND.match(subject)
    if not m:
        return subject
    rest, area = subject[m.end():], (m[2] or "").strip()
    if area and not NUMBERS.fullmatch(area):
        return f"{area[0].upper()}{area[1:]}: {rest}"
    # A word starts with a capital; a name of a program (bugos-open-link) is written as it is.
    return rest[0].upper() + rest[1:] if re.match(r"[a-z]+([\s,:']|$)", rest) else rest


def is_product_change(subject: str, files: list[str]) -> bool:
    """False for a commit about how BugOS is built rather than what it does (see NOT_PRODUCT)."""
    kind = KIND.match(subject)
    if (kind and kind[1] not in KINDS_FOR_PEOPLE) or NOT_PRODUCT_SUBJECT.search(for_people(subject)):
        return False
    return not files or any(not NOT_PRODUCT.match(f) for f in files)


def log(repo: str, *args: str) -> list[dict]:
    """Commits that change the product (newest first, no merges) as {commit, date, subject}."""
    out = run(["git", "-C", repo, "log", "--no-merges", "--name-only", "--format=%x1e%h%x1f%cI%x1f%s", *args])
    commits = []
    for block in (out or "").split("\x1e"):
        head, _, rest = block.partition("\n")
        parts = head.split("\x1f")
        if len(parts) != 3 or not parts[2].strip():
            continue
        files = [f for f in rest.splitlines() if f.strip()]
        if is_product_change(parts[2].strip(), files):
            commits.append({"commit": parts[0], "date": parts[1], "subject": for_people(parts[2].strip())})
    return commits


def collect(repo: str, revision: str, previous: dict) -> tuple[list[dict], str | None, str]:
    """(commits, the previous commit or None, how they were found: 'revision', 'date' or 'recent')."""
    labels = previous.get("Labels") or {}
    prev = (labels.get("org.opencontainers.image.revision") or "").strip()
    head = revision or "HEAD"
    if prev and is_commit(prev, repo) and is_ancestor(prev, head, repo):
        return log(repo, f"{prev}..{head}"), prev, "revision"
    created = (previous.get("Created") or "").strip()
    if created:
        commits = log(repo, f"--since={created}", head)
        if commits:
            return commits, None, "date"
    return log(repo, f"-n{FALLBACK_COMMITS}", head), None, "recent"


def changes_document(version: str, revision: str, commits: list[dict], previous_revision: str | None,
                     how: str, built: str | None = None) -> dict:
    return {
        "format": FORMAT,
        "version": version,
        "built": built or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "revision": revision,
        "previous_revision": previous_revision,
        "since": how,
        "changes": commits[:MAX_COMMITS],
        "more": max(0, len(commits) - MAX_COMMITS),
    }


def label_text(doc: dict, max_bytes: int = LABEL_MAX_BYTES) -> str:
    """The short form for the org.bugos.changes label: compact JSON with the newest subjects, cut to fit."""
    subjects = [c["subject"] if len(c["subject"]) <= SUBJECT_MAX else c["subject"][:SUBJECT_MAX - 1] + "…"
                for c in doc.get("changes", [])]
    keep = subjects[:LABEL_MAX_ITEMS]
    while True:
        short = {"format": FORMAT, "version": doc.get("version", ""), "changes": keep,
                 "more": len(subjects) - len(keep) + int(doc.get("more") or 0)}
        text = json.dumps(short, ensure_ascii=False, separators=(",", ":"))
        if len(text.encode("utf-8")) <= max_bytes or not keep:
            return text
        keep = keep[:-1]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--version", default="dev")
    ap.add_argument("--revision", default="")
    ap.add_argument("--previous", default="", help="the previous published image, e.g. docker://ghcr.io/x/bugos:latest")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--out", required=True)
    ap.add_argument("--label-out", required=True)
    a = ap.parse_args(argv)
    try:
        commits, prev, how = collect(a.repo, a.revision, previous_image(a.previous))
    except Exception as e:  # noqa: BLE001  (never stop the build for this)
        print(f"changes.py: could not list the changes ({e}); the list stays empty", file=sys.stderr)
        commits, prev, how = [], None, "none"
    doc = changes_document(a.version, a.revision, commits, prev, how)
    Path(a.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    Path(a.label_out).write_text(label_text(doc), encoding="utf-8")
    print(f"changes.py: {len(commits)} change(s) since {prev or how}")
    for c in commits[:LABEL_MAX_ITEMS]:
        print(f"  {c['commit']} {c['subject']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
