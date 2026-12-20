FROM python:3.12-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
  && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY goalos ./goalos
COPY apps ./apps
COPY tests ./tests
COPY infra ./infra

RUN pip install --no-cache-dir -e ".[dev]"

ENV GOALOS_API_HOST=0.0.0.0
EXPOSE 8000

CMD ["python", "-m", "goalos.services.api.main"]
