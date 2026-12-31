# Changelog

## Unreleased

## 0.6.3

**Release date:** 2026-12-31

- With babelfish 0.7, do not read a common word in a file name as a language. For example, `movie.iron.srt` became Ossetian

## 0.6.2

**Release date:** 2026-12-31

- Read the region in a language code, for example `movie.es-419.srt` and `-l es-419` (Latin American Spanish)
- Support babelfish 0.7. babelfish 0.6.1 still works

## 0.6.1

**Release date:** 2026-12-26

- Keep the abbreviation `Rel.` in Portuguese subtitles, for example `Rel. Exteriores`. Before, it became `Rei.`
- Keep correct text that cleanit damaged:
  - Brackets that are a part of the sentence, for example `the university (UFF).`, `401(k)`, and `(2002)`
  - `PS:`, times such as `7:00 am`, and the dashes of `- Yes. - No.` and `-- and then`
  - Words such as `decreto papal` and `irmandade`, and numbers such as `2011 could`
  - The line break, when a line starts or ends with a space
- Fix more OCR errors:
  - English, German, and Portuguese: `lt's`, `lch`, `lmpossível`, `couId`, `wiII`, `KapitoI`, and `1 5 minutes`
  - English: `Iike`, `AII`, `0ur`, `N0T`, and `it''s`
  - Portuguese: `Ihe`, `trazê-Io`, `sô`, `prôxima`, and `â noite`
- Correct letters with a broken encoding: `estÃ¡` becomes `está`. Remove broken style codes, for example `480)}`
- Remove more speaker names (`(NAME):`, `McCOY:`, `>>`) and credits (`Untertitel von:`, `Subtitles:`, `Synced by`)
- Do not become very slow on an entry with many long lines and a dash at the start
- The command cleans 10 or more files faster: it uses up to 8 processes. `--debug` uses one process
- The command cleans a file only once, when two paths contain it
- Start about 0.1 seconds faster: read the rule files with the C loader of PyYAML, when it is available
- Remove a space before `?`, `!`, `,`, and `;` in English, German, and Portuguese
- Change the German quotes `„` and `‚` to straight quotes. Before, cleanit changed only the closing quotes

## 0.6.0

**Release date:** 2026-12-25

- Breaking: the exit code is 1 when a path does not exist or a file fails. It is 2 for an unknown tag, an invalid
  or missing rule file, or no rules. Before, it was 0 for most of these errors. The summary shows the number of
  failed files
- Breaking: cleanit does not change a file with an entry that it cannot read, for example an entry with a wrong time
  line. It reports the file as failed. `Subtitle.clean` raises a `ValueError`. Before, a save removed these entries,
  and `--force` emptied a file that is not a subtitle
- Breaking: `movie.en.hi.srt` is now English, not Hindi. cleanit finds the language in file names with flags or a
  track number, for example `movie.en.forced.srt`, with the same rules as pgsrip. `movie.hi.srt` is still Hindi,
  but not in pgsrip. `Subtitle.flags` has the flags
- Breaking: drop Python 3.10 support. Add Python 3.15 support. The Docker image uses Python 3.15
- Read from stdin and write to stdout with `-`
- `--test` reports how many files would change. `--debug` also shows the summary
- Fix data loss: a failed save, for example with an encoding that does not have a character, cut the file
- Fix data loss: a save could remove an ellipsis at the end of a line. cleanit now reads Western European files as
  `windows-1252`, not `latin-1`
- Fix damaged letters: cleanit now reads a UTF-8 file with some wrong bytes as UTF-8, and keeps these bytes
- Read UTF-16 files that start with a byte order mark. A save now keeps a byte order mark
- Show a short error, with the file or the rule name, for an invalid rule file. The rule files in the configuration
  folder load at the first `Config`, not at the import of cleanit
- Read rule files as UTF-8 on all systems. Before, Windows used a different encoding with Python 3.14 or older
- Fix a crash at start with an old click version. cleanit now needs click 8.5.0 or newer
- Fix `Config.from_path` with a folder: it loaded the rule files only when the folder was the current folder
- Add a logo and the new tagline "Clean your subtitles"
- Rewrite the README for new users, with a demo GIF and a FAQ. Move the Python API to `docs/python-api.md`

## 0.5.1

**Release date:** 2026-09-20

- Add `--version` option to the CLI
- Stop release tags like DTS, AAC, SDR, and SDH from being detected as languages
- Switch lint hook to pre-commit

## 0.5.0

**Release date:** 2026-09-18

- Modernize packaging, linting, and CI tooling
- Fix OCR rules that wrongly matched real words, plurals, and names
- Remove pt-BR sync credits, upload credits, and anti-piracy notices from subtitles
- Drop orphan dash-only lines left behind by SDH removal

## 0.4.9

**Release date:** 2025-07-26

- Update dependencies and supported python versions

## 0.4.8

**Release date:** 2024-06-23

- Drop python 3.8 support
- Add python 3.12 support
- Add support to arm docker images
- Added new no-spam pt rules

## 0.4.7

**Release date:** 2023-02-12

- Add new `ocr` and `no-spam` rules

## 0.4.6

**Release date:** 2023-01-09

- Add more spam rules for Portuguese language

## 0.4.5

**Release date:** 2022-12-31

- Add option to filter out old subtitles

## 0.4.4

**Release date:** 2021-04-07

- Properly handle PermissionError when searching for default configurations

## 0.4.3

**Release date:** 2021-04-07

- Better error handling
- Updated out-of-box rules

## 0.4.2

**Release date:** 2021-03-20

- Fixes default configuration loading

## 0.4.1

**Release date:** 2021-03-16

- Fixes missing default configuration files

## 0.4.0

**Release date:** 2021-03-16

- Major refactoring
- Drop python 2 support
- Added support for languages and tags
- Added default rules

## 0.3.0

**Release date:** 2021-03-02

- Python 3.x support

## 0.2.1

**Release date:** 2016-02-28

- Adding guess encoding back without python-magic dependency

## 0.2

**Release date:** 2016-02-27

- Removing chardet and python-magic dependencies. Either encoding is
  specified or it should be guessed by pysrt

## 0.1

**Release date:** 2015-10-16

- Initial release
