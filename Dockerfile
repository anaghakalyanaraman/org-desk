# One image runs every part of Org Desk: the Slack bot, the sync worker and the API.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed

WORKDIR /app
COPY pyproject.toml README.md ./
COPY orgdesk ./orgdesk
COPY db ./db
# Editable install keeps db/schema.sql next to the code, where orgdesk looks for it.
RUN pip install -e .

COPY config ./config
COPY evals ./evals
COPY slack ./slack

# Download the embedding model into the image, so containers start without fetching it.
# Pass --build-arg PRELOAD_MODEL=0 to skip this when Hugging Face can't be reached.
ARG PRELOAD_MODEL=1
RUN if [ "$PRELOAD_MODEL" = "1" ]; then \
      python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"; \
    fi

RUN useradd --create-home orgdesk && mkdir -p /app/data /app/.cache && chown -R orgdesk /app
USER orgdesk

CMD ["python", "-m", "orgdesk.slack_bot"]
