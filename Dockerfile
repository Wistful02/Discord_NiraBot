FROM python:3.11-slim

WORKDIR /bot

ENV PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /bot/requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY . /bot

ENTRYPOINT ["python", "bot.py"]
