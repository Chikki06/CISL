#!/home/labuser/miniconda3/envs/torchenv/bin/python
"""
Migration script to move available.json data to database
Converts model_type (0/1) to image_type ('IR'/'IR+VIS')
"""
import sys
import os
import json

# Add the viewer directory (parent) to Python path
viewer_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, viewer_dir)

from app import app, db, AvailableImage

def convert_model_type_to_image_type(model_type):
    """Convert old model_type integer to new image_type string"""
    if model_type == 1:
        return 'IR+VIS'
    else:
        return 'IR'

def migrate_available_json():
    """Migrate available.json to database"""
    print("Starting migration of available.json to database...")
    
    # Load available.json from viewer directory
    viewer_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    json_path = os.path.join(viewer_dir, 'static', 'available.json')
    if not os.path.exists(json_path):
        print(f"Error: {json_path} not found")
        return 1
    
    with open(json_path, 'r') as f:
        available_images = json.load(f)
    
    print(f"Found {len(available_images)} images in available.json")
    
    # Create tables if they don't exist
    db.create_all()
    
    # Migrate images
    migrated = 0
    skipped = 0
    updated = 0
    
    for img_data in available_images:
        name = img_data.get('name')
        resolution = img_data.get('resolution', 'Unknown')
        
        # Convert model_type to image_type
        old_model_type = img_data.get('model_type', 0)
        image_type = convert_model_type_to_image_type(old_model_type)
        
        if not name:
            print(f"⚠ Skipping entry without name: {img_data}")
            skipped += 1
            continue
        
        # Check if image already exists
        existing = AvailableImage.query.filter_by(name=name).first()
        
        if existing:
            # Update if values changed
            if existing.resolution != resolution or existing.image_type != image_type:
                existing.resolution = resolution
                existing.image_type = image_type
                existing.is_active = True
                updated += 1
                print(f"↻ Updated: {name} → {image_type}")
            else:
                skipped += 1
                print(f"⊘ Skipped (no changes): {name}")
        else:
            # Create new entry
            new_image = AvailableImage(
                name=name,
                resolution=resolution,
                image_type=image_type,
                is_active=True
            )
            db.session.add(new_image)
            migrated += 1
            print(f"✓ Migrated: {name} → {image_type}")
    
    try:
        db.session.commit()
        print(f"\n✓ Migration complete!")
        print(f"  - Migrated: {migrated} images")
        print(f"  - Updated: {updated} images")
        print(f"  - Skipped: {skipped} images")
        print(f"  - Total in database: {AvailableImage.query.count()}")
        print(f"\nNext steps:")
        print(f"1. Verify the migration by checking the available images")
        print(f"2. Update frontend code to use image_type instead of model_type")
        print(f"3. Optionally backup and remove available.json after verification")
        return 0
    except Exception as e:
        db.session.rollback()
        print(f"\n✗ Migration failed: {e}")
        return 1

if __name__ == '__main__':
    with app.app_context():
        sys.exit(migrate_available_json())
