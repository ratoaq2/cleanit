from pathlib import Path

import pytest
import yaml

from cleanit import config, utils
from cleanit.config import Config


def test_from_path_reads_rule_files_in_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "cleanit-custom.yml").write_text("rules:\n  my-rule[custom]:\n    tags: ocr\n    patterns: x\n")
    monkeypatch.chdir(tmp_path.parent)

    cfg = Config.from_path(str(tmp_path))

    assert "my-rule[custom]" in {r.name for r in cfg.rules}


def test_invalid_file_in_the_configuration_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "cleanit-custom.yml"
    path.write_text("rules: [")
    monkeypatch.setattr(config, "get_default_config_files", lambda: [str(path)])
    # do not use, or change, the cached configuration of the other tests
    monkeypatch.setattr(config, "load_default_config", config.load_default_config.__wrapped__)

    with pytest.raises(yaml.YAMLError) as e:
        Config()

    assert e.value.__notes__ == [f"in {path}"]


def test_python_yaml_loader_gives_the_same_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = config.load_default_resources()
    # the fallback for a PyYAML without the C loader
    monkeypatch.setattr(utils, "YAML_LOADER", yaml.SafeLoader)

    assert config.load_default_resources() == expected
