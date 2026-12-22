# Style checks for the book. Run from the repository root with
# `make -C linter <target>`, or from this directory with `make <target>`.
#
#   make check                              every chapter and appendix
#   make check FILE=chapters/04-dags.qmd    one file (path from the book root)
#   make check ARGS="--select 'r-*'"        any other stylecheck.py options
#   make llm FILE=chapters/04-dags.qmd      LLM-assisted checks only (opt in)
#   make report                             write reports/style-report.{md,json}
#   make test                               run the test suite

PYTHON ?= python3
FILE ?=
ARGS ?=
LLM_BACKEND ?=
REPORTS := reports

.PHONY: check check-fast llm all report rules test

check:
	$(PYTHON) stylecheck.py $(FILE) $(ARGS)

# deterministic rules only, without panache
check-fast:
	$(PYTHON) stylecheck.py $(FILE) --no-panache $(ARGS)

# the LLM-assisted rules on their own; these cost money and take minutes
llm:
	$(PYTHON) stylecheck.py $(FILE) --llm-only --fail-on never \
		$(if $(LLM_BACKEND),--llm-backend $(LLM_BACKEND)) $(ARGS)

# everything: deterministic rules, panache, and the LLM-assisted rules
all:
	$(PYTHON) stylecheck.py $(FILE) --llm \
		$(if $(LLM_BACKEND),--llm-backend $(LLM_BACKEND)) $(ARGS)

report:
	mkdir -p $(REPORTS)
	$(PYTHON) stylecheck.py $(FILE) --fail-on never \
		--json $(REPORTS)/style-report.json \
		--markdown $(REPORTS)/style-report.md $(ARGS) > $(REPORTS)/style-report.txt
	@tail -n 1 $(REPORTS)/style-report.txt
	@echo "wrote $(REPORTS)/style-report.md, .json, and .txt"

rules:
	$(PYTHON) stylecheck.py --list-rules

test:
	$(PYTHON) -m unittest discover -s tests -v
