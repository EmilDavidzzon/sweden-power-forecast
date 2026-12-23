# Shortcuts; every command also works from the repository root without make.
RUN = uv run --group report spf report

pdf:            ## report/out/report.pdf from the real record
	$(RUN) build
lint:           ## numbers, references and wording
	$(RUN) lint
phases:         ## all five phases from simulated data, in report/out/<phase>/
	for phase in start descriptive interim primary final; do \
	  $(RUN) build --simulate $$phase --out out/$$phase || exit 1; done
clean:
	rm -rf generated out main.pdf main.aux main.bbl main.blg main.log main.lof main.lot main.out main.toc

.PHONY: pdf lint phases clean
