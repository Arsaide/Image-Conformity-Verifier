FROM python:3.12-slim

# Runtime libs needed by Pillow (most wheels are pre-built, but keep these for safety)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libjpeg62-turbo \
        libpng16-16 \
        libwebp7 \
        libtiff6 \
        zlib1g \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app ./app

# Ensure data dirs exist
RUN mkdir -p /app/data/references /app/data/queries

ENV DATA_DIR=/app/data \
    DATABASE_URL=sqlite:////app/data/verifier.db \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
