-- Apply with a migration/admin account to an existing Phase 3 schema.
-- Fresh CREATE scripts already include this change. Existing values survive.
-- NULL means unmeasured HTTP response bytes; it does not mean an empty file.
USE supplychain;
ALTER TABLE source_files
    MODIFY COLUMN response_size_bytes BIGINT UNSIGNED NULL;
