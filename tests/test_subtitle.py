from pathlib import Path

import pytest
from babelfish import Language, language_converters

from cleanit.config import Config
from cleanit.subtitle import NON_LANGUAGE_CODES, Subtitle, get_subtitle_language


@pytest.mark.parametrize(
    "path, expected",
    [
        ("movie.en.srt", "en"),
        ("movie.pt-BR.srt", "pt-BR"),
        ("movie.pb.srt", "pt-BR"),
        ("movie.pob.srt", "pt-BR"),
        ("movie.scc.srt", "sr"),
        ("movie.zht.srt", "zh-TW"),
        ("movie.es-419.srt", "es-419"),
        ("movie.srt", "und"),
    ],
)
def test_get_subtitle_language(path: str, expected: str) -> None:
    assert get_subtitle_language(path) == Language.fromietf(expected)


def test_converter_for_other_packages() -> None:
    assert {"en", "ger", "English", "pob"} <= language_converters["cleanit"].codes
    assert Language.fromcleanit("es-419").cleanit == "es-419"


@pytest.mark.parametrize("code", sorted(NON_LANGUAGE_CODES))
def test_get_subtitle_language_ignores_release_tags(code: str) -> None:
    assert get_subtitle_language(f"movie.{code}.srt") == Language("und")
    assert get_subtitle_language(f"movie.{code.upper()}.srt") == Language("und")


@pytest.mark.parametrize("name", ["bliss", "cuba", "iron", "male", "mo", "nora", "occidental"])
def test_get_subtitle_language_ignores_common_words(name: str) -> None:
    assert get_subtitle_language(f"movie.{name}.srt") == Language("und")
    assert get_subtitle_language(f"movie.{name.title()}.srt") == Language("und")


@pytest.mark.parametrize(
    "name, expected",
    [
        ("English", "en"),
        ("german", "de"),
        ("CHINESE", "zh"),
        # alternate names since babelfish 0.7
        ("Inuktitut", "iu"),
        ("Nyanja", "ny"),
        ("Ossetian", "os"),
    ],
)
def test_get_subtitle_language_reads_a_name(name: str, expected: str) -> None:
    assert get_subtitle_language(f"movie.{name}.srt") == Language.fromietf(expected)


@pytest.mark.parametrize(
    "path, language, flags",
    [
        ("movie.en.srt", "en", set()),
        ("movie.en.forced.srt", "en", {"forced"}),
        ("movie.en.sdh.srt", "en", {"sdh"}),
        ("movie.en.cc.srt", "en", {"cc"}),
        ("movie.en.commentary.srt", "en", {"commentary"}),
        ("movie.en.descriptive.srt", "en", {"descriptive"}),
        ("movie.en.alternate.srt", "en", {"alternate"}),
        ("movie.pt-BR.forced.srt", "pt-BR", {"forced"}),
        ("movie.eng.forced.sdh.srt", "en", {"forced", "sdh"}),
        # aliases
        ("movie.en.hi.srt", "en", {"sdh"}),
        ("movie.en.foreign.srt", "en", {"forced"}),
        # track number
        ("movie.en.track2.srt", "en", set()),
        ("movie.en.sdh.track7.srt", "en", {"sdh"}),
        ("movie.en.track12.srt", "en", set()),
        ("movie.en.trackx.srt", "und", set()),
        # `hi` is Hindi when no language comes before it
        ("movie.hi.srt", "hi", set()),
        ("movie.hi.sdh.srt", "hi", {"sdh"}),
        ("movie.hi.hi.srt", "hi", {"sdh"}),
        ("movie.forced.hi.srt", "hi", set()),
        # no language, so no flags
        ("movie.forced.srt", "und", set()),
        ("movie.DTS.sdh.srt", "und", set()),
        ("en.srt", "und", set()),
        ("forced.srt", "und", set()),
        ("forced.sdh.srt", "und", set()),
        ("folder.en/movie.srt", "und", set()),
        ("folder.en/forced.srt", "und", set()),
    ],
)
def test_language_and_flags_of_a_file_name(path: str, language: str, flags: set[str]) -> None:
    subtitle = Subtitle(path)

    assert subtitle.language == Language.fromietf(language)
    assert subtitle.flags == flags


@pytest.mark.parametrize(
    "content, expected",
    [
        (b"caf\xc3\xa9", "utf-8"),
        (b"\xef\xbb\xbfcafe", "utf-8-sig"),
        ("\ufeffcafe".encode("utf-16-le"), "utf-16"),
        ("\ufeffcafe".encode("utf-16-be"), "utf-16"),
        (b"caf\xe9\x85", "windows-1252"),
        (b"caf\xe9\x81", "latin-1"),
        # damaged utf-8
        (b"caf\xc3\xa9 caf\xc3\xa9 caf\xe9", "utf-8"),
    ],
)
def test_guess_encoding(tmp_path: Path, content: bytes, expected: str) -> None:
    path = tmp_path / "movie.en.srt"
    path.write_bytes(content)

    assert Subtitle(str(path)).guess_encoding() == expected


def test_save_to_another_file(tmp_path: Path) -> None:
    path, other = tmp_path / "movie.en.srt", tmp_path / "other.srt"
    content = b"1\n00:00:01,000 --> 00:00:02,000\nAnd if l refuse?\n\n"
    path.write_bytes(content)
    subtitle = Subtitle(str(path))

    assert subtitle.clean(Config().select_rules(tags={"ocr"}))
    subtitle.save(str(other))

    assert path.read_bytes() == content
    assert other.read_bytes() == content.replace(b"if l", b"if I")


def test_clean_raises_a_value_error_for_a_bad_entry(tmp_path: Path) -> None:
    path = tmp_path / "movie.en.srt"
    path.write_bytes(b"\n1\nbad\n\n")

    with pytest.raises(ValueError, match="line 2: .*'1', 'bad'"):
        Subtitle(str(path)).clean(Config().select_rules(tags={"ocr"}))
