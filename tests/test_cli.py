from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from cleanit.cli import MIN_FILES_PER_PROCESS, cleanit

DIRTY = b"1\n00:00:01,000 --> 00:00:02,000\nAnd if l refuse?\n\n"
CLEAN = b"1\n00:00:01,000 --> 00:00:02,000\nAnd if I refuse?\n\n"
EURO = "2\n00:00:03,000 --> 00:00:04,000\nIt costs 5 €\n\n".encode()


def run(*args: str | Path, stdin: bytes | None = None) -> Result:
    return CliRunner().invoke(cleanit, [str(a) for a in args], input=stdin)


@pytest.fixture
def dirty(tmp_path: Path) -> Path:
    path = tmp_path / "movie.en.srt"
    path.write_bytes(DIRTY)
    return path


def test_clean_file(dirty: Path) -> None:
    result = run("-t", "ocr", dirty)

    assert result.exit_code == 0
    assert "1 subtitle saved / 0 subtitle unchanged" in result.output
    assert "failed" not in result.output
    assert dirty.read_bytes() == CLEAN


@pytest.mark.parametrize("encoding", ["latin-1", "not-an-encoding"])
def test_failed_save_keeps_the_file(dirty: Path, encoding: str) -> None:
    dirty.write_bytes(DIRTY + EURO)

    result = run("-t", "ocr", "-e", encoding, dirty)

    assert result.exit_code == 1
    assert "0 subtitle saved / 0 subtitle unchanged / 1 subtitle failed" in result.output
    assert dirty.read_bytes() == DIRTY + EURO


def test_force_does_not_empty_a_file_without_entries(dirty: Path) -> None:
    dirty.write_bytes(b"This is not a subtitle\n")

    result = run("-t", "ocr", "-f", dirty)

    assert result.exit_code == 1
    assert dirty.read_bytes() == b"This is not a subtitle\n"


@pytest.mark.parametrize("eol", [b"\n", b"\r\n"])
@pytest.mark.parametrize(
    "block",
    [
        pytest.param(b"2\n00:00:03 -> bad\nKeep me\n\n", id="bad arrow"),
        pytest.param(b"2\n00:03,000 --> 00:00:04,000\nKeep me\n\n", id="bad time"),
        pytest.param(b"Text after an empty line\n\n", id="text without a time line"),
    ],
)
@pytest.mark.parametrize("options", [[], ["-f"], ["--test"]])
def test_entry_that_cleanit_cannot_read(
    dirty: Path, caplog: pytest.LogCaptureFixture, options: list[str], block: bytes, eol: bytes
) -> None:
    content = (DIRTY + block + EURO).replace(b"\n", eol)
    dirty.write_bytes(content)

    result = run("-t", "ocr", *options, dirty)

    assert result.exit_code == 1
    assert "1 subtitle failed" in result.output
    assert "line 5" in caplog.text
    assert dirty.read_bytes() == content


@pytest.mark.parametrize("eol", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "windows-1252"])
def test_keep_the_encoding_and_the_line_ending(dirty: Path, encoding: str, eol: str) -> None:
    # the ellipsis is byte 0x85 in windows-1252. latin-1 reads this byte as the end of a line
    text = f"1{eol}00:00:01,000 --> 00:00:02,000{eol}Wait… a café…{eol}And if l refuse?{eol}{eol}"
    dirty.write_bytes(text.encode(encoding))

    assert run("-t", "ocr", dirty).exit_code == 0
    assert dirty.read_bytes() == text.replace("…", "...").replace("if l", "if I").encode(encoding)


def test_keep_a_byte_that_windows_1252_does_not_have(dirty: Path) -> None:
    dirty.write_bytes(DIRTY.replace(b"refuse", b"\x81"))

    assert run("-t", "ocr", dirty).exit_code == 0
    assert dirty.read_bytes() == CLEAN.replace(b"refuse", b"\x81")


def test_utf_8_file_with_a_damaged_byte(dirty: Path) -> None:
    text = DIRTY + "2\n00:00:03,000 --> 00:00:04,000\nÓscar – Öl — Übung\n".encode() + b"caf\xe9\n\n"
    dirty.write_bytes(text)

    assert run("-t", "ocr", dirty).exit_code == 0
    assert dirty.read_bytes() == text.replace(b"if l", b"if I")


def test_byte_order_mark_before_an_empty_line(dirty: Path) -> None:
    dirty.write_bytes(b"\xef\xbb\xbf\n" + DIRTY)

    assert run("-t", "ocr", dirty).exit_code == 0
    assert dirty.read_bytes() == b"\xef\xbb\xbf" + CLEAN


