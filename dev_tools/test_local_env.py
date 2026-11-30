# SPDX-License-Identifier: Apache-2.0
"""Private configuration must never overwrite operator data or expose secrets."""

import stat

from dotenv import dotenv_values
import pytest

from dev_tools.local_env import create_env
from dev_tools.local_check import Checks


def test_generated_credentials_are_private_unique_and_do_not_overwrite(
    tmp_path,
) -> None:
    path = tmp_path / ".env.ollama.local"
    create_env(path, chat_model="qwen3.5:2b", embed_model="nomic-embed-text:latest")
    before = path.read_bytes()
    values = dotenv_values(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    passwords = [
        values[name]
        for name in (
            "POSTGRES_PASSWORD",
            "MYSQL_ROOT_PASSWORD",
            "ONTOLOGY_SOURCE_PASSWORD",
            "AUTO_ONTOLOGY_ADMIN_PASSWORD",
            "AUTH_SECRET",
        )
    ]
    assert len(set(passwords)) == 5
    assert all(len(value) >= 32 for value in passwords)
    with pytest.raises(FileExistsError):
        create_env(path, chat_model="qwen3.5:2b", embed_model="nomic-embed-text:latest")
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "model", ["bad\nAUTH_SECRET=oops", "bad#comment", "name:cloud", ""]
)
def test_rejects_cloud_tags_and_dotenv_injection(tmp_path, model) -> None:
    path = tmp_path / ".env.ollama.local"
    with pytest.raises(ValueError):
        create_env(path, chat_model=model, embed_model="nomic-embed-text:latest")
    assert not path.exists()


def test_validation_receipt_does_not_expose_exception_secrets(capsys) -> None:
    checks = Checks()

    def fail():
        raise RuntimeError("password=secret-value")

    checks.run("failed_probe", fail)
    assert checks.results[0]["status"] == "failed"
    assert "secret-value" not in capsys.readouterr().out
    assert "secret-value" not in str(checks.results)
