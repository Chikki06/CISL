#!/home/labuser/miniconda3/envs/torchenv/bin/python
"""
Migration script to move admin emails from firebase_config.py to database
"""
import sys
import os

# Add the current directory to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import db, ROLE_ADMIN, ROLE_GUEST, create_audit_log, WhitelistedUser

# Import ADMIN_EMAILS from config
try:
    from firebase_config import ADMIN_EMAILS
    print(f"Found {len(ADMIN_EMAILS)} admin emails in firebase_config.py")
except ImportError as e:
    print(f"Error importing ADMIN_EMAILS: {e}")
    sys.exit(1)

# New model for whitelisted users (already defined in app.py, importing here for reference)

def migrate_admins():
    """Migrate admin emails from config file to database"""
    print("Starting migration of admin emails to database...")
    
    # Create tables if they don't exist
    db.create_all()
    
    # Migrate existing admin emails
    migrated = 0
    skipped = 0
    
    for email in ADMIN_EMAILS:
        existing = WhitelistedUser.query.filter_by(email=email).first()
        if not existing:
            whitelisted_user = WhitelistedUser(
                email=email,
                role=ROLE_ADMIN,
                added_by='system_migration',
                is_active=True
            )
            db.session.add(whitelisted_user)
            db.session.flush()  # Flush to get the ID
            
            # Log this migration
            try:
                create_audit_log(
                    table_name='whitelisted_user',
                    record_id=whitelisted_user.id,
                    action='CREATE',
                    old_values=None,
                    new_values={'email': email, 'role': ROLE_ADMIN, 'added_by': 'system_migration'}
                )
            except Exception as e:
                print(f"Warning: Could not create audit log: {e}")
            
            migrated += 1
            print(f"✓ Migrated: {email}")
        else:
            skipped += 1
            print(f"⊘ Skipped (already exists): {email}")
    
    try:
        db.session.commit()
        print(f"\n✓ Migration complete!")
        print(f"  - Migrated: {migrated} emails")
        print(f"  - Skipped: {skipped} emails")
        print(f"\nNext steps:")
        print(f"1. Verify the migration by checking the user control panel")
        print(f"2. Remove ADMIN_EMAILS from firebase_config.py after verification")
        return 0
    except Exception as e:
        db.session.rollback()
        print(f"\n✗ Migration failed: {e}")
        return 1

if __name__ == '__main__':
    from app import app
    with app.app_context():
        sys.exit(migrate_admins())
