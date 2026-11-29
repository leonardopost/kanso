-- A stored run records the runner that built it, for the strategy, pins and reading it ran under.
--
-- A card that ran keeps its measurement (`0014_card_measurement.sql`), and the measurement
-- names the criteria version that scored it. That is the package's version and a digest of
-- the criteria library, which two development builds of one version share, so it does not
-- say which code produced the run: measured on a live store, 24 of 331 pairs of cards of one
-- program under one criteria version and one reading held runs that differed. A row here
-- says that the runner `runner` (`kanso.research.rerun.runner`) ran the bytes
-- `strategy_sha` under the four pins and the reading `measured_under`
-- (`kanso.research.loop.Setup`) and stored the run the blob `measured_sha` holds, so a later
-- card of the same program under the same pins, reading and runner may be judged on that
-- run without replaying it. A row is keyed as a signature is, by the strategy under its pins
-- and its reading, and by the runner beside them, and not by the blob: two strategies whose
-- runs are one blob under one reading are no evidence of what either runs under another. A
-- measurement stored before this migration has none, and no card is judged on it.
CREATE TABLE measured_by (
    strategy_sha     TEXT NOT NULL REFERENCES blobs (sha),
    hyp_id           TEXT NOT NULL REFERENCES hypotheses (hyp_id),
    hypothesis_sha   TEXT NOT NULL,
    snapshot_id      TEXT NOT NULL,
    criteria_version TEXT NOT NULL,
    measured_under   TEXT NOT NULL,
    runner           TEXT NOT NULL,
    measured_sha     TEXT NOT NULL REFERENCES blobs (sha),
    created_at       TEXT NOT NULL,
    PRIMARY KEY (strategy_sha, hypothesis_sha, snapshot_id, criteria_version, measured_under, runner)
);
CREATE INDEX measured_by_pins ON measured_by (
    hyp_id, hypothesis_sha, snapshot_id, criteria_version, measured_under, runner
);
