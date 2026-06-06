# Streamable-HTTP MCP server for the Pepper & Carrot companion.
FROM python:3.12-slim

# uv for fast, lockfile-reproducible installs.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Install dependencies first (cached layer), then the package.
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --frozen --no-dev

ENV PCC_HOST=0.0.0.0 \
    PCC_PORT=8080
EXPOSE 8080

# Served at /mcp over Streamable HTTP.
CMD ["uv", "run", "pepper-carrot-mcp"]
