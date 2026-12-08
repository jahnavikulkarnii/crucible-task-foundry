# Live verifier demo for Crucible. Build context: repository root.
#   docker build -f demo/Dockerfile -t crucible-demo . && docker run -p 7860:7860 crucible-demo
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates less && rm -rf /var/lib/apt/lists/*
# pallets/click at the exact base commit, with the same pinned test stack as the task images
RUN git init -q /work/click && cd /work/click \
 && git remote add origin https://github.com/pallets/click.git \
 && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
 && git checkout -q --detach FETCH_HEAD && git remote remove origin
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir pytest==9.2.0 pluggy==1.7.0 \
    iniconfig==2.3.1 packaging==26.4 Pygments==2.21.0 && /opt/venv/bin/pip install --no-cache-dir -e /work/click
RUN pip install --no-cache-dir "fastapi==0.115.*" "uvicorn==0.32.*"
RUN git config --system user.email demo@crucible.local && git config --system user.name crucible-demo \
 && git config --system --add safe.directory '*'
# Tasks, verifiers and evidence come from the public repo (the root .dockerignore
# excludes tasks/ and validation/ from the build context).
ARG CRUCIBLE_REF=main
RUN git clone -q --depth 1 --branch "$CRUCIBLE_REF" https://github.com/jahnavikulkarnii/crucible-task-foundry /opt/crucible
COPY demo/app.py demo/index.html /opt/crucible/demo/
ENV CRUCIBLE_REPO=/opt/crucible
WORKDIR /opt/crucible/demo
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-7860}"]
