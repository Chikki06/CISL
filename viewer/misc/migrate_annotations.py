"""
Database migration script to add Annotation table
Run this script to update existing database with annotation support
"""

import sqlite3
import sys
import os

def migrate_database(db_path='instance/tissue_images.db'):
    """Add Annotation table to database"""
    
    if not os.path.exists(db_path):
        print(f"Database not found at {db_path}")
        print("If you're starting fresh, no migration needed.")
        return True
    
    try:
        # Backup database first
        backup_path = db_path + '.backup_annotations'
        import shutil
        shutil.copy2(db_path, backup_path)
        print(f"✓ Created backup at {backup_path}")
        
        # Connect to database
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Check if annotation table already exists
        cursor.execute("""
            SELECT name FROM sqlite_master 
            WHERE type='table' AND name='annotation'
        """)
        
        if cursor.fetchone():
            print("✓ Annotation table already exists!")
            conn.close()
            return True
        
        # Create annotation table
        cursor.execute("""
            CREATE TABLE annotation (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                image_id VARCHAR(200) NOT NULL,
                image_model_type INTEGER NOT NULL DEFAULT 0,
                annotation_data TEXT NOT NULL,
                created_at DATETIME,
                updated_at DATETIME,
                FOREIGN KEY (user_id) REFERENCES user(id)
            )
        """)
        print("✓ Created annotation table")
        
        # Create indexes for better performance
        cursor.execute("""
            CREATE INDEX idx_annotation_user_id 
            ON annotation(user_id)
        """)
        print("✓ Created index on user_id")
        
        cursor.execute("""
            CREATE INDEX idx_annotation_image_id 
            ON annotation(image_id, image_model_type)
        """)
        print("✓ Created index on image_id and model_type")
        
        cursor.execute("""
            CREATE INDEX idx_annotation_user_image 
            ON annotation(user_id, image_id, image_model_type)
        """)
        print("✓ Created composite index for queries")
        
        # Commit changes
        conn.commit()
        conn.close()
        
        print("\n✅ Migration completed successfully!")
        return True
        
    except Exception as e:
        print(f"\n❌ Migration failed: {str(e)}")
        if 'conn' in locals():
            conn.rollback()
            conn.close()
        return False

if __name__ == '__main__':
    print("Annotation Table Migration")
    print("=" * 50)
    
    # Determine database path
    db_path = 'instance/tissue_images.db'
    if len(sys.argv) > 1:
        db_path = sys.argv[1]
    
    print(f"Database path: {db_path}\n")
    
    success = migrate_database(db_path)
    
    if success:
        print("\nYou can now save annotations to the database!")
        print("Users can view their saved annotations at /annotations")
    else:
        print("\nPlease fix the errors and try again.")
        sys.exit(1)
