# Fixtures for tools/test_games_compat.py and tools/test_store_games.py

- `awacy-games.json`: eleven entries copied from Are We Anti-Cheat Yet's `games.json` (MIT, Copyright © 2021 Starz0r,
  Curve), December 2026, with `notes` and `updates` shortened. Real field names and value shapes (Steam ids as
  strings, Epic ids as objects, an entry without store ids).
- `protondb-sample.json`: three reports copied from the ProtonDB export `reports_nov1_2026` (ODbL 1.0,
  github.com/bdefore/protondb-data), with the free-text `notes` removed. The tests add generated reports of the same
  shape and pack them into a `reports_<mon><d>_<yyyy>.tar.gz` in a temporary folder.
