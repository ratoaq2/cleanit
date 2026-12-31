import codecs
import logging
import os
import re
from collections.abc import Callable
from io import StringIO
from typing import Any

import babelfish
import chardet
import pysrt
from babelfish import Language, LanguageReverseConverter, LanguageReverseError, country_converters, language_converters
from pysrt import SubRipFile

from .rule import Change, Changes, Rules

logger = logging.getLogger(__name__)

if not hasattr(babelfish, "Region"):
    # babelfish before 0.7 has no regions. As in trakit, 419 is the script of es-419
    babelfish.SCRIPTS["419"] = "Latin America and the Caribbean"


# Release tags that also happen to be valid but obscure ISO 639-3 codes with no ISO 639-1
# equivalent. A subtitle filename ending in one of these almost always carries over a leftover
# release/media tag from the video file it was ripped from, not an actual language.
# See https://github.com/ratoaq2/pgsrip/issues/116 and cleanit/knowit's media codec lists at
# https://github.com/ratoaq2/knowit/blob/main/knowit/defaults.yml
NON_LANGUAGE_CODES = {
    "aac",  # AAC audio codec (vs Ari)
    "asp",  # MPEG-4 ASP video codec (vs Algerian Sign Language)
    "ass",  # Advanced SubStation Alpha subtitle format (vs Ipulo)
    "cbr",  # constant bit rate (vs Cashibo-Cacataibo)
    "dts",  # DTS audio codec (vs Toro So Dogon)
    "hra",  # DTS-HD HRA audio profile (vs Hrangkhol)
    "low",  # video profile level (vs Tampias Lobu)
    "pcm",  # PCM audio codec (vs Nigerian Pidgin)
    "pgs",  # Presentation Graphic Stream subtitle format (vs Pangseng)
    "png",  # image-based subtitle track (vs Pongu)
    "pro",  # audio profile / Professional (vs Old Provençal)
    "srt",  # SubRip subtitle format (vs Sauri)
    "sdh",  # Subtitles for Deaf and Hard of hearing (vs Southern Kurdish)
    "sdr",  # Standard Dynamic Range (vs Oraon Sadri)
}


# Common words that babelfish 0.7 reads as the name of a language, and babelfish 0.6 does not
NON_LANGUAGE_NAMES = {
    "iron",  # Ossetian
    "male",  # a language of Ethiopia
    "occidental",  # Interlingue
}


# Codes of OpenSubtitles that are not ISO 639 codes
OPENSUBTITLES_CODES: dict[str, tuple[str, str | None, str | None]] = {
    "pb": ("por", "BR", None),
    "pob": ("por", "BR", None),
    "scc": ("srp", None, None),
    "zht": ("zho", "TW", None),
}


# Flag words after the language in a file name, and the flag that each one gives. Keep these the same as in pgsrip,
# which permits only lowercase:
# https://github.com/ratoaq2/pgsrip/blob/main/pgsrip/track_flags.py
FLAGS = {
    "forced": "forced",
    "foreign": "forced",
    "sdh": "sdh",
    "hi": "sdh",
    "cc": "cc",
    "commentary": "commentary",
    "descriptive": "descriptive",
    "alternate": "alternate",
}

# pgsrip adds `.track<n>` to the name when two tracks get the same name
TRACK_NUMBER_RE = re.compile(r"^track\d+$")


# keep the bytes that the encoding cannot read, and write them back as they are
ERRORS = "surrogateescape"


def from_name(name: str) -> Language:
    """Return the language with this lowercase name. Accept an alternate name only if there is a two-letter code."""
    language: Language = Language.fromname(name)
    # babelfish 0.7 also finds alternate names. Some are common words, for example `Cuba` (Tsucuba)
    is_alternate = language.name.lower() != name
    # str() gives the three-letter code when the language has no two-letter code
    if is_alternate and str(language) == language.alpha3:
        raise ValueError(f"{name} is an alternate name of a language with no two-letter code")
    return language


class CleanitLanguageConverter(LanguageReverseConverter):  # type: ignore[misc,unused-ignore]
    @property
    def codes(self) -> set[str]:  # type: ignore[override,unused-ignore]
        codes: set[str] = (
            language_converters["alpha3b"].codes
            | language_converters["alpha2"].codes
            | language_converters["name"].codes
            | OPENSUBTITLES_CODES.keys()
            | country_converters["name"].codes  # type: ignore[attr-defined,unused-ignore]
        )
        return codes

    def convert(
        self, alpha3: str, country: str | None = None, script: str | None = None, region: str | None = None
    ) -> str:
        # `Language` of babelfish before 0.7 has no `region` parameter
        return str(Language(alpha3, country, script)) + (f"-{region}" if region else "")

    def reverse(self, name: str) -> tuple[str, str | None, str | None, str | None]:
        name = name.lower()
        if name in NON_LANGUAGE_CODES or name in NON_LANGUAGE_NAMES:
            return "und", None, None, None
        if name in OPENSUBTITLES_CODES:
            return *OPENSUBTITLES_CODES[name], None

        converters: list[Callable[[str], Any]] = [
            Language.fromietf,
            Language,
            Language.fromalpha3b,
            Language.fromalpha2,
            from_name,
        ]
        for conv in converters:
            try:
                reverse = conv(name)
                # babelfish before 0.7 has no `region`, and `getattr` is very slow there: it searches all converters
                return reverse.alpha3, reverse.country, reverse.script, vars(reverse).get("region")
            except (ValueError, LanguageReverseError):
                pass

        return "und", None, None, None


language_converters["cleanit"] = CleanitLanguageConverter()


