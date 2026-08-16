# Prompt for Antigravity — Convert HCIE (Python) into a NitroStack MCP Project

Paste everything below into Antigravity as one message.

---

You are converting an existing Python architecture — the **Healthcare Context Intelligence Engine (HCIE), v0.3.1** — into a working **NitroStack** MCP project (TypeScript). Do not redesign the system. Port it faithfully: same seven layers, same MCP tool contracts, same data models, same human-approval gate. Only the implementation language and file layout change, from Python modules to a NitroStack project structure.

## 0. Ground rules

- Target framework: **NitroStack** (`@nitrostack/core`, scaffolded via `@nitrostack/cli`).
- Scaffold with: `nitrostack-cli init healthcare-context-intelligence-engine --template typescript-pizzaz --description "MCP-native healthcare context orchestration engine (non-diagnostic)" --author "Sujith"`
  - Use `typescript-pizzaz`, not the plain starter — this project needs multiple tools, multiple widgets, and follow-up/chained tool calls (discovery → retrieval → plan → approval → execution).
- Keep the **non-diagnostic** framing everywhere: HCIE produces an execution plan, never a diagnosis. Bake this into a `DISCLAIMER.md` and into `safety_checker`-equivalent logic.
- All patient/hospital/doctor data is mock, JSON-backed. No real integrations.
- Preserve the **MCP tool contract** exactly (names, inputs, outputs) listed in Section 3 below — these must be callable as MCP tools from NitroStack Studio's Tools page and from AI Chat.
- Preserve the **human approval gate**: `call_ambulance` and `connect_physician` are execution-class tools and must never fire without an explicit approval step.

## 1. Target repo structure (NitroStack conventions)

Map the Python `engine/<layer>/*.py` modules onto NitroStack's `src/modules/<layer>/*.tools.ts` / `*.resources.ts` / `*.prompts.ts` convention, one module folder per HCIE layer:

```
healthcare-context-intelligence-engine/
├── src/
│   ├── index.ts                 # bootstrap entry
│   ├── app.module.ts            # root module, registers all layer modules below
│   ├── modules/
│   │   ├── intent/
│   │   │   └── intent.tools.ts        # classify_intent, parse_intent, extract_goal
│   │   ├── planning/
│   │   │   └── planning.tools.ts      # build_plan (dispatches discovery concurrently)
│   │   ├── discovery/
│   │   │   └── discovery.tools.ts     # patient/hospital/doctor/contact/maps lookups
│   │   ├── retrieval/
│   │   │   └── retrieval.tools.ts     # hybrid_retrieve, rerank, context_intelligence_score
│   │   ├── context/
│   │   │   └── context.tools.ts       # build_context_graph, infer_priority
│   │   ├── generation/
│   │   │   ├── generation.tools.ts    # build_plan_prompt, compress_context
│   │   │   └── generation.prompts.ts  # the LLM plan-generation prompt template
│   │   ├── validation/
│   │   │   └── validation.tools.ts    # validate_plan, check_safety, explain_plan
│   │   └── execution/
│   │       └── execution.tools.ts     # confirm_plan, call_ambulance*, notify_family,
│   │                                  # navigate, share_patient_summary, connect_physician*
│   ├── health/                  # health checks (patient/hospital/contact/maps server reachability)
│   └── widgets/                 # React widgets (Next.js) — see Section 4
├── fixtures/
│   ├── patients.json
│   ├── hospitals.json
│   ├── doctors.json
│   └── emergency_contacts.json
├── package.json                 # @nitrostack/core dependency
├── tsconfig.json
└── DISCLAIMER.md
```

## 2. Layer-by-layer conversion instructions

For each layer, port the referenced Python file's logic 1:1 into TypeScript inside the matching `*.tools.ts` file. Function names may become `camelCase`; behavior must not change.

