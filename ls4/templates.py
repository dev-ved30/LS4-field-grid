"""Template campaign: one night of fields, observed every night in alternating dither phases.

The two plans hold the same fields in the same order and differ only in dither phase, so
running them on alternate nights builds i everywhere plus g and z in each field (see
`ls4.config.QUADRANT_BANDS`). Each plan is scheduled on the first night of the campaign
but checked so that, started at evening twilight, it stays within the airmass limit on
every night of the campaign in both phases. The Moon is not a scheduling constraint here,
since one fixed plan cannot avoid it all month; `nights.csv` reports the conflicts instead.
"""

import tempfile
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from astroplan.constraints import AirmassConstraint, AtNightConstraint
from astropy import units as u
from astropy.coordinates import SkyCoord, get_body
from astropy.time import Time

from ls4.config import GRID_CSV, LS4, ROOT, max_airmass, moon_separation_limit
from ls4.export import write_obsplan
from ls4.grid import fresh_db, load_grid_csv
from ls4.scheduler import (night_window, pair_coords, plan_night, science_pointings, validate_pairs,
                           validate_slews)


def with_phase(plan, phase, grid_csv=GRID_CSV):
    """The same plan with every pointing moved to the given dither phase."""
    plan = plan.copy()
    science = science_pointings(plan)
    grid = load_grid_csv(grid_csv).set_index("base_field")
    fields = grid.loc[science["base_field"]]
    initial, dither = pair_coords(fields["ra"].to_numpy(), fields["dec"].to_numpy(), phase)
    pointing = np.where(science["is_dither"], dither.ra.deg, initial.ra.deg), \
        np.where(science["is_dither"], dither.dec.deg, initial.dec.deg)
    plan.loc[science.index, "ra"] = pointing[0]
    plan.loc[science.index, "dec"] = pointing[1]
    plan.loc[science.index, "ra_hr"] = pointing[0] / 15
    plan.loc[science.index, "configuration"] = [str({"dither": bool(d), "phase": phase})
                                                for d in science["is_dither"]]
    validate_pairs(plan)
    validate_slews(plan)
    return plan


def night_report(plans, windows, ref_start):
    """Per campaign night: suggested phase, spare time, airmass, and Moon conflicts."""
    rows = []
    for k, (day, start, end) in enumerate(windows):
        phase = k % 2
        science = science_pointings(plans[phase])
        shift = (start - ref_start).to(u.day)
        times = Time(science["start_time_mjd"].to_numpy(), format="mjd", scale="utc") + shift
        coords = SkyCoord(science["ra"].to_numpy() * u.deg, science["dec"].to_numpy() * u.deg)
        airmass = LS4.altaz(times, coords).secz
        limit = moon_separation_limit(start + (end - start) / 2)
        moon = get_body("moon", times, LS4.location).separation(coords)
        plan_end = Time(pd.to_datetime(science["end time (UTC)"]).max()) + shift
        rows.append({
            "night": f"{day:%Y%m%d}",
            "phase": phase,
            "twilight_start_utc": start.iso[:16],
            "twilight_end_utc": end.iso[:16],
            "night_hours": round((end - start).to_value(u.hour), 2),
            "spare_minutes": round((end - plan_end).to_value(u.minute), 1),
            "max_airmass": round(float(np.max(airmass)), 3),
            "moon_limit_deg": round(limit.to_value(u.deg), 1),
            "moon_conflicts": int((moon < limit).sum()),
            "min_moon_sep_deg": round(float(moon.deg.min()), 1),
        })
    return pd.DataFrame(rows)


