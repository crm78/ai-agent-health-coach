FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install runtime dependencies first for better build cache reuse
COPY requirements.txt /app/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/requirements.txt

# Copy project files
COPY . /app

# Default API port
EXPOSE 8000

# Keep stdin open and run the FastAPI entrypoint
CMD ["python", "-m", "app.main"]