@pytest.mark.parametrize(
    "options, message",
    [
        pytest.param([], "0 subtitle saved / 1 subtitle unchanged", id="no option"),
        pytest.param(["-f"], "1 subtitle saved / 0 subtitle unchanged", id="force"),
    ],
)
def test_report_of_a_file_without_changes(dirty: Path, options: list[str], message: str) -> None:
    dirty.write_bytes(CLEAN)

    assert message in run("-t", "ocr", *options, dirty).output


def test_force_keeps_an_empty_file(dirty: Path) -> None:
    dirty.write_bytes(b"")

    assert run("-t", "ocr", "-f", dirty).exit_code == 0
    assert dirty.read_bytes() == b""


def test_save_a_file_when_the_rules_remove_all_entries(dirty: Path) -> None:
    dirty.write_bytes(b"1\n00:00:01,000 --> 00:00:02,000\n[DOOR SLAMS]\n\n")

    result = run("-t", "no-sdh", dirty)

    assert result.exit_code == 0
    assert dirty.read_bytes() == b""


def test_failed_file_does_not_stop_the_other_files(dirty: Path) -> None:
    bad = dirty.with_name("a.en.srt")
    bad.write_bytes(DIRTY + EURO)

    result = run("-t", "ocr", "-e", "latin-1", dirty.parent)

    assert result.exit_code == 1
    assert "1 subtitle saved / 0 subtitle unchanged / 1 subtitle failed" in result.output
    assert dirty.read_bytes() == CLEAN


@pytest.mark.parametrize("options", [[], ["--debug"]])
def test_many_files(tmp_path: Path, options: list[str]) -> None:
    dirty = [tmp_path / f"{i}.en.srt" for i in range(2 * MIN_FILES_PER_PROCESS)]
    for path in dirty:
        path.write_bytes(DIRTY)
    (tmp_path / "clean.en.srt").write_bytes(CLEAN)
    bad = tmp_path / "bad.en.srt"
    bad.write_bytes(DIRTY + EURO)

    result = run("-t", "ocr", "-e", "latin-1", *options, tmp_path)

    assert result.exit_code == 1
    assert f"{len(dirty)} subtitles saved / 1 subtitle unchanged / 1 subtitle failed" in result.output
    assert {path.read_bytes() for path in dirty} == {CLEAN}
    assert bad.read_bytes() == DIRTY + EURO


def test_clean_a_file_only_once(dirty: Path) -> None:
    result = run("-t", "ocr", dirty, dirty.parent)

    assert "1 subtitle collected" in result.output
    assert dirty.read_bytes() == CLEAN


def test_language_filter_accepts_a_file_with_a_flag(dirty: Path) -> None:
    forced = dirty.rename(dirty.with_name("movie.en.forced.srt"))

    assert run("-t", "ocr", "-l", "en", forced).exit_code == 0
    assert forced.read_bytes() == CLEAN


def test_language_filter_with_a_region(dirty: Path) -> None:
    latin_american = dirty.rename(dirty.with_name("movie.es-419.srt"))

    assert "1 subtitle collected" in run("-t", "ocr", "-l", "es-419", latin_american).output
    assert "0 subtitle collected" in run("-t", "ocr", "-l", "es", latin_american).output


def test_missing_path(dirty: Path) -> None:
    result = run("-t", "ocr", dirty.with_name("missing.srt"), dirty)

    assert result.exit_code == 1
    assert "missing.srt" in result.stderr
    assert "1 path ignored" in result.output
    assert dirty.read_bytes() == CLEAN


def test_missing_config(dirty: Path) -> None:
    result = run("-t", "ocr", "-c", dirty.with_name("missing.yml"), dirty)

    assert result.exit_code == 2
    assert dirty.read_bytes() == DIRTY


@pytest.mark.parametrize(
    "name, content, message",
    [
        pytest.param("r.yml", "rules: [\n", "r.yml: while parsing", id="yaml"),
        pytest.param("r.json", "{", "r.json: Expecting", id="json"),
        pytest.param("r.yml", "", "r.yml: None is not of type 'object'", id="empty"),
        pytest.param("r.yml", "rules:\n  a:\n    disabled: true\n", "in the rule a: ", id="unknown rule"),
        pytest.param("r.yml", "rules:\n  1:\n    patterns: x\n", "r.yml: ", id="number as a name"),
        pytest.param("r.yml", "rules:\n  a:\n    pattern: x\n", "r.yml: Additional properties", id="field"),
        pytest.param("r.yml", "rules:\n  a:\n    patterns: '('\n", "in the rule a: missing )", id="pattern"),
        pytest.param("r.yml", "rules:\n  a:\n    patterns: x\n    languages: xx-yy\n", "in the rule a:", id="language"),
    ],
)
def test_invalid_config(dirty: Path, name: str, content: str, message: str) -> None:
    config = dirty.with_name(name)
    config.write_text(content)

    result = run("-t", "ocr", "-c", config, dirty)

    assert result.exit_code == 2
    assert "Error: Invalid configuration in " in result.stderr
    assert message in result.stderr
    assert dirty.read_bytes() == DIRTY


