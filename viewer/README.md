# viewer/

Minimal MapLibre GL JS web viewer (TypeScript, Vite). Talks only to the
Turnpoint REST API (`src/turnpoint/api`); it has no private access to the
planning core (decision 0003).

## Run

```bash
npm install
npm run dev
```

Then open `http://localhost:5173/?plan=<id>&api=http://127.0.0.1:8123`
with the API running (`turnpoint-api`, or `uvicorn turnpoint.api.app:app`).

Query params:

- `plan` and/or `overlay` and/or `threats` — the plan id, overlay id and/or
  a comma-separated list of threat ids to display; at least one is needed
  to show anything, and any combination may be given together (e.g. a
  route alongside an imported KML/GeoJSON/GPX/FalconView-drawing overlay
  from `docs/specs/plan-model.md`'s `Overlay` model, plus one or more
  notional threats from `docs/PLAN.md` Phase 3). A route renders as a
  blue line with red turnpoint markers, each labeled with its name, plus
  a per-leg label giving distance and true course (from the API's
  already-computed legs, never recomputed client-side); overlay features
  render distinctly by geometry type (amber points, dashed violet lines,
  teal polygons), each labeled with its `name` property when the source
  format set one; each threat renders as a dashed red engagement-radius
  ring plus a MIL-STD-2525 symbol from its `sidc` (a plain marker if it
  has none) with its name labeled underneath, so a notional threat never
  reads as a flight plan or overlay.
- An **uncrewed plan** (one with a `vehicle_class_id`, plan model v3) also
  shows its autonomy envelope as a dashed green outline with a light fill,
  labeled with its altitude block and time window; launch and recovery sites
  as white circles ringed in green; contingency points colored by kind
  (amber loiter, teal divert, red emergency landing); and `deliver`
  turnpoints as larger violet markers. Geofence edges are great-circle arcs
  drawn as straight Mercator lines (display only). Longitudes are unwrapped so
  a geofence across the antimeridian draws as one shape. A geofence that
  contains a pole is drawn as an outline with no fill, and the status line
  says why, because Web Mercator cannot show that area.
- `airspace` — a `lat,lon,radius_nm` spatial query for real FAA class
  airspace (decision 0017), plus `airspace_shapefile_source` (the `.shp`
  filename under `data/`) and `airspace_nasr_cycle` (required, never
  inferred — decision 0011); all three are needed together. Renders as
  filled polygons loosely following real sectional chart convention
  (blue for B/D, magenta for C/E — solid for B/C, dashed for D/E), each
  labeled with its name, class and floor/ceiling (the FAA's raw
  `upper_code`/`lower_code`, e.g. `SFC`/`MSL`, not resolved to a single
  absolute-MSL number — see `docs/specs/aero-data.md` "Open gaps").
- `api` — the API base URL (default `http://127.0.0.1:8123`).
- `tiles` — a tile source name to layer in as a raster basemap from the
  API's `/tiles` endpoint (optional; Phase 1/2 ship no bundled chart
  data, so the map shows just the plan/overlay on a plain background
  without it).
