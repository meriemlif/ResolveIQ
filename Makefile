# Raccourcis pour Linux/macOS ou Git Bash. Sous Windows, utiliser scripts/*.ps1 (voir README).
RUN = docker compose run --rm jobs python

build: ; docker compose build jobs
test: ; docker compose run --rm jobs python -m pytest -q -p no:cacheprovider /app/tests
data: ; $(RUN) -m data_generator.generate_history --profile test && $(RUN) -m data_generator.seed_source
batch: ; $(RUN) -m spark.jobs.bronze_batch && $(RUN) -m spark.jobs.quality_batch && $(RUN) -m spark.jobs.silver_batch --already-checked && $(RUN) -m spark.jobs.gold
ml: ; $(RUN) -m ml.train && $(RUN) -m ml.predict
trace: ; $(RUN) -m scripts.trace_ticket
stop: ; docker compose --profile stream --profile orchestration --profile ui --profile jobs stop
.PHONY: build test data batch ml trace stop
