"""Loading the gate keywords file."""

import pytest

from onboarding.infrastructure.gate_config import load_keywords


def test_keywords_file_must_not_be_empty(tmp_path):
    (tmp_path / "gate.yaml").write_text("keywords: []\n")
    with pytest.raises(ValueError):
        load_keywords(tmp_path / "gate.yaml")
