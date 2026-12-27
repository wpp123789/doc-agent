FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --compile -r requirements.txt

RUN useradd --system app
COPY --chown=app . .

# Makes the app refuse to start without its secrets, see settings.py.
ENV APP_ENV=production

USER app

# One process: the limit on simultaneous questions and the chat sessions are in its memory.
CMD ["sh", "-c", "exec uvicorn agent:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
