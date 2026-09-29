import sqlite3
import os

db_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "econofisica.db"))

if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # 1. Tabela Pinned Symbols (Asset Manager)
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pinned_symbols (
                symbol TEXT PRIMARY KEY,
                category TEXT DEFAULT 'crypto',
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        print("Tabela pinned_symbols criada/validada.")
        
        # Inserção inicial de populares
        populares = [
            ("BTCUSDT", "crypto"), ("ETHUSDT", "crypto"), ("SOLUSDT", "crypto"),
            ("BNBUSDT", "crypto"), ("XRPUSDT", "crypto"), ("ADAUSDT", "crypto"),
            ("DOGEUSDT", "crypto"), ("AVAXUSDT", "crypto"), ("DOTUSDT", "crypto"),
            ("LINKUSDT", "crypto")
        ]
        cursor.executemany("INSERT OR IGNORE INTO pinned_symbols (symbol, category) VALUES (?, ?);", populares)
        print("Símbolos iniciais inseridos.")
        
    except sqlite3.OperationalError as e:
        print(f"Erro ao criar pinned_symbols: {e}")
        
    conn.commit()
    conn.close()
    print("Migração Tier 4 (Item 21) concluída.")
else:
    print("Banco não encontrado no caminho especificado.")
