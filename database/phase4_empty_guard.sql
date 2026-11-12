-- Stop the batch before any permanent DDL if supplychain has existing tables.
-- Without --force, the MySQL batch client stops at the first SQL error.
USE supplychain;
CREATE TEMPORARY TABLE _scfm_empty_guard (
    table_count INT NOT NULL CHECK (table_count = 0)
);
INSERT INTO _scfm_empty_guard
SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE();
DROP TEMPORARY TABLE _scfm_empty_guard;
