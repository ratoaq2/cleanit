import re

import pytest

from cleanit.config import Config, Rule


def generate_params():
    config = Config()
    params = []
    for rule in config.rules:
        for text, expected in rule.examples.items():
            params.append((rule, text, expected))

    return params


@pytest.mark.parametrize("rule,text,expected", generate_params())
def test_default_rule(rule: Rule, text: str, expected: str | None):
    # given
    # when
    actual = rule.apply(text)[0]
    # then
    assert actual == expected


@pytest.mark.parametrize("rule", Config().rules, ids=str)
def test_replacement_groups(rule: Rule) -> None:
    """Each pattern has the groups of the replacement. Without them, the pattern stops cleanit with an error."""
    groups = set(re.findall(r"\\g<(\w+)>", rule.replacement or ""))
    for regex in rule.regexes:
        assert groups <= set(regex.groupindex), regex.pattern