def build_campaign(first_night, nights, output_dir, min_dec=-30 * u.deg, check_every=7):
    """Write the two template plans, their .obsplans, the field list, and a nightly report."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    windows = [(day, *night_window(day)) for day in
               (first_night + timedelta(days=k) for k in range(nights))]
    _, ref_start, ref_end = windows[0]
    checks = sorted({*range(check_every, nights, check_every), nights - 1} - {0})
    offsets = [(windows[k][1] - ref_start).to(u.day) for k in checks]
    constraints = [AirmassConstraint(max=max_airmass), AtNightConstraint.twilight_civil()]

    print(f"Template plans for {nights} nights from {first_night}, Dec > {min_dec.to_value(u.deg):g} deg; "
          f"checked on nights {', '.join(windows[k][0].isoformat() for k in checks)}")
    with tempfile.TemporaryDirectory() as tmp:
        # A fresh history: the project database is neither read nor changed.
        db = fresh_db(Path(tmp) / "grid.db")
        phase0 = plan_night(ref_start, ref_end, output_dir / "templates_phase0.csv", db_path=db,
                            phase=0, sole_share=0, min_dec=min_dec, constraints=constraints,
                            repeat_offsets=offsets, both_phases=True)
    phase1 = with_phase(phase0, 1)
    phase1.to_csv(output_dir / "templates_phase1.csv", index=False)
    plans = (phase0, phase1)
    for phase in (0, 1):
        write_obsplan(output_dir / f"templates_phase{phase}.csv", output_dir / f"templates_phase{phase}.obsplan")

    science = science_pointings(phase0)
    grid = load_grid_csv().set_index("base_field")
    fields = grid.loc[science.loc[~science["is_dither"], "base_field"], ["ra", "dec", "l", "b"]]
    fields.rename_axis("field").to_csv(output_dir / "fields.csv")
    report = night_report(plans, windows, ref_start)
    report.to_csv(output_dir / "nights.csv", index=False)
    write_readme(output_dir, first_night, nights, min_dec, fields, report)
    print(f"{len(fields)} fields; max airmass over the campaign {report['max_airmass'].max():.3f}; "
          f"Moon conflicts on {(report['moon_conflicts'] > 0).sum()} of {nights} nights -> {output_dir}")
    return report


def write_readme(output_dir, first_night, nights, min_dec, fields, report):
    last = first_night + timedelta(days=nights - 1)
    moon_nights = report[report["moon_conflicts"] > 0]
    lines = [
        f"# Template campaign, {first_night} to {last}", "",
        f"One night of fields north of Dec {min_dec.to_value(u.deg):g}°, observed every night to build "
        "templates. The two plans hold the same "
        f"{len(fields)} fields in the same order and differ only in dither phase: each gives every field i "
        "plus g on one half and z on the other, and the other phase swaps g and z. Alternate them "
        "(after a lost night, run whichever phase is behind).", "",
        "- `templates_phase0.obsplan`, `templates_phase1.obsplan`: telescope files; start at evening "
        "astronomical twilight.",
        f"- `templates_phase0.csv`, `templates_phase1.csv`: the plans with times for {first_night}. "
        "On later nights every row shifts by the change in twilight time.",
        "- `fields.csv`: the fields.",
        "- `nights.csv`: per night, the suggested phase, minutes left after the plan, the highest "
        "airmass, and pointings closer to the Moon than its phase-scaled limit.", "",
        f"The plans were scheduled on {first_night} with SOLE priority off and checked weekly, in both "
        f"phases, to stay within airmass {max_airmass} through {last} (worst: "
        f"{report['max_airmass'].max():.2f}). They were built on a fresh history, so the project "
        "database is unchanged, and they are outside the production history bootstrap.", "",
    ]
    if len(moon_nights):
        lines.append(f"The Moon is not avoided: {len(moon_nights)} nights have pointings inside its limit "
                     f"(most on {moon_nights.loc[moon_nights['moon_conflicts'].idxmax(), 'night']}, "
                     f"{moon_nights['moon_conflicts'].max()} pointings). See `nights.csv`.")
    else:
        lines.append("No pointing comes inside the Moon limit on any night.")
    where = output_dir.resolve()
    where = where.relative_to(ROOT) if where.is_relative_to(ROOT) else where
    lines += ["", f"Regenerate with `ls4 templates --start {first_night} --nights {nights} "
              f"--min-dec {min_dec.to_value(u.deg):g} --output-dir {where.as_posix()}`."]
    (output_dir / "README.md").write_text("\n".join(lines) + "\n")
