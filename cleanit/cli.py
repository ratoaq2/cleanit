import logging
import os
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timedelta
from functools import partial

import click
import jsonschema
import yaml
from babelfish import Error as BabelfishError
from babelfish import Language

from cleanit.config import Config
from cleanit.rule import Rules
from cleanit.subtitle import Subtitle

logger = logging.getLogger("cleanit")

# a new process takes some time to start, so it needs a few files to be faster
MIN_FILES_PER_PROCESS = 5
MAX_PROCESSES = 8


class LanguageParamType(click.ParamType[Language, str]):
    name = "language"

    def convert(self, value: str, param: click.Parameter | None, ctx: click.Context | None) -> Language:
        try:
            return Language.fromietf(value)
        except (BabelfishError, ValueError):
            self.fail(f"{click.style(f'{value}', bold=True)} is not a valid language")


class AgeParamType(click.ParamType[timedelta, str]):
    name = "age"

    def convert(self, value: str, param: click.Parameter | None, ctx: click.Context | None) -> timedelta:
        match = re.match(r"^(?:(?P<weeks>\d+?)w)?(?:(?P<days>\d+?)d)?(?:(?P<hours>\d+?)h)?$", value)
        if not match:
            self.fail(f"{value} is not a valid age")

        return timedelta(**{k: int(v) for k, v in match.groupdict("0").items()})


LANGUAGE = LanguageParamType()
AGE = AgeParamType()


