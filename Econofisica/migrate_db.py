import sqlite3
import os

db_path = r"C:\Users\DPCT\Documents\Python\CryptoCrazy\Econofisica\econofisica.db"

if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute("ALTER TABLE robots ADD COLUMN ensemble_mode BOOLEAN DEFAULT 0;")
        print("Coluna ensemble_mode adicionada.")
    except sqlite3.OperationalError:
        print("Coluna ensemble_mode já existe.")
        
    try:
        cursor.execute("ALTER TABLE robots ADD COLUMN ensemble_genomes JSON;")
        print("Coluna ensemble_genomes adicionada.")
    except sqlite3.OperationalError:
        print("Coluna ensemble_genomes já existe.")
        
    conn.commit()
    conn.close()
    print("Migração concluída.")
else:
    print("Banco não encontrado no caminho especificado.")
