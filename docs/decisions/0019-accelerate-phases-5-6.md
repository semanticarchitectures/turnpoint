# 0019. Accelerate Phases 5 and 6; first vehicle class and batch scale

- Status: accepted (2026-12-13, by merging Turnpoint #2)
- Date: 2026-12-13

## Context

Decision 0018 added Phases 5–7 for unmanned aircraft, on the AKS baseline dates: Phase 5
Sep–Dec 2027, Phase 6 Jan–Mar 2028, Phase 7 Mar–May 2028. Turnpoint has had no build work since
Phase 3 (2026-09-26) apart from class-airspace import (decision 0017) and the goal revision.

Three things make an earlier start sensible:

- Phases 5 and 6 depend on nothing outside this repo. Phase 5 was blocked only on the choice of
  vehicle classes, and Phase 6 only on the scale target. Kevin settled both on 2026-12-13 (below).
- Under the AKS capacity rule (2026-11-08), Kevin's review time is the limit, not building. AI agents
  have finished phase-sized work in days. Leaving Turnpoint idle until Sep 2027 leaves a component
  with low dependency risk unused while review slots are sometimes free.
- D4 is forecast at risk (2028-08-31 against a 2028-05-31 baseline). If Turnpoint's own work is
  done early, D4 depends only on the cross-component items: the GMNS UCI profile, the shared codec
  package, and the ENCAP console.

Phase 7 cannot move with them. It needs GMNS's MATLAB UCI profile (AKS ADR 0011, milestone M2) and
the shared `sa-codecs` package (AKS ADR 0008), and neither has been started. It also needs the Open
Arsenal UCI schema license recorded in `docs/THIRD_PARTY.md`.

## Decision

Kevin's choices, 2026-12-13:

1. **Build Phases 5 and 6 now.** Forecast: Phase 5 from 2026-12-14 to 2027-02-26, Phase 6 from
   2027-03-01 to 2027-05-28. Phase 7 stays on its baseline slot (Mar–May 2028), gated on GMNS M2
   and `sa-codecs`.
2. **Priority: one review slot, after D1.** Turnpoint work uses one of the roughly three AKS review
   slots, and only when D1 work (the ENSIM Mission 1 realism audit, the ENCAP Phase 2 gate) is not
   using it. If D1 needs the slot, Turnpoint waits and its forecast slips. D1 does not.
3. **First vehicle class: a notional cargo UAS** for resupply, matching the AKS program CONOPS
   (contested logistics for humanitarian assistance; umbrella `docs/program/program-definition.md`).
   It gets an obviously notional identifier (for example `NOTIONAL-CARGO-UAS-A`) and obviously
   notional parametric values, per `AGENTS.md` §2. Other classes (observation, small multirotor)
   are added later, as needed.
4. **Phase 6 scale target: about 100 concurrent plans**, deconflicted deterministically. That is a
   credible theater vignette and quick to test. The design must not rule out larger batches. The
   far-horizon scale stays an AKS vision question.

The AKS baseline dates do not change. The umbrella tracks the new dates as forecasts in
`docs/progress.md`.

## Consequences

- `docs/PLAN.md`: the Phase 5 and 6 rows carry the forecast dates, and the decision 0018 open items
  on vehicle classes and batch size are closed.
- Phase 5 begins with the plan-model v2 spec (vehicles, autonomy envelope, lost-link and contingency
  points, launch and recovery, comms plan). As `AGENTS.md` §4 requires, gaps are listed in the spec
  rather than guessed at. The spec goes to review before any code.
- Phase 6 must add **airspace scoring**. Class airspace is imported (decision 0017), but the scorer
  still reports `airspace_checked = False` (decision 0013), and "deconflicted against airspace"
  needs it.
- The AKS realizable program documentation set was meant to come before Phase 5. Phase 5 now comes
  first, so the cargo UAS class and its mission are drawn from the CONOPS inputs already recorded in
  the umbrella. When the program requirements are written (Part 108 baseline plus military deltas),
  they trace to the Phase 5 model, and any mismatch is raised as a gap.
- Phase 6 needs a performance bound for 100 plans on a laptop-class machine. It is set in the Phase 6
  spec, not here.

## Alternatives considered

- **Phase 5 only.** Rejected: Phase 6 is also self-contained. Leaving it on the 2028 slot would put
  most of the D4 planning work back at the end.
- **All of Phases 5–7 now, including UCI export before GMNS can carry it.** Rejected: it would mean
  either a second UCI implementation (against AKS ADR 0008) or waiting on `sa-codecs` anyway.
- **Turnpoint ahead of D1, or a standing dedicated slot.** Rejected: D1 is at risk, and Turnpoint
  is not on its path.
- **Scale target of 1,000 or 10,000+ plans.** Deferred: it would make Phase 6 harder to test before
  there is any evidence that a larger number is what the demonstration needs.
