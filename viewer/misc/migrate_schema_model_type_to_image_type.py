#!/home/labuser/miniconda3/envs/torchenv/bin/python
"""
Database Migration Script: model_type (int) → image_type (string)
Converts AvailableImage and Annotation tables from old schema to new schema
"""
import sys
import os

# Add the viewer directory (parent) to Python path
viewer_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, viewer_dir)

from app import app, db

def convert_model_type_to_image_type(model_type):
    """Convert old model_type integer to new image_type string"""
    if model_type == 1:
        return 'IR+VIS'
    else:
        return 'IR'

def migrate_database_schema():
    """
    Migrate database from model_type to image_type
    This will:
    1. Add image_type column to available_image table
    2. Populate image_type from model_type
    3. Add image_type column to annotation table
    4. Populate image_type from image_model_type
    """
    print("=" * 80)
    print("DATABASE SCHEMA MIGRATION: model_type → image_type")
    print("=" * 80)
    
    try:
        # Check if migration is needed
        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        
        # Check AvailableImage table
        available_image_columns = [col['name'] for col in inspector.get_columns('available_image')]
        available_image_needs_migration = 'image_type' not in available_image_columns
        
        # Check Annotation table
        annotation_columns = [col['name'] for col in inspector.get_columns('annotation')]
        annotation_needs_migration = 'image_type' not in annotation_columns
        
        if not available_image_needs_migration and not annotation_needs_migration:
            print("✓ Database already migrated - no changes needed")
            return 0
        
        print(f"\nMigration needed:")
        print(f"  - available_image table: {'YES' if available_image_needs_migration else 'NO'}")
        print(f"  - annotation table: {'YES' if annotation_needs_migration else 'NO'}")
        
        # Migrate available_image table
        if available_image_needs_migration:
            print("\n→ Migrating available_image table...")
            
            # Add image_type column
            with db.engine.connect() as conn:
                conn.execute(text("ALTER TABLE available_image ADD COLUMN image_type VARCHAR(50)"))
                conn.commit()
            print("  ✓ Added image_type column")
            
            # Populate image_type from model_type
            with db.engine.connect() as conn:
                # Get all records
                result = conn.execute(text("SELECT id, model_type FROM available_image"))
                records = result.fetchall()
                
                print(f"  → Converting {len(records)} records...")
                for record in records:
                    record_id = record[0]
                    old_model_type = record[1]
                    new_image_type = convert_model_type_to_image_type(old_model_type)
                    
                    conn.execute(
                        text("UPDATE available_image SET image_type = :image_type WHERE id = :id"),
                        {"image_type": new_image_type, "id": record_id}
                    )
                
                conn.commit()
            print(f"  ✓ Converted {len(records)} records")
            
            # Make image_type NOT NULL
            with db.engine.connect() as conn:
                # SQLite doesn't support ALTER COLUMN, so we need to recreate table
                print("  → Making image_type NOT NULL...")
                conn.execute(text("""
                    CREATE TABLE available_image_new (
                        id INTEGER PRIMARY KEY,
                        name VARCHAR(200) NOT NULL UNIQUE,
                        resolution VARCHAR(50) NOT NULL,
                        image_type VARCHAR(50) NOT NULL,
                        added_at DATETIME NOT NULL,
                        is_active BOOLEAN NOT NULL
                    )
                """))
                
                conn.execute(text("""
                    INSERT INTO available_image_new (id, name, resolution, image_type, added_at, is_active)
                    SELECT id, name, resolution, image_type, added_at, is_active
                    FROM available_image
                """))
                
                conn.execute(text("DROP TABLE available_image"))
                conn.execute(text("ALTER TABLE available_image_new RENAME TO available_image"))
                
                # Recreate index
                conn.execute(text("CREATE UNIQUE INDEX ix_available_image_name ON available_image (name)"))
                
                conn.commit()
            print("  ✓ Schema updated")
        
        # Migrate annotation table
        if annotation_needs_migration:
            print("\n→ Migrating annotation table...")
            
            # Add image_type column
            with db.engine.connect() as conn:
                conn.execute(text("ALTER TABLE annotation ADD COLUMN image_type VARCHAR(50)"))
                conn.commit()
            print("  ✓ Added image_type column")
            
            # Populate image_type from image_model_type
            with db.engine.connect() as conn:
                # Get all records
                result = conn.execute(text("SELECT id, image_model_type FROM annotation"))
                records = result.fetchall()
                
                print(f"  → Converting {len(records)} records...")
                for record in records:
                    record_id = record[0]
                    old_model_type = record[1]
                    new_image_type = convert_model_type_to_image_type(old_model_type)
                    
                    conn.execute(
                        text("UPDATE annotation SET image_type = :image_type WHERE id = :id"),
                        {"image_type": new_image_type, "id": record_id}
                    )
                
                conn.commit()
            print(f"  ✓ Converted {len(records)} records")
            
            # Make image_type NOT NULL and drop image_model_type
            with db.engine.connect() as conn:
                print("  → Updating schema...")
                conn.execute(text("""
                    CREATE TABLE annotation_new (
                        id INTEGER PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        image_id VARCHAR(200) NOT NULL,
                        image_type VARCHAR(50) NOT NULL DEFAULT 'IR',
                        annotation_data TEXT NOT NULL,
                        created_at DATETIME,
                        updated_at DATETIME,
                        FOREIGN KEY(user_id) REFERENCES user (id)
                    )
                """))
                
                conn.execute(text("""
                    INSERT INTO annotation_new (id, user_id, image_id, image_type, annotation_data, created_at, updated_at)
                    SELECT id, user_id, image_id, image_type, annotation_data, created_at, updated_at
                    FROM annotation
                """))
                
                conn.execute(text("DROP TABLE annotation"))
                conn.execute(text("ALTER TABLE annotation_new RENAME TO annotation"))
                
                conn.commit()
            print("  ✓ Schema updated")
        
        print("\n" + "=" * 80)
        print("✓ MIGRATION COMPLETE")
        print("=" * 80)
        print("\nNext steps:")
        print("1. Test the viewer application")
        print("2. Verify annotations load correctly")
        print("3. Run reinitialize_available_images.py to scan viewer/files")
        return 0
        
    except Exception as e:
        print(f"\n✗ Migration failed: {e}")
        import traceback
        traceback.print_exc()
        return 1

def main():
    """Main entry point"""
    print("\n⚠  This script will migrate your database schema.")
    print("   IMPORTANT: Back up your database before proceeding!\n")
    
    response = input("Continue? (yes/no): ")
    if response.lower() not in ['yes', 'y']:
        print("Aborted.")
        return 1
    
    with app.app_context():
        return migrate_database_schema()

if __name__ == '__main__':
    sys.exit(main())
