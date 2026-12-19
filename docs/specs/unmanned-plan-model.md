# Unmanned plan model (plan model v3) — Phase 5

- Status: **approved** (Turnpoint #3, merged 2026-12-13). Kevin answered Q1–Q5 on 2026-12-13 (see
  [Decisions](#decisions-2026-12-13)). Slice 1 (catalog and model) is decision 0020.
- Phase: 5, unmanned plan model (decision 0018; accelerated by decision 0019)
- Extends: [`plan-model.md`](plan-model.md) (v0–v2), [`scenario-format.md`](scenario-format.md),
  [`route-schema.md`](route-schema.md)
- Exit criterion (`docs/PLAN.md`): an agent plans a notional uncrewed cargo resupply mission (AKS
  program CONOPS: contested logistics for humanitarian assistance), and the scorer checks envelope
  containment.

Like `plan-model.md`, this is Turnpoint's own model, so the clean-room procedure does not apply.
`AGENTS.md` §2 and §4 do apply. Every vehicle value is notional. Where something is undecided, it
appears under [Open questions](#open-questions-for-kevin) and is not guessed.

## Goals and non-goals

**Goals.** A plan can name a vehicle class and carry what the AOC needs to approve an uncrewed
sortie:

- an autonomy envelope
- launch and recovery
- lost-link behavior and contingency points
- a comms plan

The scorer can say, deterministically, whether the plan stays inside its envelope and within the
vehicle's limits.

**Non-goals for Phase 5:**

- deconfliction between plans (Phase 6)
- airspace scoring (Phase 6, decision 0019)
- UCI encoding or any AOC message (Phase 7)
- wind
- climb and descent profiles
- weight-dependent range
- a battery or fuel burn model
- autonomy behavior itself
- real datalink parameters
- commanding a vehicle. Turnpoint plans and never commands (decision 0018, `AGENTS.md` §7).

## 1. Vehicle class

A `VehicleClass` is a catalog entry and is read-only at run time.

| Field | Type | Rule |
| --- | --- | --- |
| `id` | str | Must start with `NOTIONAL-` (`AGENTS.md` §2); enforced at load |
| `name` | str | Human label |
| `cruise_speed_kt` | float > 0 | True airspeed. With no wind model, it is also the planning groundspeed |
| `max_range_nm` | float > 0 | Still-air range at cruise with `max_payload_lb` |
| `endurance_min` | float > 0 | Still-air endurance at cruise |
| `reserve_min` | float ≥ 0 | Time that must remain at recovery |
| `service_ceiling_ft` | float > 0 | Feet MSL, the same unit as `Turnpoint.altitude_ft` |
| `max_payload_lb` | float ≥ 0 | |
| `launch_recovery_modes` | list of `"vtol"`, `"runway"` | At least one |
| `catalog_version` | str | Named in every MCP response that used it (`AGENTS.md` §6) |

The catalog is a versioned JSON file shipped in the package as `src/turnpoint/vehicles/catalog.json`,
not under `data/`, which is git-ignored. Each value carries a `"source": "notional (decision 0019)"`
note.

**First and only class in Phase 5** (decision 0019). The values are proposed round numbers that
don't describe any real aircraft. Kevin approved them on 2026-12-13 (Q1):

| `id` | cruise | range | endurance | reserve | ceiling | payload | modes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `NOTIONAL-CARGO-UAS-A` | 100 kt | 300 nm | 240 min | 30 min | 10,000 ft | 200 lb | `vtol` |

## 2. Additions to `Plan`

All additions are optional, so v1/v2 plans load unchanged. A plan with no `vehicle_class_id` is a
crewed or legacy plan, and the envelope checks report `envelope_checked = False` (named, not
silently skipped, the same pattern as `airspace_checked`).

### 2.1 Vehicle and payload

- `vehicle_class_id: str | None`: must exist in the catalog.
- `payload_lb: float | None`: ≤ the class's `max_payload_lb`.

### 2.2 Launch and recovery

- `launch: Site | None` and `recovery: Site | None`. A `Site` is `name`, `lat`, `lon`,
  `elevation_ft`, and a `mode` from the vehicle's `launch_recovery_modes`.
- Rule: the first turnpoint lies within `OBJECTIVE_TOLERANCE_NM` (1.0 nm, decision 0013) of
  `launch`, and the last within the same distance of `recovery`. Launch and recovery may be the
  same site.

### 2.3 Turnpoint action

`Turnpoint` gains `action: None | "deliver"`. A `deliver` turnpoint is where cargo is released or
landed. Phase 5 records it and scores whether the scenario's delivery points were visited (§5). No
weight change is modeled after delivery.

### 2.4 Mission time

`departure_min: float | None` is the planned departure time, in minutes after the scenario's epoch
T0. Time is relative, never wall clock (`AGENTS.md` §6 determinism). Turnpoint ETAs are
`departure_min` plus the cumulative leg ETE at the vehicle's cruise speed. Absolute UTC time is a
Phase 7 concern (Q4).

### 2.5 Autonomy envelope

`envelope: AutonomyEnvelope | None` is the volume and time the vehicle may operate in without
further approval. It is what the AOC approves in Phase 7.

- `geofence`: one polygon ring, with the same rules as an `OverlayFeature` polygon (`plan-model.md`
  v2: closed, no holes, no multi-ring).
- `floor_ft` and `ceiling_ft`: feet MSL, with `floor_ft < ceiling_ft`.
- `window_start_min` and `window_end_min`: mission time (§2.4), with start < end.

Geofence edges are great-circle arcs, which matches how legs are sampled. Any latitude and
longitude is valid, including geofences that cross the antimeridian or contain a pole (§4). The
one limit is that the geofence must fit within a hemisphere: every vertex must lie less than 90°
from the geofence's center. A geofence that doesn't fit is rejected with a named error.

### 2.6 Lost-link behavior and contingency points

- `contingency_points: list[ContingencyPoint]`. Each has `name`, `lat`, `lon`, `altitude_ft`, and
  `kind`, which is one of `"loiter"`, `"divert"`, `"emergency_landing"`. A `divert` or
  `emergency_landing` point is a usable landing site for the reachability check (§4).
- `lost_link: LostLinkBehavior | None`, with:
  - `timeout_s: float > 0`
  - `action`: one of `"continue"`, `"loiter_then_return"`, `"proceed_to_point"`
  - `point: str | None`: the name of a contingency point. Required for `proceed_to_point`, and for
    `loiter_then_return` (the loiter point).
  - `loiter_min: float | None`: required for `loiter_then_return`.

  `"return"` means the route to `recovery`.

These three actions are a deliberately small, notional vocabulary. Turnpoint records the behavior
and checks its geometry. It does not simulate it.

### 2.7 Comms plan

`comms_plan: list[CommsLink]`. Each entry has:

- `link_type`: one of GMNS's airborne link types, `"GEO_Satellite"`, `"LEO_Satellite"`, or
  `"Line_Of_Sight"`. Source: GMNS `.kiro/specs/matlab-network-sim/requirements.md`, `Link_Type`.
  `Fiber` is excluded because it is ground only.
- `primary: bool`: exactly one entry is primary.
- For `Line_Of_Sight` only, `ground_station` (`name`, `lat`, `lon`) and `coverage_radius_nm`. This
  mirrors GMNS's rule that a LOS link is active only inside the coverage radius.

Turnpoint names link types and does not model link performance. Latency, bandwidth and outage
behavior belong to GMNS.

## 3. Provenance and the MCP surface

Each new mutation is a plan event with `actor` and `tool_call` (`plan-model.md` v1). The new MCP
tools, mirrored over REST:

| Tool | Effect |
| --- | --- |
| `list_vehicle_classes`, `get_vehicle_class` | Read the catalog; response names `catalog_version` |
| `set_plan_vehicle(plan_id, vehicle_class_id, payload_lb, actor)` | §2.1 |
| `set_plan_launch_recovery(plan_id, launch, recovery, actor)` | §2.2 |
| `set_plan_envelope(plan_id, envelope, actor)` | §2.5 |
| `set_plan_departure(plan_id, departure_min, actor)` | §2.4 |
| `add_contingency_point`, `remove_contingency_point` | §2.6 |
| `set_lost_link_behavior(plan_id, lost_link, actor)` | §2.6 |
| `set_comms_plan(plan_id, comms_plan, actor)` | §2.7 |
| `check_envelope(plan_id, sample_interval_nm=1.0)` | Runs §4 alone and returns `EnvelopeReport` |

The existing `create_plan` accepts the optional `action` field on each turnpoint, over MCP and
REST. (This spec first said `add_turnpoint` too, but that is a store operation with no MCP tool;
exposing turnpoint editing over MCP is a separate gap, recorded in `docs/PLAN.md` open items.)
Storage is store migration 4 in `src/turnpoint/store/db.py`: an `action` column on `turnpoints`
and a `plan_uncrewed` table holding the nested elements as JSON in their wire shapes. Existing rows
keep NULLs and read as crewed plans.

`check_envelope` is implemented in slice 3 with the checks it runs (§4).

REST mirrors the tools: `GET /vehicles`, `GET /vehicles/{id}`, and on `/plans/{id}`:
`PUT vehicle`, `PUT launch-recovery`, `PUT envelope`, `PUT departure`,
`POST contingency-points`, `DELETE contingency-points/{name}?actor=`, `PUT lost-link`,
`PUT comms-plan`. Bad input returns 400 and an unknown plan, class or point returns 404.

## 4. Envelope checks

`check_envelope` returns an `EnvelopeReport`. Each check has a name, a pass/fail result, and every
violation listed with its leg, sample or point. Samples use the existing great-circle path sampler
(`turnpoint.terrain._sampling.sample_path`) at `sample_interval_nm`, so terrain and envelope
sampling agree.

| Check | Rule | Severity (Q2: any hard violation scores 0) |
| --- | --- | --- |
| `geofence` | Every turnpoint, every path sample, and every contingency point and site lies inside the geofence | Hard |
| `altitude_block` | Every turnpoint altitude is within [`floor_ft`, `ceiling_ft`]. Vertices suffice, because altitude is linear along a leg (`plan-model.md` v1) | Hard |
| `time_window` | Departure ≥ `window_start_min`, and arrival at recovery ≤ `window_end_min` | Hard |
| `vehicle_range` | Total route distance ≤ `max_range_nm` | Hard |
| `vehicle_endurance` | Route ETE + `reserve_min` ≤ `endurance_min` | Hard |
| `vehicle_ceiling` | Every altitude ≤ `service_ceiling_ft` | Hard |
| `payload` | `payload_lb` ≤ `max_payload_lb` | Hard |
| `launch_recovery` | §2.2 tolerances hold, and modes are supported by the class | Hard |
| `contingency_reachable` | From every turnpoint, distance flown so far plus the direct distance to the nearest landing site (recovery, `divert` or `emergency_landing`) ≤ `max_range_nm` | Hard |
| `lost_link_consistent` | The referenced point exists, and the required fields for the action are set | Hard |
| `comms_coverage` | Legs or samples outside every LOS coverage radius when no satellite link is in the plan | Informational only in Phase 5 (Q3, accepted) |

**Point-in-polygon works at every latitude and longitude.** Turnpoint projects the geofence and the
test points with a **gnomonic projection** centered on the geofence's center: the normalized mean of
its vertices' unit vectors on the sphere. A gnomonic projection maps every great circle to a
straight line. Geofence edges are great-circle arcs, so in the projected plane the geofence is an
ordinary straight-edged polygon, and the even-odd (ray-casting) rule there gives an exact answer.
Points on an edge count as inside.

- **Why the poles and antimeridian need no special handling.** The test runs on unit vectors and
  projected coordinates, never on raw (lon, lat) differences, so neither ±180° nor a pole is a
  singularity.
- **Why the hemisphere limit.** The gnomonic projection is defined only within 90° of its center.
  That is the reason for the hemisphere limit in §2.5. A point more than 90° from the center is
  outside the geofence by definition.
- **Ellipsoid.** The test uses a spherical earth. Turnpoint's distances stay on the WGS84 geodesic
  (S-005). The difference between a great-circle edge and a geodesic edge is too small to matter
  for containment at the 1 nm sampling interval, and the report says so.
- **Nesting** (§5, `max_envelope`) uses the same projection, centered on the outer geofence: all
  inner vertices inside, and no edge crossings.
- **Source:** J. P. Snyder, *Map Projections — A Working Manual*, USGS Professional Paper 1395
  (1987), gnomonic projection. It is public domain and gets an entry in `SOURCES.md` with the
  implementation. Tests cover a geofence across the antimeridian, a geofence containing the North
  Pole, a geofence containing the South Pole, points on edges and vertices, and a geofence rejected
  by the hemisphere limit, each hand-checked.

## 5. Scenario and scorer

`scenario-format.md` gains an optional `uncrewed` block:

- `vehicle_class_id`: what the tasking specifies.
- `max_envelope`: the envelope the tasking grants, in the same shape as §2.5. The plan's own
  envelope must lie inside it: all vertices inside, no edge crossings, altitude and time nested.
- `delivery_points: list[point]`: each must be visited by a `deliver` turnpoint within
  `OBJECTIVE_TOLERANCE_NM`.
- `launch` and `recovery`: these take the place of `objective.start` and `objective.end` for
  uncrewed scenarios.

`ScoreReport` gains `envelope_checked: bool` and `envelope: EnvelopeReport | None`, plus
`deliveries_made` and `deliveries_required`. The existing axes (terrain, threat, timing) are
unchanged and use the vehicle's cruise speed as `groundspeed_kt`.

**Q2, accepted:** any hard envelope violation scores 0, the same as missing the objective
(decision 0013). The envelope is what a human approves, so a plan that breaks it is not a worse
plan. It is not an approvable plan. The report still lists every violation.

The phase demo is `scenarios/phase5-demo/`: a notional cargo resupply from a launch site to two
delivery points and back. The scenario is a representative vignette using public terrain data
already supported, with every value notional. An agent plans it over MCP, the scorer runs, and
the human viewer shows the route, geofence and contingency points.

## 6. Implementation slices

One slice in review at a time, under the AKS review rule (decision 0019):

1. **Catalog and model.** `VehicleClass` and the catalog file. Plan fields from §2, in memory and
   on the wire (`route-schema.md` updated). Decision 0020 records the v3 model.
2. **Store and MCP.** Migration, the §3 tools, provenance events, and the viewer layer for geofence
   and contingency points.
3. **Envelope checks.** §4, with tests per check, including the boundary cases.
4. **Scenario and demo.** §5 scorer integration, `scenarios/phase5-demo/`, and the Phase 5 row in
   `docs/PLAN.md` marked done.

## 7. Traceability

- **AKS program.** The cargo UAS and the resupply mission come from the CONOPS inputs in umbrella
  `docs/program/program-definition.md` (UC-LOG-01). When the Part 108-based requirements are
  written, each element here traces to one of them, and any mismatch is raised as a gap in this
  file.
- **Phase 7.** The envelope corresponds to what the AOC grants through airspace control measures.
  Mapping §2.5 to AOC-DFO message classes and UCI is Phase 7 work, and it is not pre-empted here.
- **GMNS.** The link-type names in §2.7 come from GMNS. If GMNS adds an airborne relay link type
  (the AKS vision names air-launched UAS relays), §2.7 adds it by amendment.

## Decisions (2026-12-13)

Kevin's answers:

- **Q1. Vehicle values:** approved as in §1.
- **Q2. Envelope breach:** any hard violation scores 0.
- **Q3. Comms coverage:** informational in Phase 5.
- **Q4. Time:** mission-relative minutes in Phase 5. UTC is deferred to Phase 7.
- **Q5. Geometry:** Kevin accepted the Phase 5 restriction reluctantly and noted that handling all
  latitudes and longitudes shouldn't be much work. It isn't, so the restriction is dropped. §4 uses
  a gnomonic projection that works everywhere, and the only limit left is that a geofence must fit
  within a hemisphere.
