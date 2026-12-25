import os
import re
import time
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import ThreadPoolExecutor
from difflib import unified_diff
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
import yaml

from cleanit.config import Config
from cleanit.subtitle import ERRORS, Subtitle

root = Path(__file__).parent.parent
cache_path = root / ".cache" / "downloads"
in_ci = bool(os.environ.get("CI"))
downloads = yaml.safe_load((root / "tests" / "data" / "downloads.yaml").read_text(encoding="utf-8"))
# `minimal` keeps SDH, lyrics, and credits. The other rules must not damage them
TAGS = ("default", "minimal")


def is_outage(error: OSError) -> bool:
    """Tell if the server is busy or not available. Another HTTP error does not go away."""
    return not isinstance(error, HTTPError) or error.code == 429 or error.code >= 500


def fetch(url: str, byte_range: str | None) -> bytes:
    attempts = 4 if in_ci else 1
    # the servers refuse the default user agent of Python
    request = Request(url, headers={"User-Agent": "subtitle-regression-tests/1.0"})
    if byte_range:
        request.add_header("Range", f"bytes={byte_range}")
    for attempt in range(1, attempts + 1):
        try:
            with urlopen(request, timeout=30) as response:
                # without this check, a server that ignores the range sends the full archive
                if byte_range and response.status != 206:
                    raise HTTPError(url, response.status, "The server ignores the range", response.headers, None)
                return response.read()
        except (OSError, HTTPException) as e:
            # an interrupted response is an HTTPException
            error = e if isinstance(e, OSError) else OSError(repr(e))
            retry_after = e.headers.get("Retry-After", "") if isinstance(e, HTTPError) else ""
            wait = int(retry_after) if retry_after.isdigit() else 2**attempt
            if attempt == attempts or wait > 60 or not is_outage(error):
                raise error from None
            time.sleep(wait)
    raise AssertionError("unreachable")


def opus_to_srt(content: bytes) -> bytes:
    """Convert one compressed file of an OPUS archive to SubRip. OPUS has one sentence on each line."""
    entries: list[str] = []
    lines: list[str] = []
    start = ""
    for sentence in ET.fromstring(zlib.decompress(content, -zlib.MAX_WBITS)).iter("s"):
        lines.append(sentence.text or "")
        for mark in sentence.iter("time"):
            if mark.attrib["id"].endswith("S"):
                start = mark.attrib["value"]
                lines = []
            else:
                text = "\n".join(line.strip() for line in lines if line.strip())
                entries.append(f"{len(entries) + 1}\n{start} --> {mark.attrib['value']}\n{text}\n")
            lines.append(mark.tail or "")
    return "\n".join(entries).encode("utf-8")


def is_cached(name: str) -> bool:
    raw_path = cache_path / f"{name}.raw"
    return raw_path.exists() and sha256(raw_path.read_bytes()).hexdigest() == downloads[name]["sha256"]


def fetch_all(names: list[str], workers: int) -> dict[str, Exception]:
    """Save the files in the cache. Return the errors."""
    errors: dict[str, Exception] = {}
    outages: list[OSError] = []

    def fetch_one(name: str) -> None:
        # do not wait for each file when the server is not available
        if outages:
            errors[name] = outages[0]
            return
        try:
            content = fetch(downloads[name]["url"], downloads[name].get("range"))
        except OSError as e:
            errors[name] = e
            if is_outage(e):
                outages.append(e)
            return
        actual_hash = sha256(content).hexdigest()
        if actual_hash == downloads[name]["sha256"]:
            (cache_path / f"{name}.raw").write_bytes(content)
        else:
            errors[name] = ValueError(f"The download is different. Its sha256 is {actual_hash}")

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(fetch_one, names))
    return errors


