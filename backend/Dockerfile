
FROM python:3.12-slim

WORKDIR /app

# OCR : français, arabe et anglais.
# RAQM : rendu correct des textes arabes dans Pillow.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-fra \
        tesseract-ocr-ara \
        tesseract-ocr-eng \
        fonts-dejavu-core \
        libfribidi0 \
        libharfbuzz0b \
        libfreetype6 \
        build-essential \
        libfreetype6-dev \
        libharfbuzz-dev \
        libfribidi-dev \
        libraqm-dev \
        libjpeg62-turbo-dev \
        zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Activer le support RAQM lors de la compilation de Pillow.
ENV PILLOW_ENABLE_RAQM=1

COPY requirements.txt .

# Compiler Pillow depuis les sources avec RAQM.
RUN python -m pip install --no-cache-dir --no-binary=Pillow -r requirements.txt

# Vérifier que Pillow dispose bien du support RAQM.
RUN python -c "from PIL import features; assert features.check('raqm'), 'Pillow a été compilé sans RAQM'; print('RAQM disponible:', features.check('raqm'))"

COPY . .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

