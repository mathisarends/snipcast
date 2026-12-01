FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.9.2 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY snipcast/ snipcast/
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.13-slim
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
RUN install -d -o 1000 -g 1000 /data
ENV SNIPCAST_DATA_DIR=/data
USER 1000:1000
EXPOSE 8765
ENTRYPOINT ["/app/.venv/bin/snipcast"]
CMD ["serve", "--host", "0.0.0.0"]
