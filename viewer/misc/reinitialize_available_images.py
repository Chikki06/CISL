#!/home/labuser/miniconda3/envs/torchenv/bin/python
"""
Reinitialize Available Images Database
Scans viewer/files directory and populates AvailableImage table
"""
import sys
import os
import pyvips

# Add the viewer directory (parent) to Python path
viewer_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, viewer_dir)

from app import app, db, AvailableImage

FILES_DIRECTORY = os.path.join(viewer_dir, 'files')

def get_image_dimensions_from_dzi(szi_path):
    """Extract image dimensions from .szi file"""
    try:
        # Load the image using pyvips
        image = pyvips.Image.new_from_file(szi_path)
        width = image.width
        height = image.height
        return f"{width}x{height}"
    except Exception as e:
        print(f"  ⚠ Could not read dimensions from {szi_path}: {e}")
        return "Unknown"

def scan_viewer_files():
    """
    Scan viewer/files directory structure and populate AvailableImage table
    Expected structure: files/IMAGE_TYPE/IMAGE_NAME.szi
    Where IMAGE_TYPE can be: IR, IR+VIS, VIS, HE, etc.
    """
    print("=" * 80)
    print("REINITIALIZING AVAILABLE IMAGES DATABASE")
    print("=" * 80)
    print(f"\nScanning directory: {FILES_DIRECTORY}")
    
    if not os.path.exists(FILES_DIRECTORY):
        print(f"✗ Error: Files directory not found: {FILES_DIRECTORY}")
        return 1
    
    stats = {
        'added': 0,
        'updated': 0,
        'skipped': 0,
        'errors': 0
    }
    
    # Get all subdirectories (image types)
    try:
        items = os.listdir(FILES_DIRECTORY)
    except Exception as e:
        print(f"✗ Error listing directory: {e}")
        return 1
    
    for item in items:
        item_path = os.path.join(FILES_DIRECTORY, item)
        
        # Skip if not a directory
        if not os.path.isdir(item_path):
            continue
        
        image_type = item  # Directory name is the image type (IR, IR+VIS, VIS, HE, etc.)
        print(f"\n→ Scanning {image_type}/")
        
        try:
            # List all .szi files in this directory
            files = [f for f in os.listdir(item_path) if f.endswith('.szi')]
            print(f"  Found {len(files)} .szi files")
            
            for filename in files:
                image_name = os.path.splitext(filename)[0]  # Remove .szi extension
                szi_path = os.path.join(item_path, filename)
                
                # Get image dimensions
                resolution = get_image_dimensions_from_dzi(szi_path)
                
                # Check if image already exists in database
                existing = AvailableImage.query.filter_by(name=image_name).first()
                
                if existing:
                    # Check if anything changed
                    if existing.resolution != resolution or existing.image_type != image_type:
                        existing.resolution = resolution
                        existing.image_type = image_type
                        existing.is_active = True
                        stats['updated'] += 1
                        print(f"  ↻ Updated: {image_name} ({image_type}, {resolution})")
                    else:
                        stats['skipped'] += 1
                        print(f"  ⊘ Skipped (no changes): {image_name}")
                else:
                    # Create new entry
                    new_image = AvailableImage(
                        name=image_name,
                        resolution=resolution,
                        image_type=image_type,
                        is_active=True
                    )
                    db.session.add(new_image)
                    stats['added'] += 1
                    print(f"  ✓ Added: {image_name} ({image_type}, {resolution})")
        
        except Exception as e:
            print(f"  ✗ Error processing {image_type}: {e}")
            stats['errors'] += 1
            continue
    
    # Commit all changes
    try:
        db.session.commit()
        print("\n" + "=" * 80)
        print("REINITIALIZATION COMPLETE")
        print("=" * 80)
        print(f"✓ Added: {stats['added']} images")
        print(f"↻ Updated: {stats['updated']} images")
        print(f"⊘ Skipped: {stats['skipped']} images")
        print(f"✗ Errors: {stats['errors']}")
        print(f"\nTotal images in database: {AvailableImage.query.filter_by(is_active=True).count()}")
        print("=" * 80)
        return 0
    except Exception as e:
        db.session.rollback()
        print(f"\n✗ Error committing to database: {e}")
        return 1

def main():
    """Main entry point"""
    print("\n⚠  This script will scan viewer/files and populate the AvailableImage table.")
    print("   Existing entries will be updated if dimensions or image_type changed.\n")
    
    response = input("Continue? (yes/no): ")
    if response.lower() not in ['yes', 'y']:
        print("Aborted.")
        return 1
    
    with app.app_context():
        # Create tables if they don't exist
        db.create_all()
        return scan_viewer_files()

if __name__ == '__main__':
    sys.exit(main())
