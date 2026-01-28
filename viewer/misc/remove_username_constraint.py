#!/usr/bin/env python3
"""
Remove username uniqueness constraint from User model
"""
import sqlite3
import shutil
from datetime import datetime

DB_PATH = 'instance/tissue_images.db'

def migrate():
    # Backup database
    backup_path = f"{DB_PATH}.backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    shutil.copy2(DB_PATH, backup_path)
    print(f"✓ Created backup: {backup_path}")
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    try:
        # Check current schema
        cursor.execute("PRAGMA table_info(user)")
        columns = cursor.fetchall()
        print("\nCurrent user table schema:")
        for col in columns:
            print(f"  {col}")
        
        # Create new table without username unique constraint
        print("\n✓ Creating new user table without username constraint...")
        cursor.execute("""
            CREATE TABLE user_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                password TEXT,
                role TEXT NOT NULL,
                firebase_uid TEXT UNIQUE,
                email TEXT UNIQUE
            )
        """)
        
        # Copy data
        print("✓ Copying user data...")
        cursor.execute("""
            INSERT INTO user_new (id, username, password, role, firebase_uid, email)
            SELECT id, username, password, role, firebase_uid, email
            FROM user
        """)
        
        # Drop old table and rename new one
        print("✓ Replacing old table...")
        cursor.execute("DROP TABLE user")
        cursor.execute("ALTER TABLE user_new RENAME TO user")
        
        conn.commit()
        print("\n✓ Migration completed successfully!")
        
        # Show final schema
        cursor.execute("PRAGMA table_info(user)")
        columns = cursor.fetchall()
        print("\nNew user table schema:")
        for col in columns:
            print(f"  {col}")
        
    except Exception as e:
        print(f"\n✗ Migration failed: {e}")
        conn.rollback()
        raise
    finally:
        conn.close()

if __name__ == '__main__':
    migrate()
