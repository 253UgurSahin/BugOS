# 🌍 Translating BugOS

BugOS should work in **every language**. KDE (the engine) is already translated into more than 50 languages.
Our own BugOS screens are in English and Dutch. For all other languages we need your help.

## How does it work?

In the code, every text is written twice, in Dutch and in English: `t("Nederlands", "English")`.
English is the default. For other languages BugOS looks in a little dictionary: `system_files/usr/share/bugos/translations/<taal>.json`.

This is what such a little dictionary looks like:

```json
{
  "Settings": "Einstellungen",
  "Something is not working": "Etwas funktioniert nicht"
}
```

On the left is the English text, on the right the translation. If a translation is missing, BugOS shows the English text.

## Add a language yourself

1. Make a copy of `template.json` and name it after your language. Use the two-letter code: `de.json` (German), `tr.json` (Turkish), `fr.json` (French), and so on.
2. Fill in the translations on the right.
3. Send it in through GitHub (a Pull Request), or email it to the makers.

Text between `{` and `}`, or a `\n` (new line), you leave exactly as it is. A translation with something else between `{` and
`}` than the text is not used, and the script below names it.

## For the makers: updating the template

After adding new texts, run:

```bash
python3 tools/collect-translations.py
```

To update an existing language (translations that are already there are kept):

```bash
python3 tools/collect-translations.py de
```

A translation of a text that BugOS no longer has is kept too, at the end of the file, and the script says which ones those are.

The script writes to `system_files/usr/share/bugos/translations/`, the same folder the apps read from.
Run it again after merging new screens, so `template.json` has every text.

A text may also reach `t()` through a table, a class or an argument, like `t(*ROW)` or `t(self.title_nl, self.title_en)`: the
script follows the name back to the texts (`tools/texts_by_name.py`). A call where it cannot do that is named, and then
`tools/test_edges.py` fails. For texts from a data file, add the function and the file to `FROM_FILES` in the script.

### What cannot be translated yet

Texts with a changing part in them are written as an f-string, like `t(f"{n} GB vrij", f"{n} GB free")`, or in a
bash script with a variable, like `t "$n is klaar" "$n is ready"`. The English text is different every time, so it
cannot be looked up in a dictionary: these texts stay in English for now. The script skips them and tells you how
many there are.

To make such a text translatable, write it with a placeholder and fill it in afterwards:
`t("{n} GB vrij", "{n} GB free").format(n=n)`. Then `"{n} GB free"` lands in `template.json`, and the
translator keeps `{n}` exactly as it is. In bash printf does that:
`printf "$(t "%s is klaar" "%s is ready")" "$n"`.

The start menu, the quick menu and the taskbar (QML) and the start-menu helper `bugos-start-data`, which show the
names in the `.desktop` files, do not read these dictionaries yet: they only know Dutch and English. With a
`de.json`, the BugOS apps become German, but those parts stay English for now (U276). `collect-translations.py`
does not collect their texts either.

A few texts in the apps are chosen by language without `t()`, so they only exist in Dutch and English too: the lists
of the Store and the activity log of Quarantine. Of the cities in the list of time zones, `template.json` has the ones
with a Dutch name of their own (Athens, Moscow); the others keep their English name.