def parse_file_name(path: str) -> tuple[Language, set[str]]:
    """Return the language and the flags of a `<name>.<language>[.<flag>]*[.track<n>].srt` file name."""
    # the first part is always the name
    parts = os.path.splitext(os.path.basename(path))[0].split(".")[1:]
    if parts and TRACK_NUMBER_RE.match(parts[-1]):
        parts.pop()

    flags: list[str] = []
    while parts and parts[-1] in FLAGS:
        flags.insert(0, parts.pop())

    # Language("und") is false
    if parts and (language := Language.fromcleanit(parts[-1])):
        return language, {FLAGS[flag] for flag in flags}

    # no language before the flags, so `hi` is Hindi
    if "hi" in flags:
        return Language("hin"), {FLAGS[flag] for flag in flags[flags.index("hi") + 1 :]}

    return Language("und"), set()


def get_subtitle_language(path: str) -> Language:
    return parse_file_name(path)[0]


class Subtitle:
    def __init__(self, path: str, encoding: str | None = None):
        self.path = path
        self.language, self.flags = parse_file_name(path)
        self.encoding = encoding
        self.subtitle: SubRipFile | None = None

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} [{self.path}]>"

    @property
    def content(self) -> str | None:
        if self.subtitle:
            writer = StringIO()
            self.subtitle.write_into(writer, eol="\n")
            writer.seek(0)
            return writer.read().strip()
        return None

    @property
    def name(self) -> str:
        return os.path.split(self.path)[1]

    def match(self, languages: set[Language]) -> bool:
        return not languages or self.language in languages

    def save(self, path: str | None = None, encoding: str | None = None) -> None:
        if self.subtitle is None:
            raise RuntimeError(f"Subtitle {self.name} has not been loaded yet, call clean() first")

        # encode before the file is opened: an encoding error must not truncate the file
        writer = StringIO()
        self.subtitle.write_into(writer)
        content = writer.getvalue().encode(encoding or self.encoding or "utf-8", ERRORS)
        with open(path or self.path, "wb") as f:
            f.write(content)

    def guess_encoding(self) -> str | None:
        with open(self.path, "rb") as f:
            content = f.read()

        # a byte order mark gives the encoding. These encodings also write the mark on save
        if content.startswith(codecs.BOM_UTF8):
            return "utf-8-sig"
        if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return "utf-16"

        # always try utf-8 first
        encodings = ["utf-8"]

        # add language-specific encodings
        if self.language.alpha3 == "zho":
            encodings.extend(["gb18030", "big5"])
        elif self.language.alpha3 == "jpn":
            encodings.append("shift-jis")
        elif self.language.alpha3 == "ara":
            encodings.append("windows-1256")
        elif self.language.alpha3 == "heb":
            encodings.append("windows-1255")
        elif self.language.alpha3 == "tur":
            encodings.extend(["iso-8859-9", "windows-1254"])
        elif self.language.alpha3 == "pol":
            # Eastern European Group 1
            encodings.extend(["windows-1250"])
        elif self.language.alpha3 == "bul":
            # Eastern European Group 2
            encodings.extend(["windows-1251"])
        else:
            # when most characters are correct, the file is utf-8 with some damaged bytes
            characters = [c for c in content.decode("utf-8", errors="replace") if c > "\x7f"]
            if characters.count("\ufffd") < len(characters) / 2:
                return "utf-8"

            # Western European. latin-1 can read the few bytes that windows-1252 does not have
            encodings.extend(["windows-1252", "latin-1"])

        # try to decode
        for encoding in encodings:
            try:
                content.decode(encoding)
            except UnicodeDecodeError:
                pass
            else:
                return encoding

        logger.warning("Could not guess encoding from language")

        # fallback on chardet
        detected_encoding = chardet.detect(content)["encoding"]
        logger.info(f"Chardet found encoding {detected_encoding}")

        return detected_encoding

    def _read(self) -> SubRipFile:
        subtitle = SubRipFile(path=self.path, encoding=self.encoding)
        try:
            # pysrt.open() leaves the file open after an error, and also ends a line at some other characters
            with open(self.path, encoding=self.encoding or "utf-8", errors=ERRORS, newline="") as f:
                # by default, pysrt skips the entries that it cannot read, and a save then loses them
                subtitle.read(f, error_handling=SubRipFile.ERROR_RAISE)
        except pysrt.Error as e:
            # pysrt gives the index (from 0) of the empty line after the entry, and the text of the entry. This is not
            # splitlines(), because it also ends a line at some other characters
            lines = list(StringIO(e.args[-1], newline=""))
            text = [line.strip() for line in lines[:2]]
            raise ValueError(f"Cannot read the entry at line {e.args[0] - len(lines) + 1}: {text}") from e
        return subtitle

    def clean(self, rules: Rules, clean_indexes: bool = True) -> bool:
        rules = Rules(rules=rules, tags=rules.tags, languages={self.language})
        self.encoding = self.encoding or self.guess_encoding()
        self.subtitle = self._read()
        track_changes = logger.isEnabledFor(logging.DEBUG)
        changes = Changes(self.subtitle) if track_changes else None

        modified = False
        for i, item in reversed(list(enumerate(self.subtitle))):
            change = Change(item) if track_changes else None
            text, changed = rules.apply(item.text, change=change)
            if changed:
                modified = True
                if not text:
                    del self.subtitle[i]
                else:
                    item.text = text
                if track_changes:
                    assert changes is not None
                    assert change is not None
                    changes.append(change)

        if modified:
            if track_changes:
                assert changes is not None
                max_chars = max(c.max_chars for c in changes)
                for c in changes:
                    c.max_chars = max_chars

                logger.debug(f"Changes for {changes}")
            if clean_indexes:
                self.subtitle.clean_indexes()

        return modified

    def finalize(self) -> None:
        self.subtitle = None
