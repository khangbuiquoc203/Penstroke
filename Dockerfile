# One target per part. Each image holds only its own code and libraries, plus what it may share
# (see tests/import_rules.py). A part gets its start command when it is built.

FROM ghcr.io/astral-sh/uv:0.12.19@sha256:04d046b13e60d6bcec73cbc5e1cad25d680dea90c8573340950a0ac2d1aef424 AS uv

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS base
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN useradd --system --no-create-home --uid 10001 penstroke
# Nothing here needs these packages, and they have known problems without a fix. The package
# manager refuses to remove them, because a full Debian system needs them: first programs, then
# libraries that only those programs and unused parts of Python load. docs/decisions/0023-images.md
RUN dpkg --purge --force-all \
    perl-base util-linux bsdutils mount login login.defs passwd \
    libsqlite3-0 libblkid1 libmount1 libsmartcols1 liblastlog2-2 libuuid1
COPY LICENSE NOTICE ./

FROM base AS libraries
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./

FROM libraries AS front-door-libraries
RUN uv sync --locked --no-cache --no-install-project --no-default-groups --group front-door
FROM libraries AS agent-worker-libraries
RUN uv sync --locked --no-cache --no-install-project --no-default-groups --group agent-worker
FROM libraries AS tools-server-libraries
RUN uv sync --locked --no-cache --no-install-project --no-default-groups --group tools-server
FROM libraries AS action-service-libraries
RUN uv sync --locked --no-cache --no-install-project --no-default-groups --group action-service
FROM libraries AS ops-libraries
RUN uv sync --locked --no-cache --no-install-project --no-default-groups --group ops
FROM libraries AS test-sign-in-libraries
RUN uv sync --locked --no-cache --no-install-project --no-default-groups --group test-sign-in

# The embedding model, at a fixed version with checksums. Nothing is downloaded at run time.
FROM tools-server-libraries AS model
COPY src/penstroke/__init__.py src/penstroke/
COPY src/penstroke/embedding src/penstroke/embedding
RUN python -m penstroke.embedding.download /models

FROM base AS part
COPY src/penstroke/__init__.py src/penstroke/
COPY src/penstroke/core src/penstroke/core
USER penstroke

FROM part AS front-door
COPY --from=front-door-libraries /app/.venv .venv
COPY src/penstroke/front_door src/penstroke/front_door
COPY src/penstroke/look src/penstroke/look
CMD ["python", "-m", "penstroke.front_door.main"]

FROM part AS agent-worker
COPY --from=agent-worker-libraries /app/.venv .venv
COPY src/penstroke/model_gateway src/penstroke/model_gateway
COPY src/penstroke/agent_worker src/penstroke/agent_worker
CMD ["python", "-m", "penstroke.agent_worker.main"]

FROM part AS tools-server
COPY --from=tools-server-libraries /app/.venv .venv
COPY src/penstroke/embedding src/penstroke/embedding
COPY src/penstroke/tools_server src/penstroke/tools_server
COPY --from=model /models models
CMD ["python", "-m", "penstroke.tools_server.main"]

FROM part AS action-service
COPY --from=action-service-libraries /app/.venv .venv
COPY src/penstroke/action_service src/penstroke/action_service
CMD ["python", "-m", "penstroke.action_service.main"]

# The operator command, which also runs ingestion.
FROM part AS ops
USER root
RUN install --directory --owner penstroke --mode 0700 /keys/private /keys/public
USER penstroke
COPY --from=ops-libraries /app/.venv .venv
COPY src/penstroke/embedding src/penstroke/embedding
COPY src/penstroke/ingestion src/penstroke/ingestion
COPY src/penstroke/ops src/penstroke/ops
COPY --from=model /models models
COPY migrations migrations
COPY samples samples
COPY --chmod=0755 <<'EOF' /usr/local/bin/penstroke
#!/bin/sh
exec python -m penstroke.ops.main "$@"
EOF

FROM part AS test-sign-in
COPY --from=test-sign-in-libraries /app/.venv .venv
COPY src/penstroke/test_sign_in src/penstroke/test_sign_in
COPY src/penstroke/look src/penstroke/look
COPY samples/employees samples/employees
CMD ["python", "-m", "penstroke.test_sign_in.main"]
