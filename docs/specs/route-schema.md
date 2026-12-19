# Route/plan wire schema

JSON Schema for the representation shared by `src/turnpoint/store`,
`src/turnpoint/api`, and `src/turnpoint/mcp_server` — this is what a `Plan`
looks like on the wire (API responses, MCP tool arguments/results) and, with
`id`/`created_at`/`updated_at` stripped, what a bare `Route` looks like for
stateless calculation (`compute_route_legs`). See `docs/specs/plan-model.md`
for the model this schema encodes.

## Turnpoint

```json
{
  "type": "object",
  "properties": {
    "name": {"type": "string", "minLength": 1},
    "lat": {"type": "number", "minimum": -90, "maximum": 90},
    "lon": {"type": "number", "minimum": -180, "maximum": 180},
    "altitude_ft": {"type": ["number", "null"], "default": null},
    "action": {"enum": ["deliver", null], "default": null}
  },
  "required": ["name", "lat", "lon"],
  "additionalProperties": false
}
```

## Leg (response-only; never accepted as input, always computed)

```json
{
  "type": "object",
  "properties": {
    "from_name": {"type": "string"},
    "to_name": {"type": "string"},
    "distance_nm": {"type": "number", "minimum": 0},
    "true_course_deg": {"type": "number", "minimum": 0, "maximum": 360},
    "ete_min": {"type": ["number", "null"]}
  },
  "required": ["from_name", "to_name", "distance_nm", "true_course_deg"],
  "additionalProperties": false
}
```

## Plan

```json
{
  "type": "object",
  "properties": {
    "id": {"type": "string"},
    "name": {"type": "string", "minLength": 1},
    "turnpoints": {
      "type": "array",
      "items": {"$ref": "#/definitions/turnpoint"},
      "minItems": 2
    },
    "created_at": {"type": "string", "format": "date-time"},
    "updated_at": {"type": "string", "format": "date-time"},
    "vehicle_class_id": {"type": ["string", "null"], "pattern": "^NOTIONAL-", "default": null},
    "payload_lb": {"type": ["number", "null"], "minimum": 0, "default": null},
    "launch": {"oneOf": [{"$ref": "#/definitions/site"}, {"type": "null"}], "default": null},
    "recovery": {"oneOf": [{"$ref": "#/definitions/site"}, {"type": "null"}], "default": null},
    "departure_min": {"type": ["number", "null"], "default": null},
    "envelope": {"oneOf": [{"$ref": "#/definitions/envelope"}, {"type": "null"}], "default": null},
    "contingency_points": {"type": "array", "items": {"$ref": "#/definitions/contingency_point"}, "default": []},
    "lost_link": {"oneOf": [{"$ref": "#/definitions/lost_link"}, {"type": "null"}], "default": null},
    "comms_plan": {"type": "array", "items": {"$ref": "#/definitions/comms_link"}, "default": []}
  },
  "required": ["id", "name", "turnpoints", "created_at", "updated_at"],
  "additionalProperties": false
}
```

`id`/`created_at`/`updated_at` are server-assigned; a `POST /plans` or
`create_plan` MCP call accepts only `name` and `turnpoints`.

## Provenance event

```json
{
  "type": "object",
  "properties": {
    "id": {"type": "string"},
    "plan_id": {"type": "string"},
    "actor": {"type": "string", "minLength": 1},
    "tool_call": {"type": "string", "minLength": 1},
    "tool_call_args": {"type": "object"},
    "created_at": {"type": "string", "format": "date-time"},
    "parent_event_id": {"type": ["string", "null"]}
  },
  "required": ["id", "plan_id", "actor", "tool_call", "created_at"],
  "additionalProperties": false
}
```

## Uncrewed plan elements (plan model v3, decision 0020)

Semantics and the rules that relate one element to another are in
[`unmanned-plan-model.md`](unmanned-plan-model.md) §2 and §4. Input is parsed
strictly by `turnpoint.core.uncrewed.*_from_dict`; output is
`dataclasses.asdict`. Altitudes are feet MSL; times are mission minutes after
the scenario epoch T0.

