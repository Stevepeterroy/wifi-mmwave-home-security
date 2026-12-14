# RuView source attribution

Repository: https://github.com/ruvnet/RuView
Commit: ac573401e290f894bae13bf01d4b7cbda71b5995
Source: firmware/esp32-csi-node/main/edge_processing.c
License: MIT; retained in LICENSE. Source retrieved 2026-12-13.

The reference C file is retained for audit; it is not compiled into Haven.
`../../csi_vitals.py` adapts the bandpass equations, autocorrelation peak
interpolation, breathing harmonic rejection and consecutive phase-acceleration
heuristic. Copyright (c) 2024 rUv. See LICENSE for redistribution terms.
Haven changes: imaginary-first ESP-IDF IQ interpretation, differential phase,
strong-bin selection, device-time resampling, continuity/quiet/freshness gates,
20-second minimum, 0.5 periodicity gate, breathing energy gate and nullable output.
No upstream model weights, firmware replacement, or accuracy claims are imported.
