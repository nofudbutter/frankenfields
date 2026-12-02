---
inclusion: always
---

# Tech

- Python 3.12, package in `src/frankenfields`, virtualenv `.venv` managed with `uv`.
- Geodata: rasterio (GDAL), geopandas, shapely, pyproj. Segmentation: scikit-image.
- Model: TabPFN 2.2.1 (`tabpfn` extra), fallback scikit-learn HistGradientBoosting.
- UI: Streamlit + pydeck. Agent interface: MCP Python SDK (`frankenfields.mcp_server`).
- Tests: pytest + Hypothesis. Mark tests that need internet with `@pytest.mark.network`.

Commands:
- Install: `uv pip install --python .venv/bin/python -e ".[tabpfn,dev]"`
- Fast tests: `.venv/bin/python -m pytest -m "not network"`
- English check: `python3 scripts/check_english.py`
- Run a county: `.venv/bin/frankenfields run --county 130182 --year 2026`
- App: `.venv/bin/streamlit run app/streamlit_app.py`

Rules:
- All code, comments, UI text, logs and docs are in English. Chinese place names are converted
  to pinyin at load time; never put CJK characters in source files (use `\u` escapes if a
  literal is unavoidable).
- Local data paths live in `local_data.toml` (git-ignored) or environment variables, never in code.
- Never commit raw third-party data (crop maps, shapefiles, imagery). Only small derived demo
  artifacts under `data/demo/` with sources listed in `data/demo/SOURCES.md`.
- Network access to Earth Search and AWS buckets may need `HTTPS_PROXY`; the code must work
  with or without it.
