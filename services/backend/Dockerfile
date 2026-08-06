FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml ./
COPY transit_backend ./transit_backend
RUN pip install --no-cache-dir . \
    && mkdir -p /app/runtime \
    && chown 65532:65532 /app/runtime

USER 65532:65532
EXPOSE 8000
CMD ["uvicorn", "transit_backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
