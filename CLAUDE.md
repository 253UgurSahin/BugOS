# BugOS: working rules

## Language: English first

BugOS is English first. Everything written down in this repository from now on is in English:

- commit messages and pull requests;
- code comments, docstrings and new identifiers (functions, variables, files);
- documentation in `docs/` and READMEs;
- test output and messages (`OK` / `FAIL` lines, explanations);
- log and error messages that are not shown to the user in the UI.

Much of the existing code and documentation is still in Dutch. Leave it as it is unless you are changing that part
anyway; then write the new or changed text in English. Do not rename existing Dutch identifiers just for the language:
that breaks tests and other code for no gain.

User-facing UI text keeps going through the translation helpers (`t("Nederlands", "English")` in Python,
`tr(nl, en)` in QML): English is the default, Dutch is a translation. See `docs/TRANSLATING.md`.

## Product standard: a real operating system

BugOS has to feel like a production OS (Windows 11, macOS, Fedora, Bazzite), not like a teaching tool.

- Put features where an OS puts them: a Settings page or sub-page, Task Manager, the Store, a system service or the
  shell. No separate wizard or explainer app when a Settings page will do.
- Use standard OS wording ("Battery", "Charge limit", "Sign-in options", "Captures"), short labels and one-line
  descriptions. No chatty explanations, no tutorial text, no "in plain words" asides in the UI.
- Diagnostics, raw numbers and internals go to the journal or a log, not on screen (see `bugos-memory-log`). The UI
  shows state and actions; detail is one click away at most ("Details", "Advanced").
- Defaults that are safe and quiet, and a real backend (systemd units, polkit, D-Bus, sysfs, kernel interfaces)
  instead of a script that pretends. A setting the hardware does not support is not shown at all (no greyed-out row,
  no "Not supported" line); log why it is hidden to the journal. Only an action the user started that then fails gets
  a short, honest message.
- Settings that affect each other say so. When one setting overrides, limits or switches off another (Zero RPM and a
  fan curve, Game mode and Night light, HDR on Display and HDR in games), the affected row shows one short line naming
  what takes precedence, with a link to it, and a row that does nothing while the other is on is disabled with that
  reason. Every such dependency is listed in one place in code and a test checks that each one is shown.
- New features carry a "Beta" label (page title or row) until they are proven on real hardware; remove the label only
  when the owner confirms it works.

## What's new: the update log of the OS

The list in Settings > Updates ("What's new in your version", "What's in the update") is for the person who uses
BugOS. It is made from the commit subjects by `build_files/changes.py`.

- Only changes to the OS are listed. A website fix is not an OS fix and never appears there. Put website work in its
  own commit, apart from changes to the OS, so that it stays out.
- No codes: no bug numbers (`B746`), commit hashes, `fix(...)` prefixes, file names or function names. A number is
  only allowed in the `fix(B746):` prefix of a commit, which the list leaves out.
- Simple text: one short sentence that says what the user notices, in everyday words.
