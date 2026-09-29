import sqlite3
import os

DB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "econofisica.db"))

def fix_db():
    print(f"Conectando em {DB_PATH}...")
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # 1. Limpa zumbis
    c.execute("UPDATE evolution_runs SET status='error' WHERE status='running' AND generations_done=0")
    print(f"Evoluções travadas marcadas como erro: {c.rowcount}")
    
    # 2. Cria Índice Crítico (Otimização NumPy de 2 anos de dados)
    print("Criando índice composto (pode levar alguns segundos se houver muitos dados)...")
    c.execute("CREATE INDEX IF NOT EXISTS idx_klines_sym_ts ON klines_base_5m (symbol, timestamp)")
    
    conn.commit()
    conn.close()
    print("Banco de dados otimizado e limpo!")

if __name__ == "__main__":
    fix_db()
