#!/home/labuser/miniconda3/envs/torchenv/bin/python
"""
Database Reinitialization Script
Scans /mnt/archive/Processed/ for HE, IR, VIS, and Frozen samples
and populates the database with metadata from files and AdditionalData-John.csv
"""
import sys
import os
import csv
import re
from datetime import datetime
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app, db, Tissue_Images, create_audit_log, User
import sqlite3

# Base paths
PROCESSED_BASE = "/mnt/archive/Processed"
CSV_FILE = "/home/labuser/SocketInference/viewer/AdditionalData-John.csv"
DB_INSTANCE_DIR = "/home/labuser/SocketInference/viewer/instance"
BACKUP_DB_PATH = "/home/labuser/SocketInference/viewer/instance/tissue_images.db.backup"
MAX_RECURSION_DEPTH = 3  # Limit depth to avoid pyramid tiles

# Supported file extensions
SUPPORTED_EXTENSIONS = {
    'hdr': ['.hdr'],
    'ndpi': ['.ndpi'],
    'tiff': ['.tiff', '.tif']
}

class DatabaseInitializer:
    def __init__(self):
        self.csv_data = None
        self.csv_fields = []
        self.csv_rows = []
        self.csv_sample_ids = []
        self.stats = {
            'success': 0,
            'errors': 0,
            'skipped': 0
        }
        self.error_list = []
        
    def load_csv_metadata(self):
        """Load clinical metadata from CSV file"""
        print(f"Loading CSV metadata from {CSV_FILE}...")
        try:
            with open(CSV_FILE, 'r') as csvfile:
                csvreader = csv.reader(csvfile)
                self.csv_fields = next(csvreader)
                self.csv_rows = list(csvreader)
                
            # Extract sample IDs
            sample_id_idx = self.csv_fields.index('Sample ID from John Sheet')
            self.csv_sample_ids = [row[sample_id_idx] for row in self.csv_rows]
            
            print(f"✓ Loaded {len(self.csv_rows)} records from CSV")
            return True
        except FileNotFoundError:
            print(f"⚠ Warning: CSV file not found at {CSV_FILE}")
            print("  Continuing without additional metadata...")
            return False
        except Exception as e:
            print(f"✗ Error loading CSV: {e}")
            return False
    
    def get_csv_metadata(self, sample_id):
        """Get metadata for a sample from CSV"""
        if not self.csv_sample_ids or sample_id not in self.csv_sample_ids:
            return None
            
        try:
            idx = self.csv_sample_ids.index(sample_id)
            row = self.csv_rows[idx]
            
            return {
                'organ': row[self.csv_fields.index('Organ')] if 'Organ' in self.csv_fields else 'NA',
                'procedure': row[self.csv_fields.index('Procedure')] if 'Procedure' in self.csv_fields else 'NA',
                'block': row[self.csv_fields.index('Block')] if 'Block' in self.csv_fields else 'NA',
                'preop_diagnosis': row[self.csv_fields.index('Preop Diagnosis')] if 'Preop Diagnosis' in self.csv_fields else 'NA',
                'site': row[self.csv_fields.index('Site')] if 'Site' in self.csv_fields else 'NA',
                'reason_for_frozen': row[self.csv_fields.index('Reason for Frozen')] if 'Reason for Frozen' in self.csv_fields else 'NA',
                'interpretation': row[self.csv_fields.index('Interpretation')] if 'Interpretation' in self.csv_fields else 'NA',
            }
        except Exception as e:
            print(f"⚠ Warning: Could not extract CSV metadata for {sample_id}: {e}")
            return None
    
    def parse_hdr_file(self, hdr_path):
        """Parse HDR file for metadata"""
        try:
            with open(hdr_path, 'r') as f:
                content = f.read()
                lines = content.split('\n')
                
            metadata = {
                'bands': '',
                'pixel_size': '',
                'dimensions': '',
                'acquisition_time': None
            }
            
            i = 0
            samples = ""
            lines_val = ""
            
            while i < len(lines):
                line = lines[i]
                
                # Parse band names
                if "band names" in line.lower():
                    i += 1
                    band_lines = []
                    while i < len(lines) and "}" not in lines[i]:
                        band_lines.append(lines[i])
                        i += 1
                    metadata['bands'] = ''.join(band_lines)
                
                # Parse pixel size
                elif "pixel size" in line.lower():
                    i += 1
                    pixel_lines = []
                    while i < len(lines) and "}" not in lines[i]:
                        pixel_lines.append(lines[i])
                        i += 1
                    metadata['pixel_size'] = ''.join(pixel_lines)
                
                # Parse samples
                elif "samples" in line.lower() and "=" in line:
                    samples = line.split("=")[-1].strip()
                
                # Parse lines
                elif "lines" in line.lower() and "=" in line and "band" not in line.lower():
                    lines_val = line.split("=")[-1].strip()
                
                # Parse acquisition time
                elif "acquisition time" in line.lower():
                    time_str = line.split("=")[-1].strip().replace('{', '').replace('}', '')
                    metadata['acquisition_time'] = self.parse_acquisition_time(time_str)
                
                i += 1
            
            # Build dimensions
            if samples and lines_val:
                metadata['dimensions'] = f"{samples}x{lines_val}"
            
            return metadata
            
        except Exception as e:
            print(f"⚠ Warning: Could not parse HDR file {hdr_path}: {e}")
            return None
    
    def parse_acquisition_time(self, time_str):
        """Parse acquisition time string into datetime object"""
        if not time_str:
            return None
        
        # Remove timezone info for simplicity
        clean_time_str = re.sub(r'[+-]\d{2}:\d{2}$', '', time_str.strip())
        clean_time_str = re.sub(r'[+-]\d{4}$', '', clean_time_str)
        clean_time_str = re.sub(r'Z$', '', clean_time_str)
        
        # Try common formats
        formats = [
            "%Y-%m-%d %H:%M:%S",
            "%Y/%m/%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S.%f",
            "%Y-%m-%dT%H:%M:%S.%f",
        ]
        
        for fmt in formats:
            try:
                return datetime.strptime(clean_time_str, fmt)
            except ValueError:
                continue
        
        # Handle ISO format with long microseconds
        try:
            iso_pattern = r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\.(\d+)$'
            match = re.match(iso_pattern, clean_time_str)
            if match:
                base_time = match.group(1)
                microseconds = match.group(2)[:6].ljust(6, '0')
                datetime_str = f"{base_time}.{microseconds}"
                return datetime.strptime(datetime_str, "%Y-%m-%dT%H:%M:%S.%f")
        except Exception:
            pass
        
        return None
    
    def detect_stain_type(self, path):
        """Detect stain type from path"""
        path_lower = path.lower()
        if 'he' in path_lower or 'h&e' in path_lower or 'h_e' in path_lower:
            return 'H&E'
        return 'NA'
    
    def detect_image_type(self, path, filename=''):
        """Detect image type from path and filename"""
        combined = (path + '/' + filename).lower()
        
        if 'vis' in combined or 'visible' in combined or 'rgb' in combined:
            return 'VIS'
        elif 'ir' in combined or 'infrared' in combined:
            return 'IR'
        elif '.hdr' in filename.lower():
            return 'IR'  # HDR files are typically IR
        
        return 'NA'
    
    def get_sample_id_from_path(self, directory_path):
        """Extract sample ID from directory path"""
        path_parts = Path(directory_path).parts
        
        folder_name = os.path.basename(directory_path)
        
        # If the immediate folder is IR, VIS, or HE, use the parent folder as sample ID
        # This handles cases like: Frozen/Sample_name/IR/ or Sample_name/VIS/
        if folder_name.upper() in ['IR', 'VIS', 'HE', 'H&E', 'H_E']:
            parent_path = os.path.dirname(directory_path)
            parent_folder = os.path.basename(parent_path)
            # Skip if parent is also a type folder (edge case)
            if parent_folder.upper() not in ['IR', 'VIS', 'HE', 'FROZEN', 'PROCESSED']:
                return parent_folder
        
        # Handle 'part' cases
        if 'part' in folder_name.lower():
            parent_path = os.path.dirname(directory_path)
            grandparent_folder = os.path.basename(parent_path)
            part_match = re.search(r'part\s*(\d+)', folder_name.lower())
            if part_match:
                return f"{grandparent_folder}_part{part_match.group(1)}"
            return f"{grandparent_folder}_{folder_name}"
        
        return folder_name
    
    def get_sample_id_from_filename(self, filename):
        """Extract sample ID from filename"""
        return os.path.splitext(filename)[0]
    
    def append_image_type_suffix(self, sample_id, directory):
        """Append _IR, _VIS, or _HE suffix based on directory path"""
        path_lower = directory.lower()
        
        # Check if path contains IR, VIS, or HE folder
        path_parts = [p.upper() for p in Path(directory).parts]
        
        # Determine which type folder is in the path
        if 'IR' in path_parts:
            if not sample_id.upper().endswith('_IR'):
                return f"{sample_id}_IR"
        elif 'VIS' in path_parts:
            if not sample_id.upper().endswith('_VIS'):
                return f"{sample_id}_VIS"
        elif 'HE' in path_parts:
            if not sample_id.upper().endswith('_HE'):
                return f"{sample_id}_HE"
        
        return sample_id
    
    def check_duplicate(self, sample_id, image_type, directory, filename, tissue_preparation, data_type):
        """Check if entry already exists in database"""
        existing = Tissue_Images.query.filter(
            Tissue_Images.sample_id == sample_id,
            Tissue_Images.image_type == image_type,
            Tissue_Images.directory == directory,
            Tissue_Images.filename == filename,
            Tissue_Images.tissue_preparation == tissue_preparation,
            Tissue_Images.data_type == data_type
        ).first()
        
        return existing is not None
    
    def add_entry(self, sample_id, image_type, directory, filename, tissue_preparation, 
                  data_type='Processed', file_metadata=None, csv_metadata=None):
        """Add a single entry to the database"""
        
        # Check for duplicates
        if self.check_duplicate(sample_id, image_type, directory, filename, tissue_preparation, data_type):
            self.stats['skipped'] += 1
            return False
        
        # Check if path exists
        sync_path = os.path.exists(directory)
        
        # Build entry data
        entry_data = {
            'sample_id': sample_id,
            'image_type': image_type,
            'directory': directory,
            'filename': filename,
            'tissue_preparation': tissue_preparation,
            'data_type': data_type,
            'sync_path': sync_path,
            'created_by': 'reinitialize_script',
            'created_at': datetime.now(),
        }
        
        # Add CSV metadata if available
        if csv_metadata:
            entry_data.update({
                'organ': csv_metadata.get('organ', 'NA'),
                'procedure': csv_metadata.get('procedure', 'NA'),
                'block': csv_metadata.get('block', 'NA'),
                'preop_diagnosis': csv_metadata.get('preop_diagnosis', 'NA'),
                'site': csv_metadata.get('site', 'NA'),
                'reason_for_frozen': csv_metadata.get('reason_for_frozen', 'NA'),
                'interpretation': csv_metadata.get('interpretation', 'NA'),
            })
        
        # Add file metadata if available
        if file_metadata:
            entry_data.update({
                'bands': file_metadata.get('bands', 'NA'),
                'pixel_size': file_metadata.get('pixel_size', 'NA'),
                'dimensions': file_metadata.get('dimensions', 'NA'),
                'acquisition_time': file_metadata.get('acquisition_time'),
            })
        
        # Detect stain type
        stain_type = self.detect_stain_type(directory)
        entry_data['stain_type'] = stain_type
        
        try:
            # Create database entry
            new_entry = Tissue_Images(**entry_data)
            db.session.add(new_entry)
            db.session.flush()
            
            # Create audit log
            try:
                create_audit_log('tissue_images', new_entry.unique_id, 'CREATE', None, {
                    'sample_id': sample_id,
                    'image_type': image_type,
                    'directory': directory,
                    'filename': filename,
                    'created_by': 'reinitialize_script'
                })
            except Exception as audit_error:
                print(f"⚠ Warning: Could not create audit log: {audit_error}")
            
            db.session.commit()
            self.stats['success'] += 1
            return True
            
        except Exception as e:
            db.session.rollback()
            error_msg = f"Error adding {sample_id} ({image_type}): {str(e)}"
            print(f"✗ {error_msg}")
            self.error_list.append(error_msg)
            self.stats['errors'] += 1
            return False
    
    def process_hdr_file(self, hdr_file, directory, tissue_preparation, data_type='Processed'):
        """Process an HDR file and add to database"""
        sample_id = self.get_sample_id_from_path(directory)
        sample_id = self.append_image_type_suffix(sample_id, directory)
        
        # Parse HDR metadata
        hdr_path = os.path.join(directory, hdr_file)
        file_metadata = self.parse_hdr_file(hdr_path)
        
        # Get CSV metadata (try without suffix first)
        base_sample_id = self.get_sample_id_from_path(directory)
        csv_metadata = self.get_csv_metadata(base_sample_id)
        
        # Find the main data file
        base_name = os.path.splitext(hdr_file)[0]
        data_file = None
        
        # Look for corresponding data files (.dat, .bsq, etc.)
        for file in os.listdir(directory):
            if file.startswith(base_name) and not file.endswith('.hdr'):
                data_file = file
                break
        
        if not data_file:
            print(f"⚠ Warning: No data file found for {hdr_file}")
            return False
        
        # Detect image type
        image_type = self.detect_image_type(directory, hdr_file)
        
        return self.add_entry(
            sample_id=sample_id,
            image_type=image_type,
            directory=directory,
            filename=data_file,
            tissue_preparation=tissue_preparation,
            data_type=data_type,
            file_metadata=file_metadata,
            csv_metadata=csv_metadata
        )
    
    def process_ndpi_file(self, ndpi_file, directory, tissue_preparation, data_type='Processed'):
        """Process an NDPI file and add to database"""
        sample_id = self.get_sample_id_from_filename(ndpi_file)
        
        # Get CSV metadata
        csv_metadata = self.get_csv_metadata(sample_id)
        
        # Detect image type
        image_type = self.detect_image_type(directory, ndpi_file)
        
        return self.add_entry(
            sample_id=sample_id,
            image_type=image_type,
            directory=directory,
            filename=ndpi_file,
            tissue_preparation=tissue_preparation,
            data_type=data_type,
            csv_metadata=csv_metadata
        )
    
    def process_tiff_file(self, tiff_file, directory, tissue_preparation, data_type='Processed'):
        """Process a TIFF file and add to database"""
        # Only allow TIFF if immediate parent folder has IR, VIS, or H&E in name
        parent_folder = os.path.basename(directory).lower()
        if 'ir' not in parent_folder and 'vis' not in parent_folder and 'he' not in parent_folder and 'h&e' not in parent_folder and 'h_e' not in parent_folder:
            return False
        
        # For TIFF files, use filename to extract sample ID (e.g., "045C2_A_HE_REG.tif" -> "045C2_A")
        # Remove common suffixes like _HE_REG, _IR_REG, etc.
        base_name = os.path.splitext(tiff_file)[0]
        sample_id = re.sub(r'_(HE|IR|VIS|H&E|H_E)(_REG)?(_PROCESSED)?$', '', base_name, flags=re.IGNORECASE)
        
        # Append image type suffix based on directory
        sample_id = self.append_image_type_suffix(sample_id, directory)
        
        # Get CSV metadata (use base sample ID without suffix)
        base_sample_id = re.sub(r'_(HE|IR|VIS|H&E|H_E)(_REG)?(_PROCESSED)?$', '', base_name, flags=re.IGNORECASE)
        csv_metadata = self.get_csv_metadata(base_sample_id)
        
        # Detect image type
        image_type = self.detect_image_type(directory, tiff_file)
        
        return self.add_entry(
            sample_id=sample_id,
            image_type=image_type,
            directory=directory,
            filename=tiff_file,
            tissue_preparation=tissue_preparation,
            data_type=data_type,
            csv_metadata=csv_metadata
        )
    
    def scan_directory_recursive(self, directory, tissue_preparation, data_type='Processed', current_depth=0):
        """Recursively scan a directory for supported files"""
        try:
            if not os.path.exists(directory):
                print(f"⚠ Directory not found: {directory}")
                return
            
            # Limit recursion depth to avoid processing pyramid tiles
            if current_depth > MAX_RECURSION_DEPTH:
                return
            
            print(f"\n→ Scanning: {directory} (depth: {current_depth})")
            
            # Process files in current directory
            files = os.listdir(directory)
            
            # Track processed HDR files to avoid duplicates
            processed_hdrs = set()
            found_processable_files = False
            
            for file in files:
                file_path = os.path.join(directory, file)
                
                # Skip directories for now
                if os.path.isdir(file_path):
                    continue
                
                file_lower = file.lower()
                
                # Process HDR files
                if file_lower.endswith('.hdr') and file not in processed_hdrs:
                    self.process_hdr_file(file, directory, tissue_preparation, data_type)
                    processed_hdrs.add(file)
                    found_processable_files = True
                
                # Process NDPI files
                elif file_lower.endswith('.ndpi'):
                    self.process_ndpi_file(file, directory, tissue_preparation, data_type)
                    found_processable_files = True
                
                # Process TIFF files (excluding tiles)
                elif file_lower.endswith(('.tiff', '.tif')) and 'tile' not in file_lower:
                    self.process_tiff_file(file, directory, tissue_preparation, data_type)
                    found_processable_files = True
                
                # Also detect .dat or .bsq files as indicators
                elif file_lower.endswith(('.dat', '.bsq')):
                    found_processable_files = True
            
            # Only recurse into subdirectories if we didn't find any processable files
            # This prevents going into pyramid tile directories
            if not found_processable_files:
                for item in files:
                    item_path = os.path.join(directory, item)
                    if os.path.isdir(item_path):
                        self.scan_directory_recursive(item_path, tissue_preparation, data_type, current_depth + 1)
            
            # Progress update
            print(f"  ✓ Success: {self.stats['success']} | ✗ Errors: {self.stats['errors']} | ⊘ Skipped: {self.stats['skipped']}")
            
        except PermissionError as e:
            error_msg = f"Permission denied: {directory}"
            print(f"✗ {error_msg}")
            self.error_list.append(error_msg)
            self.stats['errors'] += 1
        except Exception as e:
            error_msg = f"Error scanning {directory}: {str(e)}"
            print(f"✗ {error_msg}")
            self.error_list.append(error_msg)
            self.stats['errors'] += 1
    
    def migrate_users_from_backup(self):
        """Migrate users from backup database"""
        print("\n" + "=" * 80)
        print("MIGRATING USERS FROM BACKUP")
        print("=" * 80)
        
        if not os.path.exists(BACKUP_DB_PATH):
            print(f"⚠ Warning: Backup database not found at {BACKUP_DB_PATH}")
            print("  Skipping user migration...")
            return
        
        try:
            # Connect to backup database
            backup_conn = sqlite3.connect(BACKUP_DB_PATH)
            backup_cursor = backup_conn.cursor()
            
            # Check if user table exists
            backup_cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user'")
            if not backup_cursor.fetchone():
                print("⚠ Warning: No 'user' table found in backup database")
                backup_conn.close()
                return
            
            # Get all users from backup
            backup_cursor.execute("SELECT id, username, role, firebase_uid, email FROM user")
            users = backup_cursor.fetchall()
            
            if not users:
                print("⚠ No users found in backup database")
                backup_conn.close()
                return
            
            print(f"Found {len(users)} users in backup database")
            
            migrated = 0
            skipped = 0
            
            for user_data in users:
                user_id, username, role, firebase_uid, email = user_data
                
                # Check if user already exists
                existing = User.query.filter(
                    (User.id == user_id) | 
                    (User.username == username if username else False) |
                    (User.email == email if email else False)
                ).first()
                
                if existing:
                    print(f"⊘ Skipped existing user: {email or username or user_id}")
                    skipped += 1
                    continue
                
                # Create new user
                new_user = User(
                    id=user_id,
                    username=username,
                    role=role,
                    firebase_uid=firebase_uid,
                    email=email
                )
                
                try:
                    db.session.add(new_user)
                    db.session.flush()
                    print(f"✓ Migrated user: {email or username or user_id}")
                    migrated += 1
                except Exception as e:
                    print(f"✗ Error migrating user {email or username}: {e}")
                    db.session.rollback()
            
            db.session.commit()
            backup_conn.close()
            
            print(f"\n✓ User migration complete:")
            print(f"  - Migrated: {migrated}")
            print(f"  - Skipped: {skipped}")
            print("=" * 80)
            
        except Exception as e:
            print(f"✗ Error during user migration: {e}")
            db.session.rollback()
    
    def initialize_database(self):
        """Main initialization method"""
        print("=" * 80)
        print("DATABASE REINITIALIZATION")
        print("=" * 80)
        
        # Migrate users first
        self.migrate_users_from_backup()
        
        # Load CSV metadata
        self.load_csv_metadata()
        
        print("\nScanning directories under /mnt/archive/Processed/...")
        print("-" * 80)
        
        # Scan HE directory (FFPE)
        he_path = os.path.join(PROCESSED_BASE, "HE")
        if os.path.exists(he_path):
            print(f"\n📁 Processing HE directory (FFPE)...")
            self.scan_directory_recursive(he_path, tissue_preparation='FFPE', data_type='Processed')
        
        # Scan IR directory (FFPE)
        ir_path = os.path.join(PROCESSED_BASE, "IR")
        if os.path.exists(ir_path):
            print(f"\n📁 Processing IR directory (FFPE)...")
            self.scan_directory_recursive(ir_path, tissue_preparation='FFPE', data_type='Processed')
        
        # Scan VIS directory (FFPE)
        vis_path = os.path.join(PROCESSED_BASE, "VIS")
        if os.path.exists(vis_path):
            print(f"\n📁 Processing VIS directory (FFPE)...")
            self.scan_directory_recursive(vis_path, tissue_preparation='FFPE', data_type='Processed')
        
        # Scan Frozen directory
        # Structure: Frozen/Sample_name/IR/ or Frozen/Sample_name/VIS/
        frozen_path = os.path.join(PROCESSED_BASE, "Frozen")
        if os.path.exists(frozen_path):
            print(f"\n📁 Processing Frozen directory...")
            
            try:
                # Iterate through each sample folder under Frozen
                for sample_folder in os.listdir(frozen_path):
                    sample_path = os.path.join(frozen_path, sample_folder)
                    
                    if not os.path.isdir(sample_path):
                        continue
                    
                    print(f"\n  → Processing frozen sample: {sample_folder}")
                    
                    # Check for IR subdirectory
                    ir_subdir = os.path.join(sample_path, "IR")
                    if os.path.exists(ir_subdir) and os.path.isdir(ir_subdir):
                        print(f"    • Scanning IR...")
                        self.scan_directory_recursive(ir_subdir, tissue_preparation='Frozen', data_type='Processed')
                    
                    # Check for VIS subdirectory
                    vis_subdir = os.path.join(sample_path, "VIS")
                    if os.path.exists(vis_subdir) and os.path.isdir(vis_subdir):
                        print(f"    • Scanning VIS...")
                        self.scan_directory_recursive(vis_subdir, tissue_preparation='Frozen', data_type='Processed')
                    
                    # Also check root of sample folder for any direct files
                    self.scan_directory_recursive(sample_path, tissue_preparation='Frozen', data_type='Processed')
                    
            except Exception as e:
                error_msg = f"Error processing Frozen directory: {str(e)}"
                print(f"✗ {error_msg}")
                self.error_list.append(error_msg)
        
        # Print final summary
        print("\n" + "=" * 80)
        print("INITIALIZATION COMPLETE")
        print("=" * 80)
        print(f"✓ Successfully added: {self.stats['success']} entries")
        print(f"⊘ Skipped (duplicates): {self.stats['skipped']} entries")
        print(f"✗ Errors: {self.stats['errors']} entries")
        
        if self.error_list:
            print("\nError Details:")
            for error in self.error_list[:20]:  # Show first 20 errors
                print(f"  - {error}")
            if len(self.error_list) > 20:
                print(f"  ... and {len(self.error_list) - 20} more errors")
        
        print("=" * 80)

