# One-command rebuild + verification.  Requires: python3, ngspice, kicad-cli (KiCad 7+), pandoc + xelatex for the PDF.
PY ?= python3

.PHONY: all design calc sim kicad ltspice bom docs pdf verify clean

all: design calc sim kicad ltspice bom docs verify

design:            ## validate canonical netlist, export netlist.json/csv
	$(PY) design/circuit.py

calc: design       ## hand calculations -> analysis/calculations.json, docs/design/calculations.md
	$(PY) analysis/calculations.py

sim: design        ## all ngspice analyses -> simulation/results, media/figures/sim_*
	$(PY) simulation/scripts/run_all.py
	$(PY) simulation/scripts/eco_vm_cap.py

kicad: design      ## regenerate + verify the KiCad schematic and exports
	cd hardware/kicad && $(PY) generate_kicad.py --export && $(PY) verify_kicad.py

ltspice: design    ## regenerate + verify the LTspice schematics
	cd hardware/ltspice && $(PY) generate_ltspice.py && $(PY) verify_ltspice.py

bom: design       ## BOM + figures drawn from the design/results
	$(PY) tools/make_bom.py
	$(PY) tools/make_block_diagram.py
	$(PY) tools/make_breadboard_map.py

docs:              ## fill report/README numbers from results.json
	$(PY) tools/render_docs.py

pdf: docs          ## report PDF (pandoc + xelatex)
	$(PY) tools/render_docs.py --pdf

verify:            ## cross-check everything; writes verification/VERIFICATION.md
	$(PY) verification/verify_all.py

clean:             ## remove regenerated scratch (raw traces, caches)
	rm -rf simulation/results/raw __pycache__ */__pycache__ */*/__pycache__
