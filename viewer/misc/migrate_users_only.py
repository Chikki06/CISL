#!/home/labuser/miniconda3/envs/torchenv/bin/python
"""
Migrate users from backup database to current database
"""
import sys
import os
import sqlite3

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app, db, User

BACKUP_DB_PATH = "/home/labuser/SocketInference/viewer/instance/tissue_images.db.backup_filtered"

def migrate_users():
    """Migrate users from backup database"""
    print("=" * 80)
    print("MIGRATING USERS FROM BACKUP")
    print("=" * 80)
    
    if not os.path.exists(BACKUP_DB_PATH):
        print(f"✗ Error: Backup database not found at {BACKUP_DB_PATH}")
        return False
    
    try:
        # Connect to backup database
        backup_conn = sqlite3.connect(BACKUP_DB_PATH)
        backup_cursor = backup_conn.cursor()
        
        # Check if user table exists
        backup_cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user'")
        if not backup_cursor.fetchone():
            print("✗ Error: No 'user' table found in backup database")
            backup_conn.close()
            return False
        
        # Get all users from backup
        backup_cursor.execute("SELECT id, username, password, role, firebase_uid, email FROM user")
        users = backup_cursor.fetchall()
        
        if not users:
            print("⚠ No users found in backup database")
            backup_conn.close()
            return False
        
        print(f"Found {len(users)} users in backup database\n")
        
        migrated = 0
        updated = 0
        skipped = 0
        
        for user_data in users:
            user_id, username, password, role, firebase_uid, email = user_data
            
            # Check if user already exists by email or firebase_uid
            existing = None
            if email:
                existing = User.query.filter_by(email=email).first()
            if not existing and firebase_uid:
                existing = User.query.filter_by(firebase_uid=firebase_uid).first()
            
            if existing:
                # Update role if user exists but has wrong role
                if existing.role != role:
                    print(f"↻ Updating role for {email or username or user_id}: {existing.role} → {role}")
                    existing.role = role
                    if username:
                        existing.username = username
                    if password:
                        existing.password = password
                    updated += 1
                else:
                    print(f"⊘ Skipped (already exists): {email or username or user_id} ({role})")
                    skipped += 1
                continue
            
            # Create new user
            new_user = User(
                username=username,
                password=password,
                role=role,
                firebase_uid=firebase_uid,
                email=email
            )
            
            try:
                db.session.add(new_user)
                db.session.flush()
                print(f"✓ Migrated user: {email or username or user_id} ({role})")
                migrated += 1
            except Exception as e:
                print(f"✗ Error migrating user {email or username}: {e}")
                db.session.rollback()
        
        db.session.commit()
        backup_conn.close()
        
        print(f"\n{'=' * 80}")
        print("USER MIGRATION COMPLETE")
        print("=" * 80)
        print(f"✓ Migrated: {migrated}")
        print(f"↻ Updated: {updated}")
        print(f"⊘ Skipped: {skipped}")
        print("=" * 80)
        
        return True
        
    except Exception as e:
        print(f"✗ Error during user migration: {e}")
        db.session.rollback()
        return False

def main():
    with app.app_context():
        # Create database tables if they don't exist
        db.create_all()
        
        success = migrate_users()
        
        if success:
            print("\n✓ You should now be able to login with admin privileges")
        else:
            print("\n✗ User migration failed")

if __name__ == '__main__':
    main()
