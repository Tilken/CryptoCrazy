import sqlite3
import json
import os

db_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "econofisica.db"))

def check_db():
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        cursor.execute("SELECT count(*) FROM strategy_genomes")
        total = cursor.fetchone()[0]
        print(f"Total de genomas: {total}")
        
        cursor.execute("""
            SELECT g.genome_id, e.symbol, e.timeframe, g.fitness 
            FROM strategy_genomes g 
            JOIN evolution_runs e ON g.evolution_run_id = e.id 
            LIMIT 5
        """)
        joins = cursor.fetchall()
        print("\nAmostra de Genomas:")
        for j in joins:
            print(f"ID: {j[0][:8]}, Ativo: {j[1]}, TF: {j[2]}, Fit: {j[3]}")
            
        conn.close()
    except Exception as e:
        print(f"Erro: {e}")

if __name__ == "__main__":
    check_db()
