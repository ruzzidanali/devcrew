# Locked-down test runner for DevCrew. The runtime restrictions (no network, read-only filesystem,
# dropped capabilities, resource limits) are applied by core/sandbox.py when the container starts.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt /tmp/requirements.txt
RUN pip install pytest && pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sandbox
USER 10001
WORKDIR /work
