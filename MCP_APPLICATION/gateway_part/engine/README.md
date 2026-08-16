# HCIE Engine — made runnable

This is your uploaded `engine/` package plus everything it was missing.
It's a healthcare-emergency planning pipeline: raw free text goes in,
and a dependency-ordered execution plan (find hospital → dispatch
ambulance → notify contacts → find specialist, etc.) comes out.

## What was wrong

The zip only contained the `engine/` package. Almost every module in it
imported from two packages that weren't included anywhere in the
upload:

- **`schemas.models`** — the core Pydantic models and enums
  (`EmergencyType`, `UrgencyLevel`, `EmergencyIntent`, `HospitalContext`,
  `DoctorContext`, `PatientContext`, `PlanTask`, `ExecutionPlanModel`,
  etc.)
- **`mock_data.mock_db`** — the mock hospital/doctor/patient database
  and lookup functions (`get_all_hospitals`, `get_available_doctors`,
  `get_patient`, `LOCAL_EMERGENCY_NUMBERS`, ...) that the discovery
  agents depend on for their "MOCK_MODE".

There was also no `requirements.txt` and no entry point.

Two more bugs, found while tracing every import:

- `engine/content/priority_inference.py` wasn't valid code — it was a
  bare usage snippet with undefined names (`plan_builder`,
  `session_context`, `registry`, ...) that would raise `NameError` the
  instant it was imported. Nothing currently imports it, but it's now
  turned into a docstring example so it's safe if something does.
- `engine/content/context_graph.py` referenced `NodeType.ALLERGY`,
  which doesn't exist in the `NodeType` enum. Removed the dead
  reference.

`engine/retrieval/*.py` (bm25, embedding_search, merge, reranker,
context_intelligence_score) and `engine/validation/plan_validator.py` /
`safety_checker.py` are empty stub files — nothing imports them, so
they don't block anything, but they're unfinished if you plan to build
those out.

## What I added

- `schemas/models.py` — reconstructed by tracing every field used in
  every constructor call across `engine/`.
- `mock_data/mock_db.py` — mock hospitals, doctors, and patients
  scoped around Kochi, Kerala (matching the coordinates already
  hardcoded in `maps_discovery_agent.py`).
- `requirements.txt` — `pydantic`, `structlog`.
- `main.py` — an end-to-end demo: parses free text → runs all five
  discovery agents concurrently → builds an execution plan → prints a
  human-readable explanation.

## Run it

```bash
pip install -r requirements.txt
python3 main.py
# or with your own scenario:
python3 main.py "Patient P-1001 has crushing chest pain, lat 10.02 lon 76.30"
```

Try patient IDs `P-1001`, `P-1002`, or `P-1003` (see
`mock_data/mock_db.py`) to see consent handling and risk-flag logic.

## Notes / things worth knowing before you build on this

- **No test suite** was in the upload, so nothing here was verified
  against original intended behavior — only against what the code
  itself implies. I traced every field from how it's constructed and
  used, but I didn't have your original `schemas.models` /
  `mock_data.mock_db` to diff against, so double-check field names
  against your own notes/design docs if you have them.
- `engine.generation.plan_builder.PlanBuilder` and
  `engine.planning.execution_plan.PlanBuilder` are two different
  classes with the same name in different modules — harmless as long
  as you don't import both unqualified in the same file, but worth
  knowing about.
- The `engine.generation.*` and `engine.retrieval`/`engine.validation`
  stub modules aren't wired into `main.py` at all — they look like
  a planned next layer (context compression, plan optimization,
  retrieval/reranking, safety checks) that hasn't been connected to
  the discovery→planning flow yet.
