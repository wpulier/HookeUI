# Human cells example

Copyright David Root. Released under **CC0 1.0 Universal**.
https://creativecommons.org/publicdomain/zero/1.0/legalcode

This is scikit-image's `human_mitosis` image, human cells undergoing mitosis,
from Moffat et al., Cell 124(6):1283–98 (2006), doi:10.1016/j.cell.2006.01.040.

The original TIFF is preserved without modification as `human_mitosis.tif`.
`human_mitosis.png` is a lossless browser copy of the same 512 × 512 uint8 pixels.
No physical scale is supplied: measurements must use pixels.

Upstream file (pinned):
https://gitlab.com/scikit-image/data/-/raw/2cdc5ce89b334d28f06a58c9f0ca21aa6992a5ba/AS_09125_050116030001_D03f00d0.tif

Upstream checksum and rights provenance:
https://github.com/scikit-image/scikit-image/blob/23308914c880574fe7c716e2ce9aa698ab0d69b4/skimage/data/_registry.py
https://github.com/scikit-image/scikit-image/blob/23308914c880574fe7c716e2ce9aa698ab0d69b4/skimage/data/_fetchers.py#L636-L662
https://github.com/CellProfiler/examples/issues/41

SHA-256 of original: `2751ba667c4067c5d30817cff004aa06f6f6287f1cdbb5b8c9c6a500308cb456`.
This specimen is an example input, not annotated biological ground truth.

# Synthetic coverage example

`coverage.h5ad` is a Hooke-generated test matrix with four observations and two features. It contains synthetic labels only. The matching target list is generated in `door/science.py` with T1, T2 and T3. T3 is deliberately absent. No experimental data or patient identifiers are included.

# Synthetic report pair

The cell-eval2-shaped reports in `eval/` are invented test values for 120 fictional targets. They illustrate mixed metric directions and changed coverage. No participant data, official scores or training runs are included.
