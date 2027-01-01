FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app/services/user_service

COPY services/user_service/requirements.txt /tmp/user-requirements.txt
RUN pip install --no-cache-dir -r /tmp/user-requirements.txt

COPY services/__init__.py /app/services/__init__.py
COPY services/user_service /app/services/user_service

RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "services.user_service.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
