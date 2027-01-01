FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY services/catalog_service/requirements.txt /tmp/catalog-requirements.txt
RUN pip install --no-cache-dir -r /tmp/catalog-requirements.txt

COPY services/__init__.py /app/services/__init__.py
COPY services/catalog_service /app/services/catalog_service

WORKDIR /app/services/catalog_service
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
