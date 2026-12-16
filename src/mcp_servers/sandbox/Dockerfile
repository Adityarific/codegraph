# The test sandbox image. Everything the tests need is installed here, at build time,
# because the container runs with no network.
# Build: docker build -t codegraph-sandbox:1 src/mcp_servers/sandbox
FROM python:3.12-slim

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt \
    && useradd --create-home --uid 1000 runner

USER runner
WORKDIR /tmp