def reinitialize_available_images():
    """Scan viewer/files directory and populate AvailableImage table"""
    from app import AvailableImage
    from zipfile import ZipFile
    import xml.etree.ElementTree as ET
    
    viewer_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    files_directory = os.path.join(viewer_dir, 'files')
    
    print("\n" + "=" * 80)
    print("REINITIALIZING AVAILABLE IMAGES")
    print("=" * 80)
    print(f"Scanning directory: {files_directory}")
    
    if not os.path.exists(files_directory):
        print(f"✗ Error: Files directory not found: {files_directory}")
        return
    
    stats = {'added': 0, 'updated': 0, 'skipped': 0, 'errors': 0}
    
    # Get all subdirectories (image types: IR, IR+VIS, VIS, HE, etc.)
    try:
        items = os.listdir(files_directory)
    except Exception as e:
        print(f"✗ Error listing directory: {e}")
        return
    
    for item in items:
        item_path = os.path.join(files_directory, item)
        
        if not os.path.isdir(item_path):
            continue
        
        image_type = item  # Directory name is the image type
        print(f"\n→ Scanning {image_type}/")
        
        try:
            files = [f for f in os.listdir(item_path) if f.endswith('.szi')]
            print(f"  Found {len(files)} .szi files")
            
            for filename in files:
                image_name = os.path.splitext(filename)[0]
                szi_path = os.path.join(item_path, filename)
                
                # Get image dimensions from DZI file inside the ZIP
                try:
                    with ZipFile(szi_path, 'r') as z:
                        # Find the .dzi file
                        dzi_file = None
                        for name in z.namelist():
                            if name.endswith('.dzi'):
                                dzi_file = name
                                break
                        
                        if not dzi_file:
                            print(f"  ⚠ No .dzi file found in {filename}")
                            resolution = "Unknown"
                        else:
                            # Parse DZI XML to get dimensions
                            dzi_content = z.read(dzi_file)
                            root = ET.fromstring(dzi_content)
                            # Handle namespace-aware search
                            namespace = {'dzi': 'http://schemas.microsoft.com/deepzoom/2008'}
                            size = root.find('dzi:Size', namespace)
                            if size is None:
                                # Try without namespace (for files without xmlns)
                                size = root.find('Size')
                            
                            if size is not None:
                                width = size.get('Width')
                                height = size.get('Height')
                                resolution = f"{width}x{height}"
                            else:
                                resolution = "Unknown"
                                
                except Exception as e:
                    print(f"  ⚠ Could not read {filename}: {e}")
                    print(f"    Skipping corrupted or invalid file...")
                    stats['errors'] += 1
                    continue  # Skip this file entirely
                
                # Check if exists in database (check by both name AND image_type)
                existing = AvailableImage.query.filter_by(name=image_name, image_type=image_type).first()
                
                if existing:
                    if existing.resolution != resolution:
                        existing.resolution = resolution
                        existing.is_active = True
                        stats['updated'] += 1
                        print(f"  ↻ Updated: {image_name} ({image_type})")
                    else:
                        stats['skipped'] += 1
                else:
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
    
    try:
        db.session.commit()
        print("\n" + "-" * 40)
        print(f"✓ Added: {stats['added']} | ↻ Updated: {stats['updated']} | ⊘ Skipped: {stats['skipped']} | ✗ Errors: {stats['errors']}")
        print(f"Total available images: {AvailableImage.query.filter_by(is_active=True).count()}")
    except Exception as e:
        db.session.rollback()
        print(f"✗ Error committing: {e}")

def main():
    """Main entry point"""
    print("\n⚠  WARNING: This script will scan and populate the database.")
    print("   Make sure you have backed up your database if needed.\n")
    
    # Ensure instance directory exists
    if not os.path.exists(DB_INSTANCE_DIR):
        print(f"Creating instance directory: {DB_INSTANCE_DIR}")
        os.makedirs(DB_INSTANCE_DIR, exist_ok=True)
    
    response = input("Continue? (yes/no): ")
    if response.lower() not in ['yes', 'y']:
        print("Aborted.")
        return
    
    with app.app_context():
        # Create database tables if they don't exist
        print("\nInitializing database tables...")
        db.create_all()
        print("✓ Database tables ready\n")
        
        # Initialize Tissue_Images from /mnt/archive/Processed
        initializer = DatabaseInitializer()
        initializer.initialize_database()
        
        # Initialize AvailableImage from viewer/files
        reinitialize_available_images()
        
        print("\n" + "=" * 80)
        print("ALL DONE!")
        print("=" * 80)

if __name__ == '__main__':
    main()
