# Star and constellation data (vendored)

Source: d3-celestial by Olaf Frohn, https://github.com/ofrohn/d3-celestial,
commit `7e720a3de062059d4c5400a379146a601d9010e0`, files fetched from
`https://raw.githubusercontent.com/ofrohn/d3-celestial/<commit>/<path>` on 2026-12-02.

| File here | Path in the repository | Content |
|---|---|---|
| `stars.6.json` | `data/stars.6.json` | stars to magnitude 6 (GeoJSON points, `id` = Hipparcos number, RA/Dec J2000 in degrees, RA in −180..180) |
| `constellations.lines.json` | `data/constellations.lines.json` | constellation stick figures (GeoJSON multilines, J2000) |
| `constellations.json` | `data/constellations.json` | constellation names and label positions |
| `LICENSE` | `LICENSE` | BSD 3-Clause, Copyright (c) 2015 Olaf Frohn |

Licence: BSD 3-Clause (the repository's `LICENSE`, copied here unchanged; it must travel with any redistribution).
The star data derive from XHIP: An Extended Hipparcos Compilation (Anderson & Francis 2012, VizieR V/137D), as
the d3-celestial readme states. Stellarium's sky data (GPL) is deliberately not used.

Use: `python -m astral_autopsy build` reads these files to write `web/data/sky/chart.json` (bright stars and
constellation lines converted to ecliptic coordinates). The browser never reads this folder.

Checksums: `SHA256SUMS` (`sha256sum -c SHA256SUMS` in this folder).
