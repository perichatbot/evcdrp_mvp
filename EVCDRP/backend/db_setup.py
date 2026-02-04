import sqlite3

DATABASE = 'delivery_data.db'
ADMIN_PASSWORD = '123'

def setup_database():
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    print("Setting up database tables...")

    # 1. Admins Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY,
            hub_name TEXT NOT NULL UNIQUE, 
            location TEXT NOT NULL,
            password TEXT NOT NULL 
        )
    """)
    print("-> Admins table checked/created.")

    # 2. Vehicles Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS vehicles (
            id INTEGER PRIMARY KEY,
            vehicle_number TEXT UNIQUE NOT NULL,
            brand TEXT,
            model TEXT,
            battery_range INTEGER,
            year_of_manufaturing INTEGER,
            hub_name TEXT NOT NULL,
            hub_latitude REAL DEFAULT 0.0,  
            hub_longitude REAL DEFAULT 0.0,
            is_available BOOLEAN DEFAULT TRUE 
        )
    """)
    print("-> Vehicles table checked/created (with Lat/Lon).")

    # 3. Orders Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY,
            customer_name TEXT NOT NULL,
            address TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            load_kg REAL NOT NULL,
            assigned_vehicle TEXT,
            status TEXT DEFAULT 'Pending',
            sequence_order INTEGER DEFAULT 0  
        )
    """)
    print("-> Orders table checked/created (with sequence_order).")
        
    conn.commit()
    conn.close()
    print("\nDatabase setup complete.")

if __name__ == '__main__':
    setup_database()