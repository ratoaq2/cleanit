# Testing

There are three kinds of data tests. All use the built-in rules.

## Rule examples

The `examples:` of each rule are test cases. `tests/test_rule.py` makes one test for each example. The
test applies only that one rule. The key is the input text, and the value is the expected text. A `null` value means that the rule removes
the entry. YAML `|` blocks keep the line breaks of a multi-line entry.

For a rule fix, add examples first. Add examples for text that the rule must not change. You do not need
new Python test code.

```bash
uv run pytest -q --tb=short tests/test_rule.py -k "some text of the example input"
```

## Full-pipeline cases

Each folder in `tests/data/cases/` is one case. `tests/test_data.py` runs `Subtitle.clean` on the input
file, with the rules of the case, and compares the result with the expected file. This checks the rule
selection by tag and language, the order of the rules, and the new entry numbers.

A case folder contains:

- `meta.yaml`: `description` (why the case exists) and `tags` (the rule tags to select).
- `input.<lang>.srt` and `expected.<lang>.srt`. The language comes from the file name, in the same way as
  for real files (`get_subtitle_language` in `cleanit/subtitle.py`). Do not add the language to
  `meta.yaml`.

The test ID is the folder name:

```bash
uv run pytest -q --tb=short tests/test_data.py -k "ocr-o2-oxygen-preserved-en"
```

To add a case, add a new folder with this layout. Use invented names and titles. Do not copy text from
real subtitles.

## Downloaded subtitles

`tests/test_downloads.py` cleans real subtitles. `tests/data/downloads.yaml` lists them.
The repo does not contain the subtitles, because other people own the text. The test downloads each file one time
and keeps it in `.cache/downloads/`. This folder is not in git.

The test cleans each file two times:

- With `default`: cleanit removes the SDH, lyrics, and credits.
- With `minimal`: they stay in the text, because `no-sdh`, `no-lyrics`, and `no-spam` are off. This shows damage that
  the other rules do to them. With `default` you cannot see it, because the text is removed.

Each entry has these fields:

- The key is the file name. It gives the language.
- `description`: the scenario and the source.
- `url`: a link that does not change. For Wikimedia Commons, use the `oldid` of the revision.
- `range`: only for OPUS, a public copy of OpenSubtitles files in large ZIP archives. It is the position of the
  compressed XML file in the archive, so the test downloads only that file. The test converts the XML to SubRip.
- `sha256`: the hash of the download. The test fails when the download is different.
- `default` and `minimal`: the result for each tag.
  - `expected`: the hash of the correct result.
  - `actual` and `known_bugs`: only when the result of cleanit is not correct. `actual` is the hash of that result.
    Each line of `known_bugs` is a regular expression and its replacement. Together they change each entry of the
    result to the correct text. An empty entry is removed.
- `error`: the error message, for a file that cleanit must refuse. It replaces `default` and `minimal`.

A result with `known_bugs` gives `xfailed`, not `passed`. It still fails when a rule change gives another result. When
you fix a bug, the test tells you to update `actual`, and then to remove the line of the bug. After the last bug, it
tells you to remove `actual` and `known_bugs`.

A correct result has no OCR errors, credits, or speaker names, and no damage to the dialogue. Brackets that are a part
of a sentence stay. Spelling errors and missing spaces of the source stay too. Songs with `#`, `*`, `~`, or `♫` stay,
because no rule removes them.

When a rule change gives a different result, the test shows the difference. Examine it. If the change is good, copy the
new hash from the message to the field that it names. The difference is from the last accepted result on your computer.
Without one, it is from the download. Run the test before you change a rule, to get a short difference.

When the network or the server is not available, the tests skip on your computer and fail in CI.

To add a file, use only a source that permits automated downloads. Add the entry with an empty `sha256` and empty
`expected` hashes, and run the test. Each failure shows the hash. Examine the full result before you copy the hash. When
you find a bug, also add an invented example to the rule.

OPUS joins the lines of a sentence and starts a new line for each sentence. Do not use it to test line breaks.
