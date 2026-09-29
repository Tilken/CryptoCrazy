"""
Script de migracao: cria indexes compostos e ativa WAL mode.
Seguro para rodar em DB existente (usa IF NOT EXISTS).

Uso: python migrate_indexes.py
"""
import sqlite3
import os

DB_PATH = os.environ.get(
    "DB_PATH",
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "econofisica.db")),
)


def migrate(db_path: str):
    if not os.path.exists(db_path):
        print(f"DB nao encontrado: {db_path}")
        return

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # WAL mode
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute("PRAGMA busy_timeout=5000")

    indexes = [
        "CREATE INDEX IF NOT EXISTS ix_klines_sym_ts ON klines_base_5m(symbol, timestamp)",
        "CREATE INDEX IF NOT EXISTS ix_trades_robot_status ON trades(robot_id, status)",
        "CREATE INDEX IF NOT EXISTS ix_trades_symbol_entry ON trades(symbol, entry_time)",
        "CREATE INDEX IF NOT EXISTS ix_logs_robot_ts ON robot_logs(robot_id, timestamp)",
        "CREATE INDEX IF NOT EXISTS ix_genomes_evo_fitness ON strategy_genomes(evolution_run_id, fitness)",
        "CREATE INDEX IF NOT EXISTS ix_robots_symbol ON robots(symbol)",
        "CREATE INDEX IF NOT EXISTS ix_robots_status ON robots(status)",
    ]

    for sql in indexes:
        try:
            cur.execute(sql)
            idx_name = sql.split("IF NOT EXISTS ")[1].split(" ON")[0]
            print(f"  OK: {idx_name}")
        except Exception as e:
            print(f"  SKIP: {sql[:60]}... ({e})")

    conn.commit()

    # Verificar
    cur.execute("SELECT name FROM sqlite_master WHERE type='index' ORDER BY name")
    print(f"\nIndexes ativos: {[r[0] for r in cur.fetchall()]}")
    print(f"Journal mode: {cur.execute('PRAGMA journal_mode').fetchone()[0]}")

    conn.close()
    print(f"\nMigracao concluida: {db_path}")


if __name__ == "__main__":
    migrate(DB_PATH)
