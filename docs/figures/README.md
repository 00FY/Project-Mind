# ProjectMind architecture

The figure includes the optional Graphify branch, persistent graph JSON and
freshness checks, related-code retrieval, and interactive HTML exploration.
Dashed borders and arrows indicate the optional graph branch. Evidence verification
continues to govern memory validity independently.

![ProjectMind architecture](ProjectMind_Architecture_Graphify.png)

- [Editable SVG](ProjectMind_Architecture_Graphify.svg)
- [Vector PDF](ProjectMind_Architecture_Graphify.pdf)
- [Paper caption](ProjectMind_Architecture_Caption.txt)

The vector PDF is sized for a 7.2-inch, full-width research-paper figure. The PNG
is rendered at 450 DPI. Use the SVG or PDF for scaling without raster blur.

To regenerate the PDF and SVG, install ReportLab in a documentation environment
and run `python scripts/generate_architecture.py` from any directory. This dependency
is only needed to redraw the documentation figure, not to run ProjectMind.
The script uses Arial when available and Helvetica otherwise. To regenerate the
PNG with Poppler, run from the repository root:

```bash
pdftoppm -png -singlefile -r 450 docs/figures/ProjectMind_Architecture_Graphify.pdf docs/figures/ProjectMind_Architecture_Graphify
```
