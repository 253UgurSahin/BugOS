#!/usr/bin/env python3
"""The BugOS file window for Windows programs: build_files/wine-dialogs and /usr/libexec/bugos-wine-chooser.

No Wine here: the image build compiles the changed Wine files and tools/test_image.sh checks them. Checked here: the
helper turns a request of the Wine dialogs into the right BugOS file chooser and writes the answer Wine reads, and
patch.py changes Wine's source only when all its places are there. Everything runs offscreen in a temporary home.

Usage: python3 tools/test_wine_chooser.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
DIALOGS = ROOT / "build_files" / "wine-dialogs"
TMP = Path(tempfile.mkdtemp(prefix="bugos-wine-chooser-test-"))
os.environ.update(HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "config"), XDG_DATA_HOME=str(TMP / "data"),
                  XDG_CACHE_HOME=str(TMP / "cache"), LANG="en_US.UTF-8", LANGUAGE="en", QT_QPA_PLATFORM="offscreen")
(TMP / "home").mkdir()
sys.dont_write_bytecode = True
sys.path.insert(0, str(SYSTEM / "usr" / "lib" / "bugos" / "python"))

failures: list[str] = []


def check(condition: bool, what: str) -> None:
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures.append(what)


def load(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


def request(mode: str, *, title: str = "", folder: Path | str = "", fixed: str = "1", name: str = "",
            button: str = "", ending: str = "", extend: str = "0", index: int = 0, filters=()) -> Path:
    """A request file with the fields in the order bugos_dialog.h writes them."""
    fields = ["bugos-dialog-1", mode, title, str(folder), fixed, name, button, ending, extend, "MobaXterm.exe",
              str(index), *(part for pair in filters for part in pair)]
    path = TMP / "request"
    path.write_bytes(b"".join(f.encode() + b"\0" for f in fields))
    return path


def main() -> int:
    helper = load("bugos_wine_chooser", SYSTEM / "usr" / "libexec" / "bugos-wine-chooser")
    header = (DIALOGS / "bugos_dialog.h").read_text(encoding="utf-8")

    for path in ("/usr/libexec/bugos-wine-chooser", "/usr/bin/bugos-files"):
        check(f'"{path}"' in header and os.access(SYSTEM / path.lstrip("/"), os.X_OK),
              f"Wine starts {path}, and it is there to run")

    folder = TMP / "demo"
    folder.mkdir()
    (folder / "notes.txt").write_text("hello")
    (folder / "todo.log").write_text("x")

    from bugos_ui import maak_app
    import bugos_kiezer as kiezer
    app = maak_app("bugos-kiezer", "bugos-kiezer", ["test"])

    def ask(path: Path):
        order = helper.order(helper.read_request(str(path)))
        window = kiezer.KiesVenster(None, order)
        window.show()
        for _ in range(20):
            app.processEvents()
        return order, window

    def close(window) -> None:
        window.reject()
        window.deleteLater()
        app.processEvents()

    def save_as(window, order, typed: str) -> list[str]:
        window.naam.setText(typed)
        window.kies()
        app.processEvents()
        answer = helper.answer_fields(order.filters, window.uitkomst)
        close(window)
        return answer

    types = [("Text files (*.txt)", "*.txt;*.log"), ("All files (*.*)", "*.*")]

    order, window = ask(request("open", title="Pick a key", folder=folder, filters=types, index=2))
    check(window.windowTitle() == "Pick a key" and window.huidig == folder, "the program's title and folder are used")
    check([f.naam for f in order.filters] == [name for name, _spec in types] and order.filter_nu is order.filters[1],
          "the program's file types are there, with the one it chose")
    check(order.filters[1].patronen[0][1] == "*", "'*.*' of Windows means every file, also without a dot")
    check(order.soort == "open" and not order.meer and order.sleutel == "windows/mobaxterm.exe/open",
          "every program remembers its own folder")
    close(window)

    order, window = ask(request("open-multiple", folder=folder))
    check(order.meer and order.soort == "open", "a program that asks for several files gets that")
    close(window)

    order, window = ask(request("folder", folder=folder))
    check(order.soort == "map", "a folder question shows the folder chooser")
    close(window)

    order, window = ask(request("save", folder=folder, name="report", ending="txt", extend="1", filters=types, index=1))
    answer = save_as(window, order, "report")
    check(answer == ["ok", "1", str(folder / "report.txt")], f"saving puts the file type's ending behind it: {answer}")

    order, window = ask(request("save", folder=folder, ending="txt", extend="1", filters=types, index=2))
    answer = save_as(window, order, "report")
    check(answer == ["ok", "2", str(folder / "report.txt")],
          f"with 'All files' the program's default ending is used: {answer}")

    order, window = ask(request("save", folder=folder, ending="txt", extend="1", filters=types, index=1))
    answer = save_as(window, order, "backup.bak")
    check(answer == ["ok", "1", str(folder / "backup.bak")], f"a name with an ending keeps it: {answer}")

    order, window = ask(request("save", folder=folder, ending="txt", extend="0", filters=types, index=2))
    answer = save_as(window, order, "README")
    check(answer == ["ok", "2", str(folder / "README")], f"no default ending when the program gives none: {answer}")

    check(helper.answer_fields([], None) == ["cancel"], "Cancel is answered as Cancel")
    answer_file = TMP / "answer"
    helper.write_answer(str(answer_file), ["ok", "1", str(folder / "notes.txt")])
    check(answer_file.read_bytes() == f"ok\x001\x00{folder / 'notes.txt'}\x00".encode(),
          "the answer file is what Wine reads: fields that each end with a NUL")
    try:
        bad = TMP / "bad"
        bad.write_bytes(b"something else\0")
        helper.read_request(str(bad))
        check(False, "another file is not taken as a request")
    except ValueError:
        check(True, "another file is not taken as a request")

    # patch.py: all places or nothing (the image build then keeps Fedora's files).
    patch = load("wine_dialogs_patch", DIALOGS / "patch.py")
    source = TMP / "wine"
    (source / "include" / "wine").mkdir(parents=True)
    for name, places in patch.PLACES.items():
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_text("".join(find + "\n" for find, _add, _before in places), encoding="utf-8")
    original = {name: (source / name).read_text(encoding="utf-8") for name in patch.PLACES}
    last = list(patch.PLACES)[-1]
    (source / last).write_text("another Wine\n", encoding="utf-8")
    sys.argv = ["patch.py", str(source)]
    check(patch.main() == 1, "patch.py stops when a place is not there")
    check(all((source / name).read_text(encoding="utf-8") == original[name] for name in patch.PLACES if name != last),
          "and then changes no file at all")
    (source / last).write_text(original[last], encoding="utf-8")
    check(patch.main() == 0 and (source / "include" / "wine" / "bugos_dialog.h").is_file(),
          "with all places there it changes them and adds bugos_dialog.h")
    for name in patch.PLACES:
        text = (source / name).read_text(encoding="utf-8")
        check(text.count('#include "wine/bugos_dialog.h"') == 1, f"{name} uses bugos_dialog.h")

    print(f"\n{len(failures)} failed" if failures else "\nAll checks passed")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
