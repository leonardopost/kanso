-- A replayed card records the runner that built its run, the program it ran and what under.
--
-- A card that ran keeps its measurement (`0014_card_measurement.sql`), and the measurement
-- names the criteria version that scored it. That is the package's version and a digest of
-- the criteria library, which two development builds of one version share, so it does not
-- say which code produced the run: measured on a live store, 24 of 331 pairs of cards of one
-- program under one criteria version and one reading held runs that differed. A row here
-- says that the card `card_id` was replayed by the runner `runner` (`kanso.rerun.runner`)
-- under its run's four pins, the reading `measured_under` (`kanso.research.loop.Setup`) and a
-- turn `slots` cards wide, and that its `strategy.py` was the program `program`
-- (`kanso.rerun.fingerprint`). A later card of that program under the same pins, reading and
-- runner may be judged on the run the card stored without replaying it, and the card read is
-- this one, whose wall, memory and digest are a backtest's. A row is written only by a card
-- that ran its backtest to a result, and never by one judged on a stored run, so no row
-- vouches for a run its own card did not build. A card recorded before this migration has
-- none, and no card is judged on its run. `card_id` names a card and declares no foreign key into
-- `cards`: migrations run with foreign keys on, and a migration that rebuilds `cards` as
-- `0005_redundant_cards.sql` and `0015_runner_up_cards.sql` did would fail on the first row
-- here; a card is never deleted, so the name it carries never dangles.
CREATE TABLE measured_by (
    card_id          INTEGER NOT NULL PRIMARY KEY,
    hyp_id           TEXT    NOT NULL REFERENCES hypotheses (hyp_id),
    hypothesis_sha   TEXT    NOT NULL,
    snapshot_id      TEXT    NOT NULL,
    criteria_version TEXT    NOT NULL,
    measured_under   TEXT    NOT NULL,
    runner           TEXT    NOT NULL,
    program          TEXT    NOT NULL,
    slots            INTEGER NOT NULL,
    created_at       TEXT    NOT NULL
);
CREATE INDEX measured_by_program ON measured_by (
    hyp_id, hypothesis_sha, snapshot_id, criteria_version, measured_under, runner, program
);
