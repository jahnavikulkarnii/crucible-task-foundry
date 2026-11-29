# Environment of the shipped validation run

- Harbor CLI 0.25.0, Docker Engine 29.9.3, host Python 3.13.18, sandbox Python 3.12.3
- Date: 2026-11-29 (IST)
- Docker Hub was unreachable from the restricted build sandbox, so `python:3.12-slim` was a locally built
  stand-in: an Ubuntu 24.04 root filesystem with Python 3.12.3 (`standin-base.Dockerfile`). Its proxy/CA settings
  and `PIP_IGNORE_INSTALLED=1` (needed only because that rootfs ships Debian-managed Python packages) exist
  only in the stand-in. The task Dockerfiles are unmodified and pull the official image on any normal machine.
  Re-run `crucible matrix` to reproduce the matrix on stock images.
- Everything else (git fetch of the exact base commit, pinned pip installs, the Harbor trial lifecycle, the verifier)
  ran exactly as shipped.
- The pipeline itself was also run inside the root `Dockerfile` image: `docker run --rm -v out:/out crucible`
  regenerated all 5 tasks byte-identical to `tasks/`.
