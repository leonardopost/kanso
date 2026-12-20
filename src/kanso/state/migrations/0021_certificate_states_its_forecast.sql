-- A forecast's certificate states what its hold-out showed, and the row says so too.
--
-- The certificates table is the index `cert show`, composition and the stall's repeat check read
-- a certificate back from, column by column, as the document it was written from. A forecast's
-- certificate carries `forecast` -- the skill on the certification window, each horizon's, the
-- test that judged it with every p of its ladder, its power and its family's table -- and never a
-- number per origin. The column holds the report as JSON; a row written before this migration
-- holds NULL, as a trading certificate's does. A forecast's `venue_model` holds '{}', since it
-- fills nothing, and reads back as none.
ALTER TABLE certificates ADD COLUMN forecast TEXT;
