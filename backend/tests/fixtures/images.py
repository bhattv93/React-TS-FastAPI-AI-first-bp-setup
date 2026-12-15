"""Read container image pins from ``docker-compose.yml``, the single source of truth.

Dependabot edits the compose file, so anything that needs the Postgres or Flyway image (the
Testcontainers fixture, CI) takes it from there instead of repeating the digest.
"""

import re
from pathlib import Path

COMPOSE_FILE = Path(__file__).parents[3] / "docker-compose.yml"
_SERVICE = re.compile(r"^ {2}(?P<name>[\w-]+):[ \t]*$")
_IMAGE = re.compile(r"^ {4}image:[ \t]*(?P<ref>[^\s#]+)")


def compose_image(service: str) -> str:
    """Return the ``image`` reference (tag and digest) of a compose service.

    Parameters
    ----------
    service : str
        The service name under ``services:``, for example ``"db"``.

    Returns
    -------
    str
        The image reference exactly as written in the compose file.

    Raises
    ------
    KeyError
        If the service does not exist or has no ``image`` key.
    """
    current = ""
    for line in COMPOSE_FILE.read_text(encoding="utf-8").splitlines():
        if match := _SERVICE.match(line):
            current = match["name"]
        elif current == service and (image := _IMAGE.match(line)):
            return image["ref"]
    raise KeyError(service)
