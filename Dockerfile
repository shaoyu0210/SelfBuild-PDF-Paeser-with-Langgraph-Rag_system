FROM python:3.11-slim

WORKDIR /app

# System deps for OCR (Tesseract w/ Traditional Chinese) and pdf2image (poppler)
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-chi-tra \
        poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# Install Python deps from pyproject.toml
COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app
ENV PORT=8000
EXPOSE 8000

# Cloud Run sets $PORT at runtime; default to 8000 locally
CMD exec python -m uvicorn app.api.server:app --host 0.0.0.0 --port ${PORT:-8000}
