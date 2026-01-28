#!/usr/bin/env python3
"""
Migration script to add user tracking columns to existing database
"""

import os
import sys
from datetime import datetime

# Add current directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db, Tissue_Images
from sqlalchemy import text

def migrate_database():
    """Add new columns to existing database"""
    with app.app_context():
        try:
            # Check if columns already exist
            inspector = db.inspect(db.engine)
            columns = [col['name'] for col in inspector.get_columns('tissue__images')]
            
            print(f"Existing columns: {columns}")
            
            # Use connection for executing SQL statements
            with db.engine.connect() as conn:
                # Add user_id column if it doesn't exist
                if 'user_id' not in columns:
                    print("Adding user_id column...")
                    conn.execute(text('ALTER TABLE tissue__images ADD COLUMN user_id INTEGER'))
                    conn.commit()
                    print("✓ user_id column added")
                else:
                    print("user_id column already exists")
                
                # Add created_by column if it doesn't exist
                if 'created_by' not in columns:
                    print("Adding created_by column...")
                    conn.execute(text("ALTER TABLE tissue__images ADD COLUMN created_by VARCHAR(100) DEFAULT 'system'"))
                    conn.commit()
                    print("✓ created_by column added")
                else:
                    print("created_by column already exists")
                
                # Add created_at column if it doesn't exist
                if 'created_at' not in columns:
                    print("Adding created_at column...")
                    conn.execute(text('ALTER TABLE tissue__images ADD COLUMN created_at DATETIME'))
                    conn.commit()
                    print("✓ created_at column added")
                    
                    # Set created_at for existing records
                    print("Setting created_at for existing records...")
                    result = conn.execute(text(
                        "UPDATE tissue__images SET created_at = datetime('now') WHERE created_at IS NULL"
                    ))
                    conn.commit()
                    print(f"✓ created_at populated for {result.rowcount} existing records")
                else:
                    print("created_at column already exists")

                if 'data_type' not in columns:
                    print("Adding data_type column...")
                    conn.execute(text("ALTER TABLE tissue__images ADD COLUMN data_type VARCHAR(100) DEFAULT 'RAW'"))
                    conn.commit()
                    print("✓ data_type column added")
                else:
                    print("data_type column already exists")
                
                # Update any existing records that have NULL created_by
                print("Updating NULL created_by values...")
                result = conn.execute(text(
                    "UPDATE tissue__images SET created_by = 'system' WHERE created_by IS NULL"
                ))
                conn.commit()
                print(f"✓ Updated {result.rowcount} records with created_by = 'system'")
            
            print("\n=== Migration completed successfully ===")
            
        except Exception as e:
            print(f"Migration failed: {e}")
            raise

def verify_migration():
    """Verify the migration was successful"""
    with app.app_context():
        try:
            # Test that we can query with new columns
            sample_record = Tissue_Images.query.first()
            if sample_record:
                print(f"Sample record:")
                print(f"  ID: {sample_record.unique_id}")
                print(f"  Sample ID: {sample_record.sample_id}")
                print(f"  User ID: {getattr(sample_record, 'user_id', 'N/A')}")
                print(f"  Created by: {getattr(sample_record, 'created_by', 'N/A')}")
                print(f"  Created at: {getattr(sample_record, 'created_at', 'N/A')}")
            
            # Count records
            total_records = Tissue_Images.query.count()
            print(f"\nTotal records: {total_records}")
            
            # Check column statistics using raw SQL since model might not be updated yet
            with db.engine.connect() as conn:
                result = conn.execute(text(
                    "SELECT COUNT(*) as count FROM tissue__images WHERE created_by = 'system'"
                ))
                system_records = result.scalar()
                print(f"Records created by system: {system_records}")
            
            print("\n=== Verification completed ===")
            
        except Exception as e:
            print(f"Verification failed: {e}")
            # Print more detailed error info
            import traceback
            traceback.print_exc()

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--verify':
        verify_migration()
    else:
        print("=== Starting Database Migration ===")
        migrate_database()
        print("\n=== Running Verification ===")
        verify_migration()