- **intent/** ← `intent_classifier.py`, `intent_parser.py`, `goal_extractor.py`, `emergency_type_taxonomy.py`. Output shape stays exactly:
  ```json
  { "task": "emergency_orchestration", "emergency_type": "cardiac_suspected",
    "patient_name": "John", "symptoms": ["chest_pain","difficulty_breathing","sweating","unconscious"],
    "location": "Kakkanad", "severity_hint": "high" }
  ```
- **planning/** ← `planner.py`, `task_graph.py`, `execution_plan.py`. Convert `asyncio.gather(...)` fan-out into `Promise.all([...])` — the four discovery calls (patient+history, hospital+doctor, contact, maps) must run concurrently, not sequentially. This is the whole point of v0.3.1; don't regress it into a chain.
- **discovery/** ← `patient_discovery_agent.py`, `hospital_discovery_agent.py`, `doctor_discovery_agent.py`, `contact_discovery_agent.py`, `maps_discovery_agent.py`. Each becomes one async function calling its corresponding mock MCP server (Section 3) and normalizing to the shared retrieval-result schema (Section 5).
- **retrieval/** ← `hybrid_retriever.py`, `reranker.py`, `bm25.py`, `embedding_search.py`, `merge.py`, `context_intelligence_score.py`. Port the scoring function exactly:
  ```ts
  function contextIntelligenceScore(item: RetrievalItem): number {
    return 0.35 * item.semanticSimilarity + 0.25 * item.proximityScore +
           0.20 * item.departmentMatch + 0.10 * item.resourceAvailability +
           0.05 * item.rating + 0.05 * item.freshness;
  }
  ```
- **context/** ← `context_graph.py`, `priority_inference.py`, `graph_schema.py`. Node types: Patient, Symptom/History, Hospital, Doctor/Department, EmergencyContact, CaseSummary. Edge types: `has_symptom`, `has_history`, `nearest_to`, `staffed_by`, `notifies`, `routed_to`.
- **generation/** ← `plan_builder.py`, `context_compressor.py`, `plan_optimizer.py`. Produces the ranked action plan (see example output, Section 3).
- **validation/** ← `plan_validator.py`, `safety_checker.py`, `explanation_generator.py`. `safety_checker` must reject any diagnostic or dosing language in the generated plan — keep this as a hard gate, not a suggestion.
- **execution/** ← `chief_agent.py` (coordination + guardrails) + `execution_agent.py` (approval-gated calls). See Section 6 for how approval must work in NitroStack specifically.

## 3. MCP tool contract (must match exactly — names, inputs, outputs)

| Tool | Input | Output | Notes |
|---|---|---|---|
| `get_patient_summary` | `patient_name` | patient summary object | |
| `get_allergies` | `patient_id` | list of allergies | |
| `get_medications` | `patient_id` | list of medications | |
| `search_hospitals` | `query, location, filters` | ranked hospital list | |
| `nearest_hospital` | `location, departments` | single hospital record | |
| `available_departments` | `hospital_id` | department list | |
| `notify_family` | `contact_id, message` | delivery status | |
| `share_location` | `case_id, recipient` | confirmation | |
| `current_location` | `location_text` | lat/long | |
| `route` | `origin, destination` | route/ETA | |
| `distance` | `origin, destination` | distance in km | |
| `call_ambulance` | `case_id, hospital_id` | dispatch confirmation | **execution-class, approval-gated** |
| `connect_physician` | `doctor_id, case_id` | connection status | **execution-class, approval-gated** |

Example end-to-end input/output (use as a test case / fixture):

```
Input  → Patient: John | Emergency Type: Medical | Symptoms: chest pain, difficulty breathing,
          sweating, unconscious | Location: Kakkanad
Output → 1. Call ambulance  2. Notify family  3. Navigate to Hospital A
          4. Share patient summary  5. Connect to available physician
```

## 4. Widgets to build (parallel to the pizza-shop widgets in the NitroStack handbook)

- `show_hospital_map` — interactive map of candidate hospitals (Cardiology/ICU/ambulance flags, distance), analogous to `show_pizza_map`.
- `show_hospital_list` — ranked list with filters (department, ambulance availability), analogous to `show_pizza_list`.
- `show_execution_plan` — the ranked action plan with the explanation text and a visible **"Approve" / "Deny"** control tied to `confirm_plan` (Section 6). This is the most important widget — it's the human approval gate rendered as UI, not just relying on Studio's generic tool-approval modal.

## 5. Shared data model (retrieval result / context node — keep field names identical)

```json
// Retrieval Result (hospital candidate)
{ "source_id": "hospital:hospital_a", "source_type": "hospital_record", "title": "Hospital A",
  "snippet": "Cardiology, ICU, ambulance available, 2.0 km away",
  "semantic_score": 0.88, "lexical_score": 0.81, "rerank_score": 0.93,
  "metadata": { "departments": ["ICU","Cardiology"], "distance_km": 2.0, "rating": 4.0, "ambulance_available": true } }

// Context Graph Node
{ "node_id": "hospital:hospital_a", "node_type": "Hospital",
  "attributes": { "departments": ["ICU","Cardiology"], "distance_km": 2.0, "ambulance_available": true } }

// Execution Plan
{ "plan_id": "uuid", "case_id": "uuid",
  "steps": [ {"order":1,"action":"call_ambulance","target":"hospital:hospital_a"},
             {"order":2,"action":"notify_family","target":"contact:jane_doe"},
             {"order":3,"action":"navigate","target":"hospital:hospital_a"},
             {"order":4,"action":"share_patient_summary","target":"hospital:hospital_a"},
             {"order":5,"action":"connect_physician","target":"doctor:dr_nair"} ],
  "requires_human_approval": true,
  "explanation": "Hospital A selected for Cardiology + ICU availability and shortest distance (2.0 km); ambulance available." }
```

## 6. Human approval gate — implement in code, don't rely on Studio's UI alone

NitroStack Studio's AI Chat shows a generic "Tool approval" modal whenever a tool call happens, and Compose shows a "wants to run a tool" modal in Ask mode. Use these, but **also** enforce the gate at the code level so it holds once this is deployed outside Studio (e.g. via ChatGPT):

1. `generation/` produces a plan object with `requires_human_approval: true` and returns it — it does **not** call any execution tool itself.
2. Add a `confirm_plan(plan_id, approved: boolean)` tool in `execution/`. Only after this tool is called with `approved: true` may `call_ambulance` / `connect_physician` be invoked (check an in-memory or session-scoped "approved plan ids" set before executing).
3. `call_ambulance` and `connect_physician` should throw/return an error if called without a matching approved `plan_id` — this is what keeps the gate real even if a client tries to skip straight to execution.
4. Surface the approval step visually via the `show_execution_plan` widget's Approve/Deny buttons, which call `confirm_plan` under the hood.

## 7. Mock data

Port `patients.json`, `hospitals.json`, `doctors.json`, `emergency_contacts.json` from the Python `mock_data/` folder verbatim into `fixtures/` at the project root — NitroStack Studio's Compose "Mock data" data-source option expects fixtures in this location.

## 8. Deliverables Antigravity should produce, in order

1. Run the scaffold command from Section 0.
2. Create `app.module.ts` wiring all eight layer modules together.
3. Port each layer per Section 2, preserving function behavior over rewriting it.
4. Implement the three widgets in Section 4.
5. Implement the approval gate exactly as in Section 6.
6. Copy mock data into `fixtures/`.
7. Write `DISCLAIMER.md` (non-diagnostic, mock data, approval-gated execution).
8. Confirm the project passes NitroStack's validity check (`package.json`, `src/index.ts`, `@nitrostack/core` present) and runs with `npm run dev`.

---

## What to do with this once Antigravity finishes

1. In NitroStack Studio, use **Add Server → Nitro Project**, browse to the generated folder (it'll show a NitroStack badge), and open it in **Studio App Canvas** to inspect the tools/widgets, or in **Compose** if you want to keep iterating with an agent.
2. Test each tool individually on the **Tools** page (`/tools`) — especially `confirm_plan` and the two execution-class tools, to make sure the gate actually blocks unapproved calls.
3. Once it works locally, deploy via the App Canvas **Deploy** button (needs a linked NitroCloud app) and, if you want it in ChatGPT, follow the "Deploy to ChatGPT" steps in the handbook.
