"""WP-A8: the dev container must build for everyone, today and next year."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[3]
CONFIG = ROOT / ".devcontainer" / "devcontainer.json"
FLOATING = {"ubuntu", "debian", "latest", "alpine"}


def _config() -> dict[str, object]:
    return json.loads(CONFIG.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def test_the_base_image_is_pinned_to_a_release_not_a_floating_tag() -> None:
    """A floating ``ubuntu`` tag moved to a release the Docker-in-Docker feature rejects."""
    image = str(_config()["image"])
    tag = image.rsplit(":", 1)[-1]
    assert tag not in FLOATING, f"{image} floats; pin a release such as ubuntu-24.04"
    assert re.search(r"\d", tag), f"{image} has no version in its tag"


def test_the_container_installs_the_pinned_toolchain() -> None:
    config = _config()
    command = str(config["postCreateCommand"])
    nvmrc = (ROOT / ".nvmrc").read_text(encoding="utf-8").strip()
    features = config["features"]
    assert isinstance(features, dict)
    assert any(key.endswith(f"node:1") for key in features)
    assert nvmrc.split(".")[0] in json.dumps(
        features["ghcr.io/devcontainers/features/node:1"]
    )
    assert "uv python install 3.13" in command and "just setup" in command


def test_the_forwarded_ports_match_the_compose_file_and_dev_servers() -> None:
    ports = set(_config()["forwardPorts"])  # type: ignore[call-overload]
    assert ports == {5173, 8000, 5433}


def test_git_trusts_the_workspace_before_any_step_that_uses_it() -> None:
    """A Windows bind mount is owned by root, so git refuses it ("dubious ownership") without this."""
    command = str(_config()["postCreateCommand"])
    trust = "git config --global --add safe.directory ${containerWorkspaceFolder}"
    assert trust in command
    assert command.index(trust) < command.index("just setup")