@pytest.fixture(scope="module")
def fetch_errors(request: pytest.FixtureRequest) -> dict[str, Exception]:
    """Fetch the files that the selected tests need and that are not in the cache."""
    selected = {item.name for item in request.session.items}
    needed = [name for name in downloads if any(f"test_download[{name}-{tag}]" in selected for tag in TAGS)]
    missing = [name for name in needed if not is_cached(name)]
    opus = [name for name in missing if "range" in downloads[name]]
    # Wikimedia Commons refuses many requests at the same time
    others = [name for name in missing if "range" not in downloads[name]]
    cache_path.mkdir(parents=True, exist_ok=True)
    return fetch_all(opus, workers=8) | fetch_all(others, workers=1)


def to_subtitle(name: str) -> Path:
    content = (cache_path / f"{name}.raw").read_bytes()
    path = cache_path / name
    path.write_bytes(opus_to_srt(content) if "range" in downloads[name] else content)
    return path


def without_numbers(content: bytes) -> list[str]:
    """Leave out the entry numbers: one removed entry changes all the numbers after it."""
    text = content.decode("utf-8", "replace").replace("\r\n", "\n")
    return re.sub(r"(?m)^\d+\n(?=\d+:\d+:\d+)", "", text).splitlines()


def get_result(subtitle: Subtitle) -> tuple[bytes, str]:
    assert subtitle.content is not None
    result = subtitle.content.encode("utf-8", ERRORS)
    return result, sha256(result).hexdigest()


def correct(subtitle: Subtitle, known_bugs: dict[str, str]) -> None:
    """Change the result of cleanit to the correct result."""
    assert subtitle.subtitle is not None
    unused = set(known_bugs)
    for i, item in reversed(list(enumerate(subtitle.subtitle))):
        text = item.text
        for pattern, replacement in known_bugs.items():
            corrected = re.sub(pattern, replacement, text)
            if corrected != text:
                unused.discard(pattern)
            text = corrected
        if text:
            item.text = text
        else:
            del subtitle.subtitle[i]
    subtitle.subtitle.clean_indexes()
    assert not unused, f"These `known_bugs` are fixed. Remove them: {sorted(unused)}"


@pytest.mark.parametrize("tag", TAGS)
@pytest.mark.parametrize("name", downloads)
def test_download(name: str, tag: str, fetch_errors: dict[str, Exception]) -> None:
    # given
    if name in fetch_errors:
        error = fetch_errors[name]
        # CI must not pass without these tests
        if not in_ci and isinstance(error, OSError) and is_outage(error):
            pytest.skip(f"Cannot download {downloads[name]['url']}: {error}")
        # all files of an outage share one error: do not let its traceback grow
        raise error.with_traceback(None)
    case = downloads[name]
    path = to_subtitle(name)
    subtitle = Subtitle(str(path))
    rules = Config().select_rules(tags={tag}, languages={subtitle.language})

    # when
    if "error" in case:
        with pytest.raises(ValueError, match=case["error"]):
            subtitle.clean(rules)
        return
    subtitle.clean(rules)

    # then
    expected = case[tag]["expected"]
    known_bugs = case[tag].get("known_bugs", {})
    result, result_hash = get_result(subtitle)
    if known_bugs:
        assert result_hash != expected, "The result is correct now. Remove `actual` and `known_bugs`"

    field = "actual" if known_bugs else "expected"
    approved = path.with_suffix(f".{tag}.approved")
    if result_hash != case[tag][field]:
        # show the difference from the last approved result, or from the download when there is none
        before = approved if approved.exists() else path
        diff = unified_diff(
            without_numbers(before.read_bytes()), without_numbers(result), before.name, "result", n=2, lineterm=""
        )
        message = f"The result changed. If the change is good, set `{field}: {result_hash}` for `{tag}`"
        pytest.fail("\n".join([message, *diff]), pytrace=False)
    approved.write_bytes(result)

    if known_bugs:
        correct(subtitle, known_bugs)
        assert get_result(subtitle)[1] == expected, "`known_bugs` does not give the correct result"
        pytest.xfail(f"{len(known_bugs)} known bugs")
