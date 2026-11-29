# Standardized runner for the Crucible pipeline itself.
#   docker build -t crucible .
#   docker run --rm -v "$PWD/out:/out" crucible                       # replay: regenerate the 5 tasks
#   docker run --rm -e ANTHROPIC_API_KEY -v "$PWD/out:/out" crucible \
#       generate --llm record --out /out --cassettes /out/cassettes   # live model
# The Harbor matrix needs the host's Docker daemon: run `crucible matrix` on the host.
FROM python:3.12-slim

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
     && rm -rf /var/lib/apt/lists/*)

ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CRUCIBLE_PYTHON=python3.12

WORKDIR /crucible
COPY pyproject.toml README.md LICENSE ./
COPY crucible ./crucible
COPY profiles ./profiles
COPY cassettes ./cassettes
COPY selftests ./selftests
RUN python -m pip install -e . pytest

ENTRYPOINT ["crucible"]
CMD ["generate", "--llm", "replay", "--out", "/out", "--cache", "/tmp/crucible_cache"]
