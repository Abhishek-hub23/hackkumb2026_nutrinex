# NutriNex. Everything a judge or a teammate needs, one command each.
PY ?= python
UVICORN ?= $(shell [ -x .venv/bin/uvicorn ] && echo .venv/bin/uvicorn || echo uvicorn)

.PHONY: help install serve dev eval gate1 gate2 gate3 ablation stage test reference clean

help:
	@echo "make install    install dependencies"
	@echo "make serve      run the API on http://localhost:8000 (docs at /docs)"
	@echo "make dev        run the API and the React frontend together (http://localhost:5173)"
	@echo "make eval       THE reproducibility command: runs all gates, writes results/"
	@echo "make gate1      signature recovery harness (target: cosine >= 0.90)"
	@echo "make gate2      beat the top-10 oncogene baseline on held-out data"
	@echo "make gate3      unseen-.maf stage rehearsal"
	@echo "make ablation   which feature block drives the lift"
	@echo "make stage      regenerate the stage fixture"
	@echo "make test       unit and API tests"
	@echo "make reference  rebuild the bundled reference tables"

install:
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements-dev.txt

serve:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev:
	@trap 'kill 0' INT TERM EXIT; $(UVICORN) app.main:app --reload --port 8000 & (cd frontend && npm run dev)

eval:
	$(PY) run_eval.py

gate1:
	$(PY) scripts/harness_signatures.py --n 100 --json-out results/gate1_signature_recovery.json

gate2:
	$(PY) scripts/eval_baseline.py --n-per-subtype 40 --json-out results/gate2_baseline_comparison.json

gate3:
	$(PY) scripts/score_stage.py --json-out results/gate3_stage.json --result-out results/stage_analyze_response.json

ablation:
	$(PY) scripts/ablation.py --n-per-subtype 40 --json-out results/ablation.json

stage:
	$(PY) scripts/make_stage_maf.py --out demo/stage_unseen.maf --vcf-out demo/stage_unseen.vcf

test:
	$(PY) -m pytest tests/ -q

reference:
	$(PY) scripts/build_reference_tables.py

clean:
	rm -rf results/ __pycache__ .pytest_cache
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
