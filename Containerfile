# SPDX-License-Identifier: CC0-1.0

# ssab container: Python (uv-managed) + Go (builds tools/sigmatch)
FROM golang:1.25 AS gobuild
WORKDIR /src/tools/sigmatch
COPY tools/sigmatch/go.mod tools/sigmatch/go.sum ./
RUN go mod download
COPY tools/sigmatch/*.go ./
RUN CGO_ENABLED=1 go build -o /out/sigmatch .

FROM python:3.15-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
RUN curl -fsSL https://github.com/casey/just/releases/download/1.59.0/just-1.59.0-x86_64-unknown-linux-musl.tar.gz | tar -xz -C /usr/local/bin just
RUN apt-get update && apt-get install -y --no-install-recommends curl ffmpeg git git-lfs && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --no-dev
COPY --from=gobuild /out/sigmatch tools/sigmatch/sigmatch
ENV PYWIKIBOT_DIR=/app
CMD ["sleep", "infinity"]
