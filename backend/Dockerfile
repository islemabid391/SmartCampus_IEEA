FROM python:3.12-slim
WORKDIR /app
# SA-44 : Tesseract (OCR des pages images) avec le français, l'arabe et l'anglais ;
# libfribidi0 et la police DejaVu servent à dessiner l'arabe dans les tests.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-fra tesseract-ocr-ara tesseract-ocr-eng \
        libfribidi0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --index-url https://pypi.org/simple -r requirements.txt
COPY . .
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]