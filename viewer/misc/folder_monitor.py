#!/usr/bin/env python3
"""
Script to monitor for new folders and populate the tissue images database
Handles duplicate prevention and runs in background
"""

import os
import sys
import time
import hashlib
from pathlib import Path
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import threading
import signal
import logging

# Add the current directory to Python path to import your modules
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import database_utils
from app import app, db, Tissue_Images

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('db_monitor.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class FolderMonitorHandler(FileSystemEventHandler):
    """Handler for monitoring folder changes"""
    
    def __init__(self, processor):
        self.processor = processor
        self.processing_folders = set()
        
    def on_created(self, event):
        if event.is_directory:
            logger.info(f"New directory detected: {event.src_path}")
            # Add delay to ensure folder is fully uploaded
            threading.Timer(30.0, self.process_folder, [event.src_path]).start()
    
    def on_moved(self, event):
        if event.is_directory:
            logger.info(f"Directory moved/renamed: {event.dest_path}")
            threading.Timer(30.0, self.process_folder, [event.dest_path]).start()
    
    def process_folder(self, folder_path):
        """Process a folder after ensuring it's stable"""
        if folder_path in self.processing_folders:
            logger.info(f"Folder {folder_path} already being processed, skipping")
            return
            
        self.processing_folders.add(folder_path)
        
        try:
            # Wait for folder to be stable (no new files being added)
            if self.wait_for_stable_folder(folder_path):
                logger.info(f"Processing stable folder: {folder_path}")
                self.processor.process_new_folder(folder_path)
            else:
                logger.warning(f"Folder {folder_path} did not stabilize, skipping")
        finally:
            self.processing_folders.discard(folder_path)
    
    def wait_for_stable_folder(self, folder_path, max_wait=300, stability_period=30):
        """Wait for folder to be stable (no new files added)"""
        if not os.path.exists(folder_path):
            return False
            
        last_modification = 0
        start_time = time.time()
        
        while time.time() - start_time < max_wait:
            try:
                current_mod_time = self.get_folder_mod_time(folder_path)
                
                if current_mod_time > last_modification:
                    last_modification = current_mod_time
                    logger.info(f"Folder {folder_path} still receiving files...")
                    time.sleep(stability_period)
                else:
                    # Folder hasn't changed for stability_period
                    logger.info(f"Folder {folder_path} appears stable")
                    return True
                    
            except Exception as e:
                logger.error(f"Error checking folder stability: {e}")
                time.sleep(10)
                
        return False
    
    def get_folder_mod_time(self, folder_path):
        """Get the most recent modification time in folder"""
        max_mtime = 0
        try:
            for root, dirs, files in os.walk(folder_path):
                for file in files:
                    file_path = os.path.join(root, file)
                    if os.path.exists(file_path):
                        mtime = os.path.getmtime(file_path)
                        max_mtime = max(max_mtime, mtime)
        except Exception as e:
            logger.error(f"Error getting modification time: {e}")
        return max_mtime

class DatabaseProcessor:
    """Handles database operations"""
    
    def __init__(self):
        self.csv_data = None
        self.load_csv_data()
    
    def load_csv_data(self):
        """Load CSV data once at startup"""
        csv_file = 'AdditionalData-John.csv'
        try:
            self.csv_data = database_utils.get_csv_info(csv_file)
            logger.info(f"Loaded CSV with {len(self.csv_data[2])} samples")
        except FileNotFoundError:
            logger.info(f"CSV file {csv_file} not found, proceeding without additional data")
            self.csv_data = [[], [], []]
        except Exception as e:
            logger.error(f"Error loading CSV: {e}")
            self.csv_data = [[], [], []]
    
    def process_new_folder(self, folder_path):
        """Process a new folder and add to database"""
        try:
            with app.app_context():
                # Determine preparation type from path
                preparation = self.determine_preparation_type(folder_path)
                
                logger.info(f"Processing folder: {folder_path} with preparation: {preparation}")
                
                # Get initial count for this specific folder
                initial_count = self.get_folder_record_count(folder_path)
                logger.info(f"Existing records for this folder: {initial_count}")
                
                # Process the directory
                fields, rows, sample_ids = self.csv_data
                
                self.add_directory_to_db_safe(
                    folder_path,
                    preparation,
                    fields,
                    rows,
                    sample_ids
                )
                
                # Commit changes
                db.session.commit()
                
                # Get final count
                final_count = self.get_folder_record_count(folder_path)
                added_count = final_count - initial_count
                
                logger.info(f"Added {added_count} new records from {folder_path}")
                logger.info(f"Total records for this folder: {final_count}")
                
        except Exception as e:
            logger.error(f"Error processing folder {folder_path}: {e}")
            try:
                db.session.rollback()
            except:
                pass
    
    def determine_preparation_type(self, folder_path):
        """Determine preparation type from folder path"""
        path_lower = folder_path.lower()
        if 'frozen' in path_lower:
            return 'frozen'
        elif 'ffpe' in path_lower:
            return 'ffpe'
        elif 'fresh' in path_lower:
            return 'fresh'
        else:
            return 'unknown'
    
    def get_folder_record_count(self, folder_path):
        """Get count of existing records for a specific folder"""
        try:
            # Create a pattern that matches records from this folder
            folder_pattern = f"%{os.path.basename(folder_path)}%"
            count = db.session.query(Tissue_Images).filter(
                Tissue_Images.path.like(folder_pattern)
            ).count()
            return count
        except Exception as e:
            logger.error(f"Error counting records: {e}")
            return 0
    
    def add_directory_to_db_safe(self, directory_path, preparation, fields, rows, sample_ids):
        """Add directory contents to database with duplicate checking"""
        try:
            for root, dirs, files in os.walk(directory_path):
                for file in files:
                    if self.is_image_file(file):
                        file_path = os.path.join(root, file)
                        
                        # Check if this file already exists in database
                        if not self.file_exists_in_db(file_path):
                            self.add_image_to_db(file_path, preparation, fields, rows, sample_ids)
                        else:
                            logger.debug(f"File already in database, skipping: {file_path}")
                            
        except Exception as e:
            logger.error(f"Error adding directory to database: {e}")
            raise
    
    def is_image_file(self, filename):
        """Check if file is an image"""
        image_extensions = {'.jpg', '.jpeg', '.png', '.tiff', '.tif', '.bmp', '.gif'}
        return Path(filename).suffix.lower() in image_extensions
    
    def file_exists_in_db(self, file_path):
        """Check if file already exists in database"""
        try:
            # Use file path and size as unique identifier
            if os.path.exists(file_path):
                file_size = os.path.getsize(file_path)
                filename = os.path.basename(file_path)
                
                existing = db.session.query(Tissue_Images).filter(
                    Tissue_Images.filename == filename,
                    Tissue_Images.path.like(f"%{file_path}%")
                ).first()
                
                return existing is not None
            return False
        except Exception as e:
            logger.error(f"Error checking file existence: {e}")
            return False
    
    def add_image_to_db(self, file_path, preparation, fields, rows, sample_ids):
        """Add single image to database"""
        try:
            # Extract information from file path
            filename = os.path.basename(file_path)
            relative_path = os.path.relpath(file_path)
            
            # Get file stats
            file_stats = os.stat(file_path)
            file_size = file_stats.st_size
            
            # Determine image type from filename or path
            image_type = self.determine_image_type(filename, file_path)
            
            # Extract sample ID from filename if possible
            sample_id = self.extract_sample_id(filename)
            
            # Look for additional data in CSV
            additional_data = {}
            if sample_id and sample_id in sample_ids:
                idx = sample_ids.index(sample_id)
                for i, field in enumerate(fields):
                    if i < len(rows[idx]):
                        additional_data[field] = rows[idx][i]
            
            # Create new record
            new_record = Tissue_Images(
                filename=filename,
                path=relative_path,
                full_path=file_path,
                preparation=preparation,
                image_type=image_type,
                sample_id=sample_id,
                file_size=file_size,
                **additional_data  # Add any additional CSV data
            )
            
            db.session.add(new_record)
            logger.debug(f"Added to database: {filename}")
            
        except Exception as e:
            logger.error(f"Error adding image {file_path}: {e}")
            raise
    
    def determine_image_type(self, filename, file_path):
        """Determine image type from filename or path"""
        filename_upper = filename.upper()
        path_upper = file_path.upper()
        
        if 'VIS' in filename_upper or 'VIS' in path_upper:
            return 'VIS'
        elif 'NIR' in filename_upper or 'NIR' in path_upper:
            return 'NIR'
        elif 'UV' in filename_upper or 'UV' in path_upper:
            return 'UV'
        elif 'FL' in filename_upper or 'FLUOR' in path_upper:
            return 'FL'
        else:
            return 'UNKNOWN'
    
    def extract_sample_id(self, filename):
        """Extract sample ID from filename"""
        # Remove file extension
        base_name = os.path.splitext(filename)[0]
        
        # Common patterns for sample IDs
        # This might need adjustment based on your naming convention
        import re
        
        # Try to find pattern like SAMPLE_ID_VIS or similar
        match = re.match(r'^([A-Z0-9_]+?)(?:_(?:VIS|NIR|UV|FL))?(?:_\d+)?$', base_name.upper())
        if match:
            return match.group(1)
        
        # Fallback: return the base filename
        return base_name

def populate_existing_directories(processor, root_directories):
    """Populate database with existing directories on startup"""
    logger.info("Scanning for existing directories...")
    
    for root_dir in root_directories:
        if os.path.exists(root_dir):
            logger.info(f"Processing existing directory: {root_dir}")
            processor.process_new_folder(root_dir)
        else:
            logger.warning(f"Root directory does not exist: {root_dir}")

def signal_handler(signum, frame):
    """Handle shutdown signals"""
    logger.info("Received shutdown signal, stopping monitor...")
    global running
    running = False

def main():
    """Main function to start the monitoring"""
    global running
    running = True
    
    # Set up signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Configuration
    ROOT_DIRECTORIES = [
        '/mnt/archive/mayo/Trip1/Frozen',
        '/mnt/archive/mayo/Trip1/FFPE',
        # Add more root directories as needed
    ]
    
    MONITOR_DIRECTORIES = [
        '/mnt/archive/mayo',  # Monitor the entire archive for new folders
    ]
    
    logger.info("Starting tissue image database monitor...")
    
    # Initialize processor
    processor = DatabaseProcessor()
    
    # Populate existing directories (optional - comment out if not needed)
    # populate_existing_directories(processor, ROOT_DIRECTORIES)
    
    # Set up file system monitoring
    event_handler = FolderMonitorHandler(processor)
    observer = Observer()
    
    for monitor_dir in MONITOR_DIRECTORIES:
        if os.path.exists(monitor_dir):
            observer.schedule(event_handler, monitor_dir, recursive=True)
            logger.info(f"Monitoring directory: {monitor_dir}")
        else:
            logger.warning(f"Monitor directory does not exist: {monitor_dir}")
    
    # Start monitoring
    observer.start()
    logger.info("Monitoring started. Press Ctrl+C to stop.")
    
    try:
        while running:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Received keyboard interrupt")
    finally:
        observer.stop()
        observer.join()
        logger.info("Monitoring stopped")

if __name__ == '__main__':
    if len(sys.argv) > 1:
        if sys.argv[1] == '--scan-existing':
            # Scan existing directories without monitoring
            processor = DatabaseProcessor()
            root_dirs = [
                '/mnt/archive/mayo/Trip1/Frozen',
                '/mnt/archive/mayo/Trip1/FFPE',
            ]
            populate_existing_directories(processor, root_dirs)
        elif sys.argv[1] == '--process-folder' and len(sys.argv) > 2:
            # Process a specific folder
            folder_path = sys.argv[2]
            processor = DatabaseProcessor()
            processor.process_new_folder(folder_path)
        else:
            print("Usage:")
            print("  python db_monitor.py                    # Start monitoring")
            print("  python db_monitor.py --scan-existing    # Scan existing directories")
            print("  python db_monitor.py --process-folder <path>  # Process specific folder")
    else:
        main()