.PHONY: sync generate warehouse analyze forecast optimize simulate olap export-powerbi run-all test lint dashboard

sync:
	uv sync --all-extras

generate:
	uv run healthcare-lab generate-data --profile quick

warehouse:
	uv run healthcare-lab build-warehouse

analyze:
	uv run healthcare-lab analyze

forecast:
	uv run healthcare-lab forecast

optimize:
	uv run healthcare-lab optimize

simulate:
	uv run healthcare-lab simulate

olap:
	uv run healthcare-lab olap

export-powerbi:
	uv run healthcare-lab export-powerbi

run-all:
	uv run healthcare-lab run-all --profile full

test:
	uv run pytest

lint:
	uv run ruff check .

dashboard:
	uv run streamlit run dashboard/app.py
