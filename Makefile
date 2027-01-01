.PHONY: compose-config up down logs test lint auth-migrate auth-seed auth-test catalog-migrate catalog-seed catalog-test search-test user-migrate user-test user-seed payment-migrate payment-test payment-seed booking-migrate booking-seed booking-test

PYTHON ?= python3

compose-config:
	docker compose config --quiet

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs --follow

test:
	$(PYTHON) -m pytest

lint:
	ruff check services


auth-migrate:
	$(PYTHON) -m alembic -c services/auth_service/alembic.ini upgrade head

auth-seed:
	$(PYTHON) -m services.auth_service.scripts.seed_demo_users

auth-test:
	$(PYTHON) -m pytest services/auth_service/app/tests

catalog-migrate:
	$(PYTHON) -m alembic -c services/catalog_service/alembic.ini upgrade head

catalog-seed:
	cd services/catalog_service && $(PYTHON) -m app.db.seed

catalog-test:
	$(PYTHON) -m pytest services/catalog_service/app/tests

search-test:
	$(PYTHON) -m pytest services/search_service/app/tests

user-migrate:
	$(PYTHON) -m alembic -c services/user_service/alembic.ini upgrade head

user-test:
	$(PYTHON) -m pytest services/user_service/app/tests

user-seed:
	cd services/user_service && $(PYTHON) -m app.db.seed

payment-migrate:
	$(PYTHON) -m alembic -c services/payment_service/alembic.ini upgrade head

payment-test:
	$(PYTHON) -m pytest services/payment_service/app/tests

payment-seed:
	cd services/payment_service && $(PYTHON) -m app.db.seed

booking-migrate:
	$(PYTHON) -m alembic -c services/booking_service/alembic.ini upgrade head

booking-seed:
	cd services/booking_service && $(PYTHON) -m app.db.seed

booking-test:
	$(PYTHON) -m pytest services/booking_service/app/tests services/catalog_service/app/tests
