FROM python:3.12-slim

ARG INSTALL_PLANFORMER=1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CUBICASA_AUTO_DOWNLOAD=1 \
    PORT=7860

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    if [ "$INSTALL_PLANFORMER" = "1" ]; then \
      pip install --no-cache-dir torch torchvision scipy safetensors huggingface_hub transformers; \
    fi

COPY backend ./backend
COPY frontend ./frontend

WORKDIR /app/backend

EXPOSE 7860

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-7860} --workers 1"]
