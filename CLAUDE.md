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
