FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY services/payment_service/requirements.txt /app/payment-requirements.txt
RUN pip install --no-cache-dir -r /app/payment-requirements.txt

COPY services/__init__.py /app/services/__init__.py
COPY services/common /app/services/common
COPY services/payment_service /app/services/payment_service

RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "services.payment_service.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
