FROM python:3.11-slim

# System deps: Tesseract, Ghostscript, OpenCV, libmagic
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-fra \
    tesseract-ocr-eng \
    ghostscript \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxrender1 \
    libxext6 \
    libmagic1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps before copying source (layer cache optimisation)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source — .dockerignore excludes .env, __pycache__, uploads, etc.
COPY . .

# Create a non-root user and hand over ownership
RUN useradd --no-create-home --shell /bin/false extractor_pdf \
    && mkdir -p uploads data \
    && chown -R extractor_pdf:extractor_pdf /app

USER extractor_pdf

EXPOSE 5000

ENV FLASK_ENV=production
ENV FLASK_DEBUG=false
ENV TESSERACT_CMD=/usr/bin/tesseract

# Production server: gunicorn with 2 workers
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", \
     "--timeout", "120", "--access-logfile", "-", "--error-logfile", "-", \
     "run:app"]