@pytest.mark.parametrize("tags", [["no-sdhh"], ["ocr", "no-sdhh"]])
def test_unknown_tag(dirty: Path, tags: list[str]) -> None:
    result = run(*[arg for tag in tags for arg in ("-t", tag)], dirty)

    assert result.exit_code == 2
    assert "no-sdhh" in result.stderr
    assert "Available tags: all, default" in result.stderr
    assert dirty.read_bytes() == DIRTY


def test_all_tag(dirty: Path) -> None:
    assert run("-t", "all", dirty).exit_code == 0
    assert dirty.read_bytes() == CLEAN


def test_no_rules_for_the_tag(dirty: Path) -> None:
    config = dirty.with_name("rules.yml")
    config.write_text("rules:\n  my-rule[custom]:\n    tags: custom\n    patterns: x\n    disabled: true\n")

    result = run("-t", "custom", "-c", config, dirty)

    assert result.exit_code == 2
    assert "No rules defined" in result.stderr


def test_tag_of_a_custom_rule(dirty: Path) -> None:
    config = dirty.with_name("rules.yml")
    config.write_text("rules:\n  my-rule[custom]:\n    tags: custom\n    patterns: refuse\n    replacement: agree\n")

    result = run("-t", "custom", "-c", config, dirty)

    assert result.exit_code == 0
    assert dirty.read_bytes() == DIRTY.replace(b"refuse", b"agree")


@pytest.mark.parametrize("options", [[], ["--debug"]])
def test_test_mode_reports_changes(dirty: Path, options: list[str]) -> None:
    dirty.with_name("clean.en.srt").write_bytes(CLEAN)

    result = run("-t", "ocr", "--test", *options, dirty.parent)

    assert result.exit_code == 0
    assert "1 subtitle would change / 1 subtitle unchanged" in result.output
    assert dirty.read_bytes() == DIRTY


@pytest.mark.parametrize(
    "options, stdin, expected",
    [
        pytest.param(["-l", "en"], DIRTY, CLEAN, id="language rules"),
        pytest.param([], DIRTY, DIRTY, id="no language"),
        pytest.param(["-l", "en"], CLEAN.strip(), CLEAN.strip(), id="unchanged"),
        pytest.param(["-l", "en"], DIRTY.replace(b"\n", b"\r\n"), CLEAN.replace(b"\n", b"\r\n"), id="crlf"),
        pytest.param(["-e", "utf-16-le"], CLEAN, CLEAN.decode().encode("utf-16-le"), id="encoding"),
    ],
)
def test_stdin(options: list[str], stdin: bytes, expected: bytes) -> None:
    result = run("-t", "ocr", *options, "-", stdin=stdin)

    assert result.exit_code == 0
    assert result.stdout_bytes == expected
    assert result.stderr == ""


@pytest.mark.parametrize(
    "options, stdin",
    [
        pytest.param(["-e", "latin-1"], DIRTY + EURO, id="save"),
        pytest.param([], DIRTY + b"2\nbad\n\n", id="read"),
    ],
)
def test_stdin_failure_writes_nothing_to_stdout(options: list[str], stdin: bytes) -> None:
    result = run("-t", "ocr", "-l", "en", *options, "-", stdin=stdin)

    assert result.exit_code == 1
    # a crash also gives the exit code 1
    assert isinstance(result.exception, SystemExit)
    assert result.stdout_bytes == b""


def test_stdin_test_mode_reports_to_stderr() -> None:
    result = run("-t", "ocr", "-l", "en", "--test", "-", stdin=DIRTY)

    assert result.exit_code == 0
    assert result.stdout_bytes == b""
    assert "1 subtitle would change" in result.stderr


@pytest.mark.parametrize("args", [["-", "movie.en.srt"], ["-l", "en", "-l", "pt", "-"]])
def test_stdin_usage_errors(args: list[str]) -> None:
    result = run("-t", "ocr", *args, stdin=DIRTY)

    assert result.exit_code == 2
    assert "accepts only one language" in result.stderr
