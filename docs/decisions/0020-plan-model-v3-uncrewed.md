# 0020. Plan model v3: uncrewed vehicles, envelopes and contingencies

- Status: accepted (2026-12-19, by merging Turnpoint #4)
- Date: 2026-12-19

## Context

Phase 5 (decision 0018, accelerated by decision 0019) needs a plan model that can describe an
uncrewed sortie the AOC could approve. The spec `docs/specs/unmanned-plan-model.md` was reviewed
and Kevin answered its five open questions on 2026-12-13. This record fixes the model those
answers imply. It is implementation slice 1 of the spec (§6).

## Decision

1. **A versioned, notional vehicle catalog ships with the package**
   (`src/turnpoint/vehicles/catalog.json`, version `1.0.0`). It is not under `data/`, which is
   git-ignored, because it is public, notional and part of Turnpoint. The loader refuses any class
   whose id lacks `NOTIONAL-`, any entry without a notional `source`, unknown fields and duplicate
   ids. Its one class is `NOTIONAL-CARGO-UAS-A`, with the values Kevin approved (Q1): 100 kt,
   300 nm, 240 min endurance with a 30 min reserve, a 10,000 ft ceiling, 200 lb payload, and VTOL.
2. **Plan model v3 is additive.** `Plan` gains optional fields: `vehicle_class_id`, `payload_lb`,
   `launch`, `recovery`, `departure_min`, `envelope`, `contingency_points`, `lost_link` and
   `comms_plan`. `Turnpoint` gains `action` (`None` or `"deliver"`). Existing plans and callers are
   unchanged. A plan with no vehicle class is crewed or legacy.
3. **Each element validates its own shape on construction. Rules that relate elements to each
   other are envelope checks**, run by the scorer in slice 3 (spec §4). The shape rules are:
   - closed rings and ordered altitude blocks and windows
   - lost-link actions and the fields each one requires
   - link types and their line-of-sight station and radius
   - exactly one primary link
   - unique contingency names

   The cross-element rules are:
   - payload against the vehicle class
   - site mode against the vehicle class
   - that a lost-link point exists
   - that points lie inside the geofence

   Splitting it this way lets an agent inspect a partly built plan and get every violation in one
   report, instead of one exception at a time.
4. **Geofences are valid at any latitude and longitude** (Q5). Geometry works on unit vectors.
   The only limit is that every vertex must lie less than 90° from the geofence's center (the
   normalized mean of its vertex vectors), where the gnomonic projection used in slice 3 is defined.
   A geofence with no defined center is rejected too.
5. **Comms link types are GMNS's airborne vocabulary**: `GEO_Satellite`, `LEO_Satellite` and
   `Line_Of_Sight` (SOURCES.md S-022). New types are added only by amending the spec.
6. **Wire format:** output uses `dataclasses.asdict`, like every other plan response. Input
   parsers are strict about fields and reject unknown keys. `docs/specs/route-schema.md` records
   the JSON Schema.

## Consequences

- Every plan response now carries the v3 fields with their defaults (`null` or `[]`). Each
  turnpoint carries `"action": null`. This only adds fields, but clients that check for exact
  equality will see them.
- The store does not persist v3 fields until slice 2 adds a `schema_version` migration and the MCP
  and REST tools (spec §3). Until then a `Plan` read from the store always has the defaults. MCP and
  REST do not accept `action` on input yet, so it cannot be dropped silently. *(Done in slice 2:
  store migration 4.)*
- `SOURCES.md` S-021 (Snyder 1987) is cited from general knowledge for the unit-vector helpers,
  whose tests are exact by construction. Slice 3 must read the projection formulas from the text
  itself before implementing them.

## Alternatives considered

- **Raise every rule at construction.** Rejected. It would stop an agent at the first problem and
  give no way to report several violations together, which the scorer needs.
- **Store the catalog in the plan database.** Rejected for now. One packaged, versioned file is
  deterministic and reviewable. Agent-defined classes can be added later if a consumer needs them.
- **Reject geofences across the antimeridian or poles in Phase 5.** Rejected on Kevin's direction
  (Q5). On unit vectors the general case costs little.
