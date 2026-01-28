"""
Database migration script to add Firebase authentication columns
Run this script to update existing database with Firebase support
"""

import sqlite3
import sys
import os

def migrate_database(db_path='instance/tissue_images.db'):
    """Add Firebase authentication columns to User table"""
    
    if not os.path.exists(db_path):
        print(f"Database not found at {db_path}")
        print("If you're starting fresh, no migration needed.")
        return True
    
    try:
        # Backup database first
        backup_path = db_path + '.backup'
        import shutil
        shutil.copy2(db_path, backup_path)
        print(f"✓ Created backup at {backup_path}")
        
        # Connect to database
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Check if columns already exist
        cursor.execute("PRAGMA table_info(user)")
        columns = [row[1] for row in cursor.fetchall()]
        
        migrations_needed = []
        
        if 'firebase_uid' not in columns:
            migrations_needed.append(('firebase_uid', 'VARCHAR(128)'))
        
        if 'email' not in columns:
            migrations_needed.append(('email', 'VARCHAR(120)'))
        
        if not migrations_needed:
            print("✓ Database is already up to date!")
            conn.close()
            return True
        
        # Add missing columns
        for column_name, column_type in migrations_needed:
            try:
                cursor.execute(f"ALTER TABLE user ADD COLUMN {column_name} {column_type}")
                print(f"✓ Added column: {column_name}")
            except sqlite3.OperationalError as e:
                if 'duplicate column name' in str(e).lower():
                    print(f"  Column {column_name} already exists")
                else:
                    raise
        
        # Create indices for better performance
        try:
            cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_user_firebase_uid ON user(firebase_uid)")
            print("✓ Created index on firebase_uid")
        except sqlite3.OperationalError:
            print("  Index on firebase_uid already exists")
        
        try:
            cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_user_email ON user(email)")
            print("✓ Created index on email")
        except sqlite3.OperationalError:
            print("  Index on email already exists")
        
        # Commit changes
        conn.commit()
        conn.close()
        
        print("\n✓ Database migration completed successfully!")
        print(f"  Backup saved at: {backup_path}")
        return True
        
    except Exception as e:
        print(f"\n✗ Migration failed: {str(e)}")
        print(f"  Database backup available at: {backup_path}")
        return False

if __name__ == '__main__':
    print("=" * 60)
    print("Firebase Authentication Database Migration")
    print("=" * 60)
    print()
    
    # Allow custom database path
    db_path = sys.argv[1] if len(sys.argv) > 1 else 'instance/tissue_images.db'
    
    print(f"Migrating database: {db_path}")
    print()
    
    success = migrate_database(db_path)
    
    if success:
        print("\nYou can now use Firebase authentication!")
        print("Next steps:")
        print("  1. Copy firebase_config.py.example to firebase_config.py")
        print("  2. Configure your Firebase credentials")
        print("  3. Restart your application")
        sys.exit(0)
    else:
        print("\nMigration failed. Please check the error messages above.")
        sys.exit(1)
