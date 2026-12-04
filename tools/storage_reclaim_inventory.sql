-- Read-only, explicitly selected AChBot database; MariaDB 10.6+.
-- Run with separately authorized operator metadata access (PROCESS for
-- InnoDB information_schema). No runtime privilege or DDL is required.
SELECT
    t.TABLE_SCHEMA AS selected_schema,
    t.TABLE_NAME,
    t.ENGINE,
    t.TABLE_ROWS AS estimated_rows,
    t.DATA_LENGTH,
    t.INDEX_LENGTH,
    t.DATA_FREE AS estimated_free_bytes,
    i.SPACE AS tablespace_id,
    s.FILE_SIZE,
    s.ALLOCATED_SIZE,
    s.FILENAME,
    CASE
        WHEN t.ENGINE <> 'InnoDB' THEN 'engine_review'
        WHEN EXISTS (
            SELECT 1 FROM information_schema.PARTITIONS p
            WHERE p.TABLE_SCHEMA=t.TABLE_SCHEMA AND p.TABLE_NAME=t.TABLE_NAME
                AND p.PARTITION_NAME IS NOT NULL
        ) THEN 'partition_review'
        WHEN i.SPACE=0 THEN 'shared_system'
        WHEN i.SPACE>0 AND s.FILENAME IS NOT NULL THEN 'file_per_table'
        ELSE 'unconfirmed'
    END AS layout
FROM information_schema.TABLES t
LEFT JOIN information_schema.INNODB_SYS_TABLES i
    ON BINARY i.NAME=BINARY CONCAT(t.TABLE_SCHEMA,'/',t.TABLE_NAME)
LEFT JOIN information_schema.INNODB_SYS_TABLESPACES s
    ON s.SPACE=i.SPACE
WHERE t.TABLE_SCHEMA=DATABASE() AND t.TABLE_TYPE='BASE TABLE'
ORDER BY t.TABLE_NAME;
