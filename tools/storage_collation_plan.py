#!/usr/bin/env python3
"""Print the reviewed collation-only transition; no database connection.

Both v0.12.5 (after the #251 additions) and v0.12.6 have these same three
legacy tables. Apply only to a verified, backed-up, quiescent installation.
"""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
CHARSET = "utf8mb4"
COLLATION = "utf8mb4_unicode_ci"


def statements(database: str) -> list[str]:
    if not re.fullmatch(r"[A-Za-z0-9_$-]{1,64}", database):
        raise ValueError("invalid database identifier")
    source = (ROOT / "database/current-schema.sql").read_text()
    default = f"DEFAULT CHARACTER SET {CHARSET} COLLATE {COLLATION}"
    result = [f"ALTER DATABASE \x60{database}\x60 {default};"]
    # Only the actual old general_ci character columns need modification.
    # bc_messages contains only numeric/time columns; change its default.
    for table, fields in (
        ("add_link", ("remark", "token")),
        ("bc_jobs", ("action", "new_text", "new_html")),
        ("bc_messages", ()),
    ):
        match = re.search(r"^CREATE TABLE \x60" + table + r"\x60 \(\n(.*?)^\) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;", source, re.M | re.S)
        if not match:
            raise ValueError("canonical collation missing: " + table)
        clauses = [default]
        for field in fields:
            column = re.search(r"^  (\x60" + field + r"\x60) (.+),$", match[1], re.M)
            if not column:
                raise ValueError("canonical column missing: " + table + "." + field)
            name, definition = column.groups()
            if " CHARACTER SET " not in definition:
                data_type = re.match(r"(varchar\(\d+\)|enum\([^)]*\)|mediumtext|text)( .+)", definition)
                if not data_type:
                    raise ValueError("unsupported character column: " + table + "." + field)
                definition = f"{data_type[1]} CHARACTER SET {CHARSET} COLLATE {COLLATION}{data_type[2]}"
            clauses.append(f"MODIFY COLUMN {name} {definition}")
        result.append(f"ALTER TABLE \x60{database}\x60.\x60{table}\x60 " + ", ".join(clauses) + ";")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    args = parser.parse_args()
    print("-- Review only; apply separately to the verified selected database.")
    print("\n\n".join(statements(args.database)))
