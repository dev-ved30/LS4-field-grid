# Template campaign, 2026-12-17 to 2027-01-27

One night of fields north of Dec -30°, observed every night to build templates. The two plans hold the same 122 fields in the same order and differ only in dither phase: each gives every field i plus g on one half and z on the other, and the other phase swaps g and z. Alternate them (after a lost night, run whichever phase is behind).

- `templates_phase0.obsplan`, `templates_phase1.obsplan`: telescope files; start at evening astronomical twilight.
- `templates_phase0.csv`, `templates_phase1.csv`: the plans with times for 2026-12-17. On later nights every row shifts by the change in twilight time.
- `fields.csv`: the fields.
- `nights.csv`: per night, the suggested phase, minutes left after the plan, the highest airmass, and pointings closer to the Moon than its phase-scaled limit.

The plans were scheduled on 2026-12-17 with SOLE priority off and checked weekly, in both phases, to stay within airmass 1.6 through 2027-01-27 (worst: 1.56). They were built on a fresh history, so the project database is unchanged, and they are outside the production history bootstrap.

The Moon is not avoided: 19 nights have pointings inside its limit (most on 20270121, 193 pointings). See `nights.csv`.

Regenerate with `ls4 templates --start 2026-12-17 --nights 42 --min-dec -30 --output-dir plans/templates_20261217`.