```json
{
  "site": {
    "type": "object",
    "properties": {
      "name": {"type": "string", "minLength": 1},
      "lat": {"type": "number", "minimum": -90, "maximum": 90},
      "lon": {"type": "number", "minimum": -180, "maximum": 180},
      "elevation_ft": {"type": "number"},
      "mode": {"enum": ["vtol", "runway"]}
    },
    "required": ["name", "lat", "lon", "elevation_ft", "mode"],
    "additionalProperties": false
  },
  "envelope": {
    "type": "object",
    "properties": {
      "geofence": {
        "type": "array",
        "items": {"type": "array", "prefixItems": [{"type": "number", "minimum": -90, "maximum": 90}, {"type": "number", "minimum": -180, "maximum": 180}], "minItems": 2, "maxItems": 2},
        "minItems": 4,
        "description": "Closed ring of [lat, lon]; great-circle edges; within a hemisphere"
      },
      "floor_ft": {"type": "number"},
      "ceiling_ft": {"type": "number"},
      "window_start_min": {"type": "number"},
      "window_end_min": {"type": "number"}
    },
    "required": ["geofence", "floor_ft", "ceiling_ft", "window_start_min", "window_end_min"],
    "additionalProperties": false
  },
  "contingency_point": {
    "type": "object",
    "properties": {
      "name": {"type": "string", "minLength": 1},
      "lat": {"type": "number", "minimum": -90, "maximum": 90},
      "lon": {"type": "number", "minimum": -180, "maximum": 180},
      "altitude_ft": {"type": "number"},
      "kind": {"enum": ["loiter", "divert", "emergency_landing"]}
    },
    "required": ["name", "lat", "lon", "altitude_ft", "kind"],
    "additionalProperties": false
  },
  "lost_link": {
    "type": "object",
    "properties": {
      "timeout_s": {"type": "number", "exclusiveMinimum": 0},
      "action": {"enum": ["continue", "loiter_then_return", "proceed_to_point"]},
      "point": {"type": ["string", "null"], "default": null},
      "loiter_min": {"type": ["number", "null"], "exclusiveMinimum": 0, "default": null}
    },
    "required": ["timeout_s", "action"],
    "additionalProperties": false
  },
  "comms_link": {
    "type": "object",
    "properties": {
      "link_type": {"enum": ["GEO_Satellite", "LEO_Satellite", "Line_Of_Sight"]},
      "primary": {"type": "boolean"},
      "ground_station": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "name": {"type": "string", "minLength": 1},
              "lat": {"type": "number", "minimum": -90, "maximum": 90},
              "lon": {"type": "number", "minimum": -180, "maximum": 180}
            },
            "required": ["name", "lat", "lon"],
            "additionalProperties": false
          },
          {"type": "null"}
        ],
        "default": null
      },
      "coverage_radius_nm": {"type": ["number", "null"], "exclusiveMinimum": 0, "default": null}
    },
    "required": ["link_type", "primary"],
    "additionalProperties": false
  }
}
```

Per-action and per-link-type requirements (for example `point` with
`proceed_to_point`, `ground_station` with `Line_Of_Sight`) and "exactly one
primary link" are enforced by the parsers, not expressed in the schema.

## Meta block

Every API and MCP response carries this alongside its payload (see the
shared helper introduced in M2 of `docs/PLAN.md`'s Phase 1 roadmap):

```json
{
  "type": "object",
  "properties": {
    "turnpoint_version": {"type": "string"},
    "datum": {"type": "string", "const": "WGS84"},
    "geodesic_model": {"type": "string"},
    "bearings": {"type": "string", "const": "degrees true"},
    "notice": {"type": "string"}
  },
  "required": ["turnpoint_version", "datum", "notice"]
}
```

## Open gaps

- No schema yet for a `ClearanceReport` (Phase 1 `terrain.terrain_clear`
  output) or tile-service error responses — add when those modules land
  rather than guessing their shape now.
