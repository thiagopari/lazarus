# Requirements: ablation (wave 4a)

The README names four determinism fixes. Wave 3 measured only the queue fix.
An *ablation* is a setup with named fixes off and the rest on. The *upstream
defaults* setup has all four off. Terms follow `bench`.

## R1 Switch

1. WHERE `ABLATE=<name>` is set, `bench.sh <case> <N>` SHALL turn off exactly
   the named fix: `queue` (queue 5 config), `settle` (prep keeps all scans),
   `start` (no paused start / no `--wait-for-subscribers`), `clock` (no final
   `/clock` advance). `ABLATE=upstream` SHALL turn off all four.
2. WHEN `ABLATE` is unset, THE SYSTEM SHALL behave as before.
3. WHEN `ABLATE` is set, THE SYSTEM SHALL write `runs/<case>_abl_<name>/` and a
   band report `reports/<case>_abl_<name>.{md,json}`, and still check the
   fixes that stay on.
4. THE SYSTEM SHALL NOT change the fixed setup or any floor.

## R2 Measurements

1. `queue`, `settle`, `clock`: 3 ROS 1 runs on L101 each.
2. `start`: 3 ROS 2 runs on L101 (the ROS 2 band is reported with the oracle).
3. `upstream`: 3 ROS 1 runs on L101 and 3 on Arena.
4. THE README SHALL show the measured bands only, and say so when a fix buys
   nothing. Claims the data does not support SHALL be removed.
