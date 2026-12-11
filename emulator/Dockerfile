FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY emulator.py config.example.yaml ./

RUN useradd --system --no-create-home emulator
USER emulator

ENV CONFIG_FILE=/app/config.example.yaml
ENTRYPOINT ["python", "emulator.py"]
