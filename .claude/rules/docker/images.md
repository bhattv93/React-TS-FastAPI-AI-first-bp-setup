---
paths:
  - "backend/Dockerfile"
  - "docker-compose*.yml"
  - ".devcontainer/**"
---

# Docker and containers

- Pin every image by tag and digest (`name:tag@sha256:...`), and pin one image in exactly one place.
  Postgres and Flyway are pinned only in `docker-compose.yml`; CI reads them from there.
  `test_image_pins.py` fails on a floating tag or a second pin.
- The dev container base image is pinned by a version tag (`ubuntu-24.04`), never `latest` or a bare OS name.
- Dockerfile: multi-stage, run as the non-root `app` user, keep the `HEALTHCHECK`, install from the lockfile
  (`uv sync --locked`). The `lambda` target is the `runtime` stage plus one layer.
- Dependabot proposes digest bumps; do not edit a digest by hand unless you verified the new image.
- Compose holds local credentials only (`app`/`app`). Real secrets come from the environment, never a file.
