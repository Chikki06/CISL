"""
Helper module for inference scripts to add available images to database
"""
import sys
import os

# Add viewer directory to path if not already there
viewer_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if viewer_dir not in sys.path:
    sys.path.insert(0, viewer_dir)

from app import app, db, AvailableImage

def add_available_image(name, resolution, image_type):
    """
    Add or update an available image in the database
    
    Args:
        name (str): Image name/identifier
        resolution (str): Image resolution (e.g., "1024x768")
        image_type (str): Image type ('IR', 'IR+VIS', 'VIS', 'HE', etc.)
    
    Returns:
        bool: True if successful, False otherwise
    """
    with app.app_context():
        try:
            # Check if image already exists
            existing = AvailableImage.query.filter_by(name=name).first()
            
            if existing:
                # Update existing entry
                existing.resolution = resolution
                existing.image_type = image_type
                existing.is_active = True
                print(f"Updated available image: {name}")
            else:
                # Create new entry
                new_image = AvailableImage(
                    name=name,
                    resolution=resolution,
                    image_type=image_type,
                    is_active=True
                )
                db.session.add(new_image)
                print(f"Added new available image: {name}")
            
            db.session.commit()
            return True
            
        except Exception as e:
            db.session.rollback()
            print(f"Error adding/updating available image {name}: {e}")
            return False

def remove_available_image(name):
    """
    Mark an available image as inactive in the database
    
    Args:
        name (str): Image name/identifier
    
    Returns:
        bool: True if successful, False otherwise
    """
    with app.app_context():
        try:
            image = AvailableImage.query.filter_by(name=name).first()
            
            if image:
                image.is_active = False
                db.session.commit()
                print(f"Marked image as inactive: {name}")
                return True
            else:
                print(f"Image not found: {name}")
                return False
                
        except Exception as e:
            db.session.rollback()
            print(f"Error removing available image {name}: {e}")
            return False

def get_available_image(name):
    """
    Get an available image from the database
    
    Args:
        name (str): Image name/identifier
    
    Returns:
        dict or None: Image data if found, None otherwise
    """
    with app.app_context():
        try:
            image = AvailableImage.query.filter_by(name=name, is_active=True).first()
            
            if image:
                return {
                    'name': image.name,
                    'resolution': image.resolution,
                    'image_type': image.image_type
                }
            return None
            
        except Exception as e:
            print(f"Error getting available image {name}: {e}")
            return None

if __name__ == '__main__':
    # Example usage
    print("Example usage of available_images_db_helper:")
    print("from available_images_db_helper import add_available_image, remove_available_image")
    print()
    print("# Add an image")
    print("add_available_image('sample_123', '1024x768', 'IR')")
    print()
    print("# Remove an image")
    print("remove_available_image('sample_123')")
