.PHONY: install install-dev run mcp test smoke clean

install:
	python -m pip install -r requirements.txt

install-dev:
	python -m pip install -r requirements-dev.txt

run:
	python run.py

mcp:
	python -m app.mcp_server

test:
	python -m pytest -q

smoke:
	python scripts/smoke_test.py

clean:
	python scripts/reset_demo_db.py
