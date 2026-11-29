"""Demo data for the dashboard while the real layers are being built.

standin_fire    simple stochastic fire spread that also records ignition times
synthetic_park  a synthetic grid over the Margalla Hills bounding box
build_demo      runs the optimizer on demo scenarios, writes frontend/data/demo/

Everything here is a placeholder. The real data comes from the GIS layers
(GC-10, GC-11), the risk map (GC-21), the calibrated fire model (GC-13, GC-23)
and the ACO routes (GC-27). The JSON shapes stay the same, so the dashboard does
not change when the real modules replace these.
"""
