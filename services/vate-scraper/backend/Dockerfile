FROM python:3.11-slim

# Create non-root user
RUN useradd -m -u 1000 vateuser

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy root requirements and packages
COPY services/vate-scraper/backend/requirements.txt ./requirements.txt
COPY packages/shared-python-models /packages/shared-python-models

RUN pip install --no-cache-dir -r requirements.txt

# Install Playwright browsers
ENV PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=1200000
RUN playwright install chromium --with-deps

# Copy application code
COPY services/vate-scraper/backend .

# Change ownership to non-root user
RUN chown -R vateuser:vateuser /app

# Switch to non-root user
USER vateuser

# Default command
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
