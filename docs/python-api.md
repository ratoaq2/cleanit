# Python API

You can use cleanit in your Python code. This example cleans one file with the `default` rules:

```python
from cleanit import Config, Subtitle

sub = Subtitle("movie.en.srt")
cfg = Config.from_path()
rules = cfg.select_rules(tags={"default"})
if sub.clean(rules):
    sub.save()
```

- `Subtitle(path)` reads the language from the file name, as the command does. `Subtitle.flags` has the flags of
  the file name, for example `{"sdh"}` for `movie.en.sdh.srt`.
- `Config.from_path()` loads the built-in rules and the rule files in your configuration folder. To add
  your own rule file, give its path: `Config.from_path("my-rules.yml")`. You can also give a folder. Then
  cleanit loads the rule files in it with a name such as `cleanit-custom.yml`.
  An invalid rule file raises an error, with the file or the rule name in a note.
- `Config.select_rules(tags=...)` selects the rules with these tags. The tags are the same as for `-t`.
- `Subtitle.clean(rules)` applies the rules for the language of the file. It returns `True` when a rule
  changed the text. It raises a `ValueError` when it cannot read an entry, for example a wrong time line.
- `Subtitle.save()` writes the result into the same file. It does not make a backup. To write to another
  file, give its path: `sub.save("clean.en.srt")`. It raises an error, and does not change the file, when the
  encoding does not have a character of the text.
