FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY brain ./brain
COPY business ./business
ENV BRAIN_DB=/data/brain.db
EXPOSE 8100
CMD ["uv", "run", "--no-dev", "--frozen", "uvicorn", "brain.api:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8100"]
