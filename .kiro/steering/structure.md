---
inclusion: always
---

# Structure

```
src/frankenfields/   pipeline modules (one responsibility each, see design.md)
app/                 Streamlit app
tests/               pytest + Hypothesis
scripts/             build_demo.py, validate.py, check_english.py, hooks/
data/demo/           small derived artifacts for the hosted demo (committed)
cache/               imagery composites and intermediate rasters (git-ignored)
runs/                run outputs when not in demo mode (git-ignored)
.kiro/specs/         requirements, design, tasks for the crop-structure agent
```

- New behaviour starts in the spec: update `requirements.md`/`design.md`, then add a task to
  `tasks.md`, then code.
- Keep modules small and testable; network calls only in `imagery.py`, `worldcover.py` and
  `inputs.py`.
- Run outputs are written by `pipeline.py` only.
