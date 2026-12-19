# Turnpoint project plan

As of 2026-09-21; goals, scope and Phases 5–7 revised 2026-10-26 by decision 0018 (accepted 2026-11-11).
Decisions are recorded individually in `docs/decisions/`.

## Purpose

Build an Apache 2.0, cross-platform, agent-drivable mission planning GIS that imports
FalconView data. An LGPL open-source FalconView has existed since 2009; it is a Windows
C++ desktop application with COM extension points. The gap Turnpoint fills is an open
mission planning tool whose whole planning surface is available to software agents.

Goals: (1) demonstrate AI-assisted development, with the repo history as evidence;
(2) give agentic systems a deterministic, scoreable mission planning testbed;
(3) be an open reference for the software between **unmanned** mission plans and the Air
Operations Center (AOC), planned in volume (decision 0018). Unmanned aircraft are the primary
use; crewed planning stays supported. FalconView import stays as built but is no longer the
yardstick.

Turnpoint is a component of the [Acquisition Knowledge System](https://github.com/semanticarchitectures/acquisition-knowledge-system)
and carries its demonstration milestone D4: an unmanned plan reaching the AOC as UCI messages
over a degraded simulated network, approved by a human.

## Scope

In: raster map display; routes with leg math, timing and simple parametric fuel;
overlays for points, drawings, notional threats, airspace, airports and navaids;
elevation query, profile, line-of-sight and masking; coordinate tools (lat/long, MGRS,
UTM, magnetic variation); import of FalconView drawing and local point files; import
and export of KML, GeoJSON and GPX; API and MCP server for every operation.

Added by decision 0018 (Phases 5–7): notional uncrewed vehicle classes and parametric
envelopes; per-plan autonomy envelopes (geofence, altitude block, time window); lost-link and
contingency points; batch planning and deconfliction across plans; export of plans to the AOC as
UCI messages from public Open Arsenal schemas.

Out: COM or plug-in binary parity; PFPS, JMPS or XPlan integration; aircraft-specific
performance and weapons planning; real threat parameters; any CUI or classified data;
writing FalconView files (deferred until a user needs it); operational certification;
real UAS performance or datalink parameters; sending control commands to any vehicle, real or
simulated (Turnpoint plans, the AOC approves, Turnpoint never commands).

## Architecture

```
Agents (MCP clients) --> MCP server --\
                                        >--> Planning core --> formats | terrain+geodesy | aero | plan store
Human (web viewer) --> REST/WS API ---/
Tile service (GDAL: CADRG, CIB, GeoTIFF) --> viewer and core
```

Python core, TypeScript viewer on MapLibre GL JS, SQLite or GeoPackage for storage.
The plan model is the key design artifact: a documented schema that every external
format maps to and from.

## Agent interface properties

- **Determinism:** same inputs and data versions, same outputs; responses name the data used.
- **Provenance:** every plan change records the actor and the tool call that made it.
- **Scenario harness:** scenario files define area, data, constraints and objectives; a
  scorer checks terrain clearance, airspace, timing and threat exposure.

## Phases

| Phase | Delivers | Exit criterion | Status |
| --- | --- | --- | --- |
| 0. Foundations | Verified capability and format inventory, source log, repo and rules, plan model v0 | Inventory confirmed or corrected; plan model reviewed | – |
| 1. Plan a route | GeoTIFF and CADRG tiles, DTED queries, route model and leg math, MCP tools, minimal viewer | An agent plans a terrain-clear route between two airfields from a one-paragraph tasking; a human sees it on the map | Done (2026-09-22) — see `scenarios/phase1-demo/` |
| 2. Exchange | FAA aero data overlay; drawing and local point import with fidelity reports; KML, GeoJSON, GPX | Sample files import with a fidelity report and an agent uses the imported overlays | Done (2026-09-24) — see `scenarios/phase2-demo/`; FalconView drawing import is best-effort with documented assumptions (decision 0012); local points import and class airspace deferred (no public documentation / Phase 3, respectively) |
| 3. Threat and terrain | Line-of-sight, masking, notional threats, MIL-STD-2525 symbols, plug-in API, scenario scorer | Two agent systems run one scenario and get comparable scores | Done (2026-09-26) — see `scenarios/phase3-demo/`; scorer checks terrain clearance, timing and threat exposure but not airspace (no class-airspace overlay exists yet, decision 0013); plug-in API covers import formats only (decision 0014) |
| 4. Breadth | Track feeds, print products, chart updates, labeling, route file import, FalconView file writing if needed | Demand-driven; ranks below Phases 5–7 (decision 0018) | – |
| 5. Unmanned plan model | Plan model extension for uncrewed vehicles: notional classes, autonomy envelope, lost-link and contingency points, launch and recovery, comms plan naming GMNS link types | An agent plans a notional uncrewed cargo resupply mission (the AKS program CONOPS: contested logistics for humanitarian assistance); the scorer checks envelope containment | In progress (spec approved 2026-12-13; slice 1, catalog and model, done 2026-12-19, decision 0020; slice 2 of 4, store, MCP and REST tools, viewer); forecast to 2027-02-26 (decision 0019; AKS baseline Sep–Dec 2027). First class: notional cargo UAS |
| 6. Batch planning and deconfliction | Many plans at once, deconflicted in space and time against each other and against airspace; airspace scoring added to the scorer | A batch of about 100 concurrent plans is deconflicted deterministically and the scorer reports every conflict, airspace included | Proposed; forecast 2027-03-01 to 2027-05-28 (decision 0019; AKS baseline Jan–Mar 2028) |
| 7. AOC handoff over UCI | Plans exported as schema-valid UCI mapped to AOC-DFO message classes, carried over GMNS; tasking and status received back | A plan reaches the simulated AOC as valid UCI over a degraded network and the acknowledgment returns | Proposed (Mar–May 2028); not accelerated: gated on GMNS UCI profile (AKS ADR 0011, M2) and `sa-codecs` (AKS ADR 0008) |

Estimate: Phases 0 and 1 in roughly 6 to 8 weeks elapsed with one architect at half-time
directing an AI coding agent; Phase 2 roughly 2 to 4 more weeks. Judgment estimates only.

## Risks

| Risk | Mitigation |
| --- | --- |
| ICDs are license-restricted for non-government use | Import-only; FalconView I/O is an adapter, not the core; decode from self-made samples |
| Unbounded "as close as possible" scope | Tiered parity; agents first; every phase ends in a demo |
| Clean-room contamination through an AI assistant | Spec-and-test-driven format code; `SOURCES.md`; `AGENTS.md` |
| Trademark or appearance of an official tool | Own name; disclaimers; GTRI contacted 2026-09-21 |
| Sensitive data drifting into a public repo | Public-only rule; marking check in pre-commit and CI; `data/` ignored |
| Plausible but unsafe agent plans | Scorer enforces hard constraints; "not for operational use" everywhere |

## Open items

- Route file (`.rte`) import: researched 2026-09-26, no public documentation of
  FalconView/PFPS's `.rte` structure was found (see `docs/specs/README.md`) — same
  outcome as `fv-local-points-import.md`. Deferred until documentation surfaces;
  Turnpoint's own route schema (`docs/specs/route-schema.md`) remains primary.
- Relationship to ENCAP and the program office knowledge base: separate repos, one-directional use.
- Decision 0018 open items: Open Arsenal UCI schema license, recorded in `docs/THIRD_PARTY.md`
  before use (needed by Phase 7). Closed by decision 0019: first vehicle class (notional cargo UAS)
  and Phase 6 batch size (about 100 concurrent plans).
- Phases 5–6 take one AKS review slot, after D1 work (decision 0019). If D1 needs the slot,
  Turnpoint's forecast slips.
- Turnpoint editing over MCP: the store has `add_turnpoint`, `update_turnpoint` and
  `delete_turnpoint`, but MCP and REST expose only `create_plan`, so an agent must create a new plan
  to change a route. Found in Phase 5 slice 2 (2026-12-19). Not yet scheduled.
- Trademark search on "Turnpoint" before the first tagged release.
- Short export-control review before the first tagged release.
