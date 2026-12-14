-- A card counts the forecasts it answered, beside the trades it made.
--
-- A forecast card acts by answering at each decision instant of its window, never by trading,
-- so its `n_trades` is nought whatever it did, and every predicate that read a card that
-- traded as one that acted — the trials a search correction counts, the cards a budget is
-- struck from — would read a forecast search as one that never ran. The column holds the
-- scored origins the card answered. A row written before this migration holds 0, which reads
-- back as a card that answered none, which is what every one of them was. A forecast card's
-- `venue_model` holds `'{}'`, since it fills nothing, and reads back as none.
ALTER TABLE cards ADD COLUMN n_forecasts INTEGER NOT NULL DEFAULT 0;