@click.command()
@click.version_option()
@click.option("-c", "--config", type=click.Path(exists=True, dir_okay=False), help="YAML config file to be used")
@click.option(
    "-l",
    "--language",
    type=LANGUAGE,
    multiple=True,
    help="Language as IETF code, e.g. en, pt-BR (can be used multiple times). With '-', the language of the input.",
)
@click.option(
    "-t",
    "--tag",
    required=True,
    multiple=True,
    help="Rule tags to be used, e.g. ocr, tidy, no-sdh, no-style, no-lyrics, no-spam (can be used multiple times). ",
)
@click.option("-a", "--age", type=AGE, help="Filter out subtitles older than AGE, e.g. 12h, 1w2d.")
@click.option("-e", "--encoding", help="Save subtitles using the following encoding.")
@click.option(
    "-f", "--force", is_flag=True, default=False, help="Force saving the subtitle even if there was no change."
)
@click.option(
    "--test", is_flag=True, help="Do not make any change, only report. Useful to be used together with --debug"
)
@click.option("--debug", is_flag=True, help="Print useful information for debugging and for reporting bugs.")
@click.option("-v", "--verbose", count=True, help="Display debug messages")
@click.argument("path", type=click.Path(), required=True, nargs=-1)
def cleanit(
    config: str | None,
    language: tuple[Language, ...],
    tag: tuple[str, ...],
    age: timedelta | None,
    encoding: str | None,
    force: bool,
    test: bool,
    debug: bool,
    verbose: int,
    path: tuple[str, ...],
) -> None:
    """Clean the .srt files in each PATH. Use '-' to read from stdin and write to stdout."""
    if debug:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(logging.BASIC_FORMAT))
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)

    languages = set(language)
    rules = load_rules(config, set(tag), languages)

    if "-" in path:
        if len(path) > 1 or len(languages) > 1:
            raise click.UsageError("'-' accepts only one language and no other path")
        clean_stdin(rules, languages, encoding, test)
        return

    missing_paths = [p for p in path if not os.path.exists(p)]
    for p in missing_paths:
        click.echo(f"Path not found: {p}", err=True)

    collected_subtitles: list[Subtitle] = []
    filtered_out_paths: list[str] = []
    hide_progress = debug or verbose > 1

    with click.progressbar(
        path, label="Collecting subtitles", item_show_func=lambda item: item or "", hidden=hide_progress
    ) as path_bar:
        for p in path_bar:
            scan(p, languages, collected_subtitles, filtered_out_paths, age)

    # two processes must not write to the same file
    collected_subtitles = list({os.path.realpath(s.path): s for s in collected_subtitles}.values())

    if verbose > 2:
        for p in filtered_out_paths:
            click.echo(f"{click.style(p, fg='yellow', bold=True)} filtered out")

    # report collected subtitles
    click.echo(
        f"{click.style(str(len(collected_subtitles)), bold=True, fg='green')} "
        f"subtitle{'s' if len(collected_subtitles) > 1 else ''} collected / "
        f"{click.style(str(len(filtered_out_paths)), bold=True, fg='yellow')} "
        f"subtitle{'s' if len(filtered_out_paths) > 1 else ''} filtered out / "
        f"{click.style(str(len(missing_paths)), bold=True, fg='red')} "
        f"path{'s' if len(missing_paths) > 1 else ''} ignored"
    )

    clean = partial(clean_subtitle, rules=rules, encoding=encoding, force=force, test=test)
    processes = min(os.cpu_count() or 1, MAX_PROCESSES, len(collected_subtitles) // MIN_FILES_PER_PROCESS)
    # the debug log needs one process: it shows the changes of one file after the other
    pool = ProcessPoolExecutor(processes) if processes > 1 and not debug else None

    with (
        pool or nullcontext(),
        click.progressbar(
            collected_subtitles,
            label="Cleaning subtitles",
            item_show_func=lambda s: click.style(s and s.name or "", bold=True),
            hidden=hide_progress or not collected_subtitles,
        ) as subtitle_bar,
    ):
        cleaned = pool.map(clean, collected_subtitles) if pool else map(clean, collected_subtitles)
        results = [result for _, result in zip(subtitle_bar, cleaned, strict=True)]

    if results:
        report(results, test)

    if missing_paths or None in results:
        sys.exit(1)


def load_rules(config: str | None, tags: set[str], languages: set[Language]) -> Rules:
    try:
        cfg = Config.from_path(config)
    except (jsonschema.ValidationError, yaml.YAMLError, re.error, BabelfishError, OSError, TypeError, ValueError) as e:
        # Config adds a note with the file or the rule
        place = " ".join(getattr(e, "__notes__", []))
        reason = f"{e.message} ({e.json_path})" if isinstance(e, jsonschema.ValidationError) else str(e)
        raise click.UsageError(f"Invalid configuration {place}: {reason}") from e

    known_tags = {"all"}.union(*(rule.tags for rule in cfg.rules))
    if unknown_tags := tags - known_tags:
        raise click.UsageError(
            f"Unknown tag: {', '.join(sorted(unknown_tags))}. Available tags: {', '.join(sorted(known_tags))}"
        )

    rules = cfg.select_rules(tags=tags, languages=languages)
    if not rules:
        raise click.UsageError(f"No rules defined for {', '.join(sorted(tags) + [str(lang) for lang in languages])}")
    return rules


def report(results: list[bool | None], test: bool, err: bool = False) -> None:
    def count(result: bool | None, color: str) -> str:
        total = results.count(result)
        return f"{click.style(str(total), bold=True, fg=color)} subtitle{'s' if total > 1 else ''}"

    message = f"{count(True, 'green')} {'would change' if test else 'saved'} / {count(False, 'yellow')} unchanged"
    if None in results:
        message += f" / {count(None, 'red')} failed"
    click.echo(message, err=err)


def clean_stdin(rules: Rules, languages: set[Language], encoding: str | None, test: bool) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "stdin.srt")
        with open(path, "wb") as f:
            f.write(sys.stdin.buffer.read())

        sub = Subtitle(path)
        if languages:
            (sub.language,) = languages

        # without a save, stdout gets the input bytes as they are
        result = clean_subtitle(sub, rules, encoding, force=encoding is not None, test=test)
        if test:
            report([result], test, err=True)
        elif result is not None:
            with open(path, "rb") as f:
                sys.stdout.buffer.write(f.read())

    if result is None:
        sys.exit(1)


def clean_subtitle(sub: Subtitle, rules: Rules, encoding: str | None, force: bool, test: bool) -> bool | None:
    """Return True for a saved file (or a file to change, with test), False for no change, None for an error."""
    try:
        modified = sub.clean(rules)
        if test or not (modified or force):
            return modified

        sub.save(encoding=encoding)
        return True
    except Exception as e:
        logger.warning(
            f"Error while trying to clean {sub.name}: <{type(e).__name__}> [{e}]",
            exc_info=logger.isEnabledFor(logging.DEBUG),
        )
        return None
    finally:
        # to free up memory
        sub.finalize()


def scan(
    path: str,
    languages: set[Language],
    collected: list[Subtitle],
    filtered_out: list[str],
    age: timedelta | None,
) -> None:
    if os.path.isfile(path):
        if path.lower().endswith(".srt"):
            subtitle = Subtitle(path)
            if subtitle.match(languages) and (
                not age or age > datetime.utcnow() - datetime.utcfromtimestamp(os.path.getmtime(path))
            ):
                collected.append(subtitle)
            else:
                filtered_out.append(path)

    elif os.path.isdir(path):
        for dir_path, _dir_names, file_names in os.walk(path):
            for filename in file_names:
                file_path = os.path.join(dir_path, filename)
                scan(file_path, languages, collected, filtered_out, age)
