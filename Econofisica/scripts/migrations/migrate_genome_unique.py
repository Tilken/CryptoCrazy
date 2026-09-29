"""
One-shot migration: enforce UNIQUE (evolution_run_id, genome_id) on strategy_genomes.

SEC-06 fix (2026-04-16). Before shipping a build with the new unique index
declared in models.py, run this script on the existing SQLite file so the
index can be created without failing on pre-existing duplicates.

Usage:
    python migrate_genome_unique.py            # report duplicates, create index
    python migrate_genome_unique.py --dry-run  # report only, no writes
    python migrate_genome_unique.py --dedupe   # delete older duplicates, then index

Safety:
    - Default: report duplicates and abort if any exist (no data loss)
    - --dedupe: keeps the row with the highest `id` (most recent), deletes older
    - Always shows a summary before any destructive action
"""
import argparse
import sqlite3
import sys
from pathlib import Path

DB_PATH = (Path(__file__).parent.parent.parent / "econofisica.db").resolve()
INDEX_NAME = "ix_genomes_run_genome_id_unique"
INDEX_SQL = (
    f"CREATE UNIQUE INDEX IF NOT EXISTS {INDEX_NAME} "
    f"ON strategy_genomes (evolution_run_id, genome_id)"
)


def find_duplicates(con: sqlite3.Connection) -> list[tuple]:
    cur = con.execute(
        """
        SELECT evolution_run_id, genome_id, COUNT(*) as n
        FROM strategy_genomes
        GROUP BY evolution_run_id, genome_id
        HAVING n > 1
        ORDER BY n DESC
        """
    )
    return cur.fetchall()


def index_exists(con: sqlite3.Connection) -> bool:
    cur = con.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND name=?",
        (INDEX_NAME,),
    )
    return cur.fetchone() is not None


def dedupe_keep_newest(con: sqlite3.Connection) -> int:
    """For each duplicate group, keep the row with the max id; delete the rest."""
    cur = con.execute(
        """
        DELETE FROM strategy_genomes
        WHERE id NOT IN (
            SELECT MAX(id)
            FROM strategy_genomes
            GROUP BY evolution_run_id, genome_id
        )
        """
    )
    con.commit()
    return cur.rowcount


def main():
    parser = argparse.ArgumentParser(description="SEC-06: enforce UNIQUE (run_id, genome_id)")
    parser.add_argument("--dry-run", action="store_true", help="Report only, no writes")
    parser.add_argument("--dedupe", action="store_true", help="Delete older duplicates")
    parser.add_argument("--db", default=str(DB_PATH), help="Path to SQLite DB")
    args = parser.parse_args()

    if not Path(args.db).exists():
        print(f"[skip] DB not found at {args.db} — nothing to migrate.")
        return 0

    con = sqlite3.connect(args.db)
    try:
        if index_exists(con):
            print(f"[ok] Index {INDEX_NAME!r} already exists. Nothing to do.")
            return 0

        dupes = find_duplicates(con)
        if dupes:
            print(f"[warn] Found {len(dupes)} duplicate (run_id, genome_id) groups:")
            for run_id, gid, n in dupes[:20]:
                print(f"  - run={run_id} genome={gid}: {n} rows")
            if len(dupes) > 20:
                print(f"  ... and {len(dupes) - 20} more")

            if args.dry_run:
                print("[dry-run] Not modifying DB. Use --dedupe to remove older duplicates.")
                return 0

            if not args.dedupe:
                print(
                    "\n[abort] Duplicates exist. Re-run with --dedupe to keep newest and "
                    "delete older rows (non-destructive-looking but IRREVERSIBLE)."
                )
                return 2

            n_deleted = dedupe_keep_newest(con)
            print(f"[ok] Deleted {n_deleted} older duplicate row(s).")

        if args.dry_run:
            print("[dry-run] Would CREATE UNIQUE INDEX now.")
            return 0

        con.execute(INDEX_SQL)
        con.commit()
        print(f"[ok] Created unique index {INDEX_NAME}.")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
