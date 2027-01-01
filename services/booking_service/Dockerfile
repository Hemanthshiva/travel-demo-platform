FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY services/booking_service/requirements.txt /app/booking-requirements.txt
RUN pip install --no-cache-dir -r /app/booking-requirements.txt

COPY services/__init__.py /app/services/__init__.py
COPY services/common /app/services/common
COPY services/booking_service /app/services/booking_service

RUN useradd --create-home --uid 10001 appuser
USER appuser
WORKDIR /app/services/booking_service

EXPOSE 8000
CMD ["uvicorn", "services.booking_service.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
