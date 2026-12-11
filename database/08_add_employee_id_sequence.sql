-- ============================================================================
-- 08_add_employee_id_sequence.sql
-- Non-destructive migration to add atomic Employee ID sequence generation
-- while preserving all existing EMP-XXXXXX employee IDs and foreign keys.
-- Compatible with MySQL 8+ (local MySQL Workbench and Aiven MySQL).
-- ============================================================================

USE enterprise_hr_oltp;

-- 1. Create the atomic sequence table if it does not already exist
--    (Includes explicit PRIMARY KEY for Aiven sql_require_primary_key compatibility)
CREATE TABLE IF NOT EXISTS EmployeeIdSequence (
    seq_id      BIGINT AUTO_INCREMENT PRIMARY KEY,
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Initialize the sequence at the highest existing numeric EMP-XXXXXX suffix
--    so the next generated ID is MAX_SUFFIX + 1 (e.g., EMP-100001).
--    Safe and idempotent: skipped if Employees has no EMP-* rows or sequence is already seeded.
INSERT INTO EmployeeIdSequence (seq_id)
SELECT max_num
FROM (
    SELECT COALESCE(MAX(CAST(SUBSTRING(employee_id, 5) AS UNSIGNED)), 0) AS max_num
    FROM Employees
    WHERE employee_id REGEXP '^EMP-[0-9]+$'
) AS t
WHERE t.max_num > 0
  AND NOT EXISTS (SELECT 1 FROM EmployeeIdSequence);