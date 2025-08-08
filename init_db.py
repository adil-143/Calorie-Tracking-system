# init_db.py
import sqlite3

DB_PATH = 'data.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
    CREATE TABLE IF NOT EXISTS consumption_logs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER DEFAULT 1,
      food_name TEXT,
      calories REAL,
      weight_g REAL,
      timestamp TEXT
    )
    ''')
    conn.commit()
    conn.close()
    print("DB initialized at", DB_PATH)

if __name__ == '__main__':
    init_db()
