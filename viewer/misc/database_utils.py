import os
import csv
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import re

def get_sample_id(filename):
    parts = filename.split("_")
    parts.pop(-1)
    sample_id = '_'.join(parts)
    return sample_id

def get_sample_id_from_path(directory_path):
    """
    Extract sample ID from the parent directory path
    Handle 'part' cases by using grandparent folder name + part number
    """
    # Normalize the path
    normalized_path = directory_path.replace('\\', '/').replace('Z:', '/mnt/archive')
    
    # Get the last directory name (parent folder name)
    current_folder = os.path.basename(normalized_path.rstrip('/'))
    
    # Check if current folder contains 'part' (case insensitive)
    if 'part' in current_folder.lower():
        # Get grandparent folder name
        parent_path = os.path.dirname(normalized_path)
        grandparent_folder = os.path.basename(parent_path.rstrip('/'))
        
        # Extract part number from current folder
        part_match = re.search(r'part\s*(\d+)', current_folder.lower())
        if part_match:
            part_num = part_match.group(1)
            sample_id = f"{grandparent_folder}_part{part_num}"
        else:
            # If we can't extract part number, just combine names
            sample_id = f"{grandparent_folder}_{current_folder}"
        
        return sample_id
    
    return current_folder

def get_sample_id_from_filename(filename):
    """
    Extract sample ID from filename (for NDPI/TIFF files)
    """
    # Remove file extension
    base_name = os.path.splitext(filename)[0]
    return base_name

def check_parent_folders_for_keywords(directory_path, keywords):
    """
    Check parent and grandparent folders for specific keywords
    Returns the first matching keyword found, or None if not found
    """
    # Normalize the path
    normalized_path = directory_path.replace('\\', '/').replace('Z:', '/mnt/archive')
    
    # Get parent and grandparent paths
    parent_path = os.path.dirname(normalized_path)
    grandparent_path = os.path.dirname(parent_path)
    
    # Check current, parent, and grandparent folder names
    paths_to_check = [normalized_path, parent_path, grandparent_path]
    
    for path in paths_to_check:
        folder_name = os.path.basename(path).lower()
        for keyword in keywords:
            if keyword.lower() in folder_name:
                return keyword
    
    return None

def get_preparation_from_path(directory_path):
    """
    Check parent and grandparent folders for Frozen or FFPE
    Fixed to properly detect Frozen samples
    """
    # Normalize the path
    normalized_path = directory_path.replace('\\', '/').replace('Z:', '/mnt/archive')
    
    # Get parent and grandparent paths
    parent_path = os.path.dirname(normalized_path)
    grandparent_path = os.path.dirname(parent_path)
    
    # Check current, parent, and grandparent folder names
    paths_to_check = [normalized_path, parent_path, grandparent_path]
    
    for path in paths_to_check:
        folder_name = os.path.basename(path).lower()
        
        # Check for Frozen first (more specific)
        if 'frozen' in folder_name or 'fs' in folder_name:
            return 'Frozen'
        
        # Then check for FFPE
        if 'ffpe' in folder_name or 'formalin' in folder_name or 'paraffin' in folder_name:
            return 'FFPE'
    
    return None

def get_spectrum_type_from_path(directory_path):
    """
    Check parent and grandparent folders for Hyperspectral or HS
    """
    spectrum_keywords = ['Hyperspectral', 'HS']
    result = check_parent_folders_for_keywords(directory_path, spectrum_keywords)
    if result and result.lower() in ['hyperspectral', 'hs']:
        return 'Hyperspectral'
    return None

def get_stain_type_from_path(directory_path):
    """
    Check parent and grandparent folders for H&E staining
    """
    # Normalize the path
    normalized_path = directory_path.replace('\\', '/').replace('Z:', '/mnt/archive')
    
    # Get parent and grandparent paths
    parent_path = os.path.dirname(normalized_path)
    grandparent_path = os.path.dirname(parent_path)
    
    # Check current, parent, and grandparent folder names
    paths_to_check = [normalized_path, parent_path, grandparent_path]
    
    for path in paths_to_check:
        folder_name = os.path.basename(path).lower()
        
        # Check for H&E variations
        if 'he' in folder_name or 'h&e' in folder_name or 'h_e' in folder_name:
            return 'H&E'
    
    return None

def get_image_type_from_path(directory_path):
    """
    Determine image type based on folder name
    Check for VIS in folder names, default to appropriate type
    """
    # Normalize the path
    normalized_path = directory_path.replace('\\', '/').replace('Z:', '/mnt/archive')
    
    # Get parent and grandparent paths
    parent_path = os.path.dirname(normalized_path)
    grandparent_path = os.path.dirname(parent_path)
    
    # Check current, parent, and grandparent folder names
    paths_to_check = [normalized_path, parent_path, grandparent_path]
    
    for path in paths_to_check:
        folder_name = os.path.basename(path).lower()
        
        # Check for VIS indicators
        if 'vis' in folder_name or 'visible' in folder_name or 'rgb' in folder_name:
            return 'VIS'
        
        # Check for IR indicators
        if 'ir' in folder_name or 'infrared' in folder_name or 'hyperspectral' in folder_name or 'hs' in folder_name:
            return 'IR'
    
    return None

def get_info(filename):
    """
    Extract metadata from HDR file including acquisition_time as datetime object
    """
    f = open(filename, 'r')
    band_names = ""
    pixel_size = ""
    dimensions = ""
    samples = ""
    lines = ""
    acquisition_time = None  # Initialize as None instead of empty string
    
    for line in f:
        if ("band names" in line):
            line = f.readline()
            while not("}" in line):
                band_names += line
                line=f.readline()
        if ("pixel size" in line):
            line = f.readline()
            while not("}" in line):
                pixel_size += line
                line=f.readline() 
        if ("samples" in line):
            samples = line.split("=")[-1]
        if ("lines" in line):
            lines = line.split("=")[-1]
        if ("acquisition time" in line.lower()):
            time_str = line.split("=")[-1].strip()
            # Clean up the acquisition time format
            time_str = time_str.replace('{', '').replace('}', '').strip()
            
            # Parse the datetime string - try common formats
            acquisition_time = parse_acquisition_time(time_str)
            
    dimensions = samples.strip() + "x" + lines.strip()
    f.close()
    return [band_names, pixel_size, dimensions, acquisition_time]

def parse_acquisition_time(time_str):
    """
    Parse acquisition time string into datetime object
    Handles various datetime formats commonly found in HDR files, including timezone offsets
    """
    if not time_str:
        return None
    
    # Common datetime formats found in HDR files
    formats = [
        "%Y-%m-%d %H:%M:%S",           # 2023-12-25 14:30:00
        "%Y/%m/%d %H:%M:%S",           # 2023/12/25 14:30:00
        "%m/%d/%Y %H:%M:%S",           # 12/25/2023 14:30:00
        "%Y-%m-%d %H:%M:%S.%f",        # 2023-12-25 14:30:00.123456
        "%Y-%m-%dT%H:%M:%S",           # 2023-12-25T14:30:00 (ISO format)
        "%Y-%m-%dT%H:%M:%S.%f",        # 2023-12-25T14:30:00.123456
        "%Y-%m-%dT%H:%M:%SZ",          # 2023-12-25T14:30:00Z (UTC)
        "%d-%m-%Y %H:%M:%S",           # 25-12-2023 14:30:00
        "%Y%m%d_%H%M%S",               # 20231225_143000
        "%Y%m%d %H:%M:%S",             # 20231225 14:30:00
        "%a %b %d %H:%M:%S %Y",        # Mon Dec 25 14:30:00 2023
    ]
    
    # First, try to handle timezone formats by removing them
    clean_time_str = time_str.strip()
    
    # Handle timezone offsets (e.g., -05:00, +03:30, etc.)
    timezone_patterns = [
        r'[+-]\d{2}:\d{2}$',  # -05:00, +03:30
        r'[+-]\d{4}$',        # -0500, +0330
        r'Z$',                # Z for UTC
    ]
    
    for pattern in timezone_patterns:
        clean_time_str = re.sub(pattern, '', clean_time_str)
    
    # Try standard formats first
    for fmt in formats:
        try:
            return datetime.strptime(clean_time_str, fmt)
        except ValueError:
            continue
    
    # Handle ISO format with microseconds and timezone (like your example)
    # 2024-05-08T11:03:55.8553492-05:00
    try:
        # Remove timezone info first
        iso_pattern = r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\.(\d+)([+-]\d{2}:\d{2})?$'
        match = re.match(iso_pattern, time_str.strip())
        
        if match:
            base_time = match.group(1)
            microseconds = match.group(2)
            
            # Truncate microseconds to 6 digits (Python datetime limit)
            if len(microseconds) > 6:
                microseconds = microseconds[:6]
            else:
                microseconds = microseconds.ljust(6, '0')
            
            datetime_str = f"{base_time}.{microseconds}"
            return datetime.strptime(datetime_str, "%Y-%m-%dT%H:%M:%S.%f")
    
    except Exception as e:
        print(f"Warning: Could not parse ISO format '{time_str}': {e}")
    
    # If none of the formats work, try to extract recognizable parts
    try:
        # Try to match basic patterns with regex
        # Pattern: YYYY-MM-DD HH:MM:SS (with optional microseconds)
        pattern = r'(\d{4}[-/]\d{2}[-/]\d{2})\s+(\d{2}:\d{2}:\d{2})(\.\d+)?'
        match = re.search(pattern, clean_time_str)
        
        if match:
            date_part = match.group(1).replace('/', '-')  # Normalize separators
            time_part = match.group(2)
            datetime_str = f"{date_part} {time_part}"
            return datetime.strptime(datetime_str, "%Y-%m-%d %H:%M:%S")
    
    except Exception as e:
        print(f"Warning: Could not parse acquisition time '{time_str}': {e}")
    
    # If all parsing attempts fail, return None
    print(f"Warning: Could not parse acquisition time format: '{time_str}'")
    return None
# Global list of directory names to ignore (case-insensitive matching)
IGNORE_DIRS = [
    "sacred",
    "bfvis", 
    "obsolete",
    "tile",
    "tiles",
    "experiment",
    "stitched",
    "trip5",
    "trip6",
    "trip7",
    "background"
]

# Global list of filenames to ignore
IGNORE_FILES = [
    "readme.txt",
    "file_list.txt"
]

def should_ignore_directory(dir_name):
    """
    Check if a directory should be ignored based on global ignore list
    Case-insensitive matching
    """
    dir_name_lower = dir_name.lower()
    return any(ignore_term in dir_name_lower for ignore_term in IGNORE_DIRS)

def should_ignore_file(filename):
    """
    Check if a file should be ignored based on global ignore list
    """
    filename_lower = filename.lower()
    
    # Check against ignore files list
    if filename in IGNORE_FILES:
        return True
    
    # Check if filename contains any ignore directory terms
    return any(ignore_term in filename_lower for ignore_term in IGNORE_DIRS)

def add_directory_to_db(directory, preparation, data_type, fields, rows, sample_ids, Tissue_Images, db, user_id=None, created_by='system', progress_callback=None, _current_counts=None):
    """
    Add directory to database with user tracking and data_type support
    Recursively searches through all subdirectories until finding supported files
    Returns (success_count, error_count, errors_list)
    
    Args:
        progress_callback: Function to call with (success_count, error_count, message) for live updates
        _current_counts: Internal parameter for tracking counts across recursive calls
    """
    
    # Initialize current counts for tracking across recursive calls
    if _current_counts is None:
        _current_counts = {'success': 0, 'error': 0, 'processed_dirs': 0, 'total_dirs': 0}
        # Count total directories to process (for better progress estimation)
        _current_counts['total_dirs'] = count_directories_recursive(directory)
    
    # Convert directory path from Windows Z: to Linux /mnt/archive
    if directory.startswith('Z:'):
        directory = directory.replace('Z:', '/mnt/archive').replace('\\', '/')
    
    # Use /mnt/archive as the base directory if not already absolute path
    if not directory.startswith('/mnt/archive'):
        base_dir = '/mnt/archive'
        abs_directory = os.path.join(base_dir, directory).replace('\\', '/')
    else:
        abs_directory = directory
    
    # Initialize counters and error tracking
    success_count = 0
    error_count = 0
    errors_list = []
    
    # Check if current directory should be ignored
    current_dir_name = os.path.basename(abs_directory)
    if should_ignore_directory(current_dir_name):
        if progress_callback:
            progress_message = f"Skipping ignored directory: {current_dir_name}"
            progress_callback(_current_counts['success'], _current_counts['error'], progress_message)
        return 0, 0, []
    
    # Update progress callback
    _current_counts['processed_dirs'] += 1
    if progress_callback:
        progress_message = f"Processing directory {_current_counts['processed_dirs']}/{_current_counts['total_dirs']}: {current_dir_name}"
        progress_callback(_current_counts['success'], _current_counts['error'], progress_message)
    
    parsed_preparation = get_preparation_from_path(abs_directory)
    if parsed_preparation is not None:
        preparation = parsed_preparation
    
    # Check if current directory contains supported files
    try:
        supported_files_found = check_for_supported_files(abs_directory)
        
        if supported_files_found:
            try:
                # Update progress for file processing
                if progress_callback:
                    progress_message = f"Processing files in: {current_dir_name}"
                    progress_callback(_current_counts['success'], _current_counts['error'], progress_message)
                
                process_success, process_errors = process_supported_files(
                    abs_directory, preparation, data_type, fields, rows, sample_ids, 
                    Tissue_Images, db, user_id, created_by, progress_callback, _current_counts
                )
                success_count += process_success
                error_count += len(process_errors)
                errors_list.extend(process_errors)
                
                # Update global counters
                _current_counts['success'] += process_success
                _current_counts['error'] += len(process_errors)
                
                # Progress update after processing files in this directory
                if progress_callback:
                    progress_message = f"Completed {current_dir_name} - {process_success} files processed"
                    progress_callback(_current_counts['success'], _current_counts['error'], progress_message)
                    
            except Exception as e:
                error_msg = f"Error processing files in {abs_directory}: {str(e)}"
                print(error_msg)
                errors_list.append(error_msg)
                error_count += 1
                _current_counts['error'] += 1
                
                if progress_callback:
                    progress_callback(_current_counts['success'], _current_counts['error'], f"Error in {current_dir_name}")
                    
    except Exception as e:
        error_msg = f"Error checking for supported files in {abs_directory}: {str(e)}"
        print(error_msg)
        errors_list.append(error_msg)
        error_count += 1
        _current_counts['error'] += 1
        
        if progress_callback:
            progress_callback(_current_counts['success'], _current_counts['error'], f"Error checking {current_dir_name}")
    
    # ALWAYS search subdirectories regardless of whether files were found at this level
    try:
        items = os.listdir(abs_directory)
        
        for item in items:
            item_path = os.path.join(abs_directory, item)
            
            # Skip files - only process directories
            if not os.path.isdir(item_path):
                continue
                
            # Skip ignored directories using global ignore list
            if should_ignore_directory(item):
                continue
                
            # Skip text files that might be treated as directories
            if item in IGNORE_FILES:
                continue
                
            # Recursively search subdirectory
            try:
                sub_success, sub_errors, sub_error_list = add_directory_to_db(
                    item_path, preparation, data_type, fields, rows, sample_ids, 
                    Tissue_Images, db, user_id, created_by, progress_callback, _current_counts
                )
                success_count += sub_success
                error_count += sub_errors
                errors_list.extend(sub_error_list)
                
            except Exception as e:
                error_msg = f"Error processing subdirectory {item_path}: {str(e)}"
                print(error_msg)
                errors_list.append(error_msg)
                error_count += 1
                _current_counts['error'] += 1
                
                if progress_callback:
                    progress_callback(_current_counts['success'], _current_counts['error'], f"Error in subdirectory {item}")
                
    except PermissionError as e:
        error_msg = f"Permission denied accessing {abs_directory}: {str(e)}"
        print(error_msg)
        errors_list.append(error_msg)
        error_count += 1
        _current_counts['error'] += 1
        
        if progress_callback:
            progress_callback(_current_counts['success'], _current_counts['error'], f"Permission denied: {current_dir_name}")
            
    except Exception as e:
        error_msg = f"Error listing directory {abs_directory}: {str(e)}"
        print(error_msg)
        errors_list.append(error_msg)
        error_count += 1
        _current_counts['error'] += 1
        
        if progress_callback:
            progress_callback(_current_counts['success'], _current_counts['error'], f"Error listing {current_dir_name}")
    
    return success_count, error_count, errors_list


def count_directories_recursive(directory):
    """
    Count total number of directories to process for progress estimation
    """
    try:
        # Convert directory path from Windows Z: to Linux /mnt/archive
        if directory.startswith('Z:'):
            directory = directory.replace('Z:', '/mnt/archive').replace('\\', '/')
        
        if not directory.startswith('/mnt/archive'):
            base_dir = '/mnt/archive'
            abs_directory = os.path.join(base_dir, directory).replace('\\', '/')
        else:
            abs_directory = directory
        
        # Check if current directory should be ignored
        current_dir_name = os.path.basename(abs_directory)
        if should_ignore_directory(current_dir_name):
            return 0  # Don't count ignored directories
        
        count = 1  # Count current directory
        
        items = os.listdir(abs_directory)
        for item in items:
            item_path = os.path.join(abs_directory, item)
            
            if not os.path.isdir(item_path):
                continue
                
            # Skip ignored directories using global ignore list
            if should_ignore_directory(item):
                continue
                
            if item in IGNORE_FILES:
                continue
            
            # Recursively count subdirectories
            count += count_directories_recursive(item_path)
            
        return count
        
    except Exception as e:
        return 1  # Return 1 if we can't count, at least count current directory


def process_supported_files(directory, preparation, data_type, fields, rows, sample_ids, Tissue_Images, db, user_id, created_by, progress_callback=None, current_counts=None):
    """
    Process supported files found in the directory with progress callbacks
    Returns (success_count, errors_list)
    
    Args:
        progress_callback: Function to call with (success_count, error_count, message) for live updates
        current_counts: Dictionary tracking global counts across recursive calls
    """
    success_count = 0
    errors_list = []
    
    try:
        # Get list of all files in directory
        files = os.listdir(directory)
        
        # Filter to get only supported files for progress tracking
        supported_files = []
        for filename in files:
            f_path = os.path.join(directory, filename)
            
            # Skip directories
            if os.path.isdir(f_path):
                continue
                
            # Skip ignored files using global ignore list
            if should_ignore_file(filename):
                continue
            
            # Check if it's a supported file type
            if (filename.lower().endswith('.ndpi') or 
                (filename.lower().endswith(('.tiff', '.tif')) and 'tile' not in filename.lower()) or
                "VIS" in filename or
                filename.endswith('.hdr')):
                supported_files.append(filename)
        
        total_files_in_dir = len(supported_files)
        
        # Process each supported file
        for i, filename in enumerate(supported_files):
            f_path = os.path.join(directory, filename)
            
            try:
                # Process different file types
                if filename.lower().endswith('.ndpi'):
                    add_ndpi_file(filename, directory, preparation, data_type, Tissue_Images, db, user_id, created_by)
                    success_count += 1
                elif filename.lower().endswith(('.tiff', '.tif')) and 'tile' not in filename.lower():
                    add_tiff_file(filename, directory, preparation, data_type, Tissue_Images, db, user_id, created_by)
                    success_count += 1
                elif "VIS" in filename:
                    add_visible(filename, directory, preparation, data_type, Tissue_Images, db, user_id, created_by)
                    success_count += 1
                elif filename.endswith('.hdr'):
                    # Use directory path to get sample ID instead of filename
                    sample_id = get_sample_id_from_path(directory)
                    add_ir(sample_id, directory, preparation, data_type, fields, rows, sample_ids, Tissue_Images, db, user_id, created_by)
                    success_count += 1
                
                # Update global counters if provided
                if current_counts:
                    current_counts['success'] += 1
                
                # Update progress every few files or on important milestones
                if progress_callback and (i % 5 == 0 or i == total_files_in_dir - 1):
                    progress_message = f"Processed {i + 1}/{total_files_in_dir} files in {os.path.basename(directory)}: {filename}"
                    current_success = current_counts['success'] if current_counts else success_count
                    current_errors = current_counts['error'] if current_counts else len(errors_list)
                    progress_callback(current_success, current_errors, progress_message)
                    
            except Exception as e:
                error_msg = f"Error processing file {filename} in {directory}: {str(e)}"
                print(error_msg)
                errors_list.append(error_msg)
                
                # Update global error counter
                if current_counts:
                    current_counts['error'] += 1
                
                # Update progress on errors too
                if progress_callback:
                    progress_message = f"Error processing {filename} in {os.path.basename(directory)}"
                    current_success = current_counts['success'] if current_counts else success_count
                    current_errors = current_counts['error'] if current_counts else len(errors_list)
                    progress_callback(current_success, current_errors, progress_message)
                
                # Continue processing other files instead of stopping
                continue
                
    except Exception as e:
        error_msg = f"Error listing files in {directory}: {str(e)}"
        print(error_msg)
        errors_list.append(error_msg)
        
        # Update global error counter
        if current_counts:
            current_counts['error'] += 1
        
        # Update progress callback for directory listing errors
        if progress_callback:
            progress_message = f"Error listing files in {os.path.basename(directory)}"
            current_success = current_counts['success'] if current_counts else success_count
            current_errors = current_counts['error'] if current_counts else len(errors_list)
            progress_callback(current_success, current_errors, progress_message)
    
    return success_count, errors_list

def check_for_supported_files(directory):
    """
    Check if directory contains supported file types:
    - Envi file pairs (.hdr and corresponding data files)
    - NDPI files
    - TIFF files (excluding those with "tile" in the name)
    Returns True if supported files are found, False otherwise
    """
    try:
        files = os.listdir(directory)
        
        # Check for NDPI files
        ndpi_files = [f for f in files if f.lower().endswith('.ndpi')]
        if ndpi_files:
            print(f'Found NDPI files: {ndpi_files}')
            return True
        
        # Check for TIFF files (exclude those with "tile" in the name)
        tiff_files = [f for f in files if f.lower().endswith(('.tiff', '.tif')) and 'tile' not in f.lower()]
        if tiff_files:
            return True
        
        # Check for Envi pairs
        hdr_files = [f for f in files if f.endswith('.hdr')]
        
        # Check if each .hdr file has a corresponding data file
        for hdr_file in hdr_files:
            base_name = os.path.splitext(hdr_file)[0]
            # Common Envi data file extensions
            data_extensions = ['', '.dat', '.raw', '.bil', '.bip', '.bsq']
            
            for ext in data_extensions:
                data_file = base_name + ext
                if data_file in files and data_file != hdr_file:
                    print(f'Found Envi pair: {hdr_file} and {data_file}')
                    return True
                    
    except Exception as e:
        print(f'Error checking for supported files in {directory}: {str(e)}')
    
    return False

def add_ndpi_file(filename, path, preparation, data_type, Tissue_Images, db, user_id=None, created_by='system'):
    """
    Add NDPI file to database
    """
    # Use filename as sample ID for NDPI files
    sample_id = get_sample_id_from_filename(filename)
    
    parsed_preparation = get_preparation_from_path(path)
    if parsed_preparation is not None:
        preparation = parsed_preparation
    
    # Get spectrum type from path
    spectrum_type = get_spectrum_type_from_path(path)
    
    # Get stain type from path
    stain_type = get_stain_type_from_path(path)
    
    # Determine image type from path (default to VIS for NDPI)
    image_type = get_image_type_from_path(path) or "VIS"
    
    # Normalize path to use /mnt/archive instead of Z: drive
    sample_path = path.replace('\\', '/').replace('Z:', '/mnt/archive')
    
    new_tissue_image = Tissue_Images(
        sample_id=sample_id, 
        image_type=image_type, 
        directory=sample_path,
        filename=filename, 
        bands="", 
        dimensions="",  
        pixel_size="",  
        tissue_preparation=preparation,
        data_type=data_type,
        spectrum_type=spectrum_type,
        stain_type=stain_type,
        user_id=user_id,
        created_by=created_by,
        created_at=datetime.now()
    )
    
    # Check if path exists and set sync_path accordingly
    new_tissue_image.sync_path = os.path.exists(sample_path)
    
    # Check for duplicate
    repeated = Tissue_Images.query.filter(
        Tissue_Images.sample_id == sample_id,
        Tissue_Images.image_type == image_type,
        Tissue_Images.directory == sample_path,
        Tissue_Images.filename == filename,
        Tissue_Images.tissue_preparation == preparation,
        Tissue_Images.data_type == data_type
    ).first()
    
    if not repeated:
        try:
            db.session.add(new_tissue_image)
            db.session.flush()
            
            # Create audit log if function exists
            try:
                from app import create_audit_log
                create_audit_log('tissue_images', new_tissue_image.unique_id, 'CREATE', None, {
                    'sample_id': sample_id,
                    'image_type': image_type,
                    'directory': sample_path,
                    'filename': filename,
                    'tissue_preparation': preparation,
                    'data_type': data_type,
                    'spectrum_type': spectrum_type,
                    'stain_type': stain_type,
                    'created_by': created_by
                })
            except ImportError:
                pass
            
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            raise

def add_tiff_file(filename, path, preparation, data_type, Tissue_Images, db, user_id=None, created_by='system'):
    """
    Add TIFF file to database
    """
    # Use filename as sample ID for TIFF files
    sample_id = get_sample_id_from_filename(filename)
    
    parsed_preparation = get_preparation_from_path(path)
    if parsed_preparation is not None:
        preparation = parsed_preparation
    
    # Get spectrum type from path
    spectrum_type = get_spectrum_type_from_path(path)
    
    # Get stain type from path
    stain_type = get_stain_type_from_path(path)
    
    # Determine image type from path (default to VIS for TIFF)
    image_type = get_image_type_from_path(path) or "VIS"
    
    
    
    new_tissue_image = Tissue_Images(
        sample_id=sample_id, 
        image_type=image_type, 
        directory=sample_path,
        filename=filename, 
        bands="",  # TIFF files typically don't have hyperspectral band information
        dimensions="",  # Will be determined by the TIFF file itself
        pixel_size=pixel_size,
        tissue_preparation=preparation,
        data_type=data_type,
        spectrum_type=spectrum_type,
        stain_type=stain_type,
        user_id=user_id,
        created_by=created_by,
        created_at=datetime.now()
    )
    
    # Check if path exists and set sync_path accordingly
    new_tissue_image.sync_path = os.path.exists(sample_path)
    
    # Check for duplicate
    repeated = Tissue_Images.query.filter(
        Tissue_Images.sample_id == sample_id,
        Tissue_Images.image_type == image_type,
        Tissue_Images.directory == sample_path,
        Tissue_Images.filename == filename,
        Tissue_Images.tissue_preparation == preparation,
        Tissue_Images.data_type == data_type
    ).first()
    
    if not repeated:
        try:
            db.session.add(new_tissue_image)
            db.session.flush()
            
            # Create audit log if function exists
            try:
                from app import create_audit_log
                create_audit_log('tissue_images', new_tissue_image.unique_id, 'CREATE', None, {
                    'sample_id': sample_id,
                    'image_type': image_type,
                    'directory': sample_path,
                    'filename': filename,
                    'pixel_size': pixel_size,
                    'tissue_preparation': preparation,
                    'data_type': data_type,
                    'spectrum_type': spectrum_type,
                    'stain_type': stain_type,
                    'created_by': created_by
                })
            except ImportError:
                pass
            
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            raise

def add_visible(vis_folder, path, preparation, data_type, Tissue_Images, db, user_id=None, created_by='system'):
    
    # Use directory path to get sample ID instead of filename
    sample_id = get_sample_id_from_path(path)
    
    parsed_preparation = get_preparation_from_path(path)
    if parsed_preparation is not None:
        preparation = parsed_preparation
    
    # Get spectrum type from path
    spectrum_type = get_spectrum_type_from_path(path)
    
    # Get stain type from path
    stain_type = get_stain_type_from_path(path)
    
    # Determine image type from path (default to VIS)
    image_type = get_image_type_from_path(path) or "VIS"
    
    # Normalize path to use /mnt/archive instead of Z: drive
    sample_path = path.replace('\\', '/').replace('Z:', '/mnt/archive')
    
    sample_file = ""
    pixel_size = ""
    band_names = ""
    dimensions = ""
    acquisition_time = ""
    
    try:
        files = os.listdir(path)
        
        # First, look for .hdr file to extract metadata
        for file in files:
            ext = os.path.splitext(file)[-1].lower()
            if ext == ".hdr":
                f_path = os.path.join(path, file)
                try:
                    [band_names, pixel_size, dimensions, acquisition_time] = get_info(f_path)
                except Exception as e:
                    # Continue if unable to read HDR file
                    continue
                break
        
        # Then, find the main sample file (non-.hdr, non-.bsq)
        for file in files:
            ext = os.path.splitext(file)[-1].lower()
            if ext not in [".hdr", ".bsq"]:
                sample_file = file
                break
                
    except Exception as e:
        raise
    
    if not sample_file:
        return
    
    coress_ir = Tissue_Images.query.filter(Tissue_Images.sample_id == sample_id).first()
    
    new_tissue_image = Tissue_Images(
        sample_id=sample_id, 
        image_type=image_type, 
        directory=sample_path,
        filename=sample_file, 
        bands=band_names,
        dimensions=dimensions,
        pixel_size=pixel_size,
        tissue_preparation=preparation,
        data_type=data_type,
        spectrum_type=spectrum_type,
        stain_type=stain_type,
        acquisition_time=acquisition_time,
        user_id=user_id,
        created_by=created_by,
        created_at=datetime.now()
    )
    
    if coress_ir is not None:
        new_tissue_image.has_IR = coress_ir.unique_id
    
    # Check if path exists and set sync_path accordingly
    new_tissue_image.sync_path = os.path.exists(sample_path)
    
    # Check for duplicate
    repeated = Tissue_Images.query.filter(
        Tissue_Images.sample_id == sample_id,
        Tissue_Images.image_type == image_type,
        Tissue_Images.directory == sample_path,
        Tissue_Images.filename == sample_file,
        Tissue_Images.tissue_preparation == preparation,
        Tissue_Images.data_type == data_type
    ).first()
    
    if not repeated:
        try:
            db.session.add(new_tissue_image)
            db.session.flush()
            
            # Create audit log if function exists
            try:
                from app import create_audit_log
                create_audit_log('tissue_images', new_tissue_image.unique_id, 'CREATE', None, {
                    'sample_id': sample_id,
                    'image_type': image_type,
                    'directory': sample_path,
                    'filename': sample_file,
                    'bands': band_names,
                    'dimensions': dimensions,
                    'pixel_size': pixel_size,
                    'tissue_preparation': preparation,
                    'data_type': data_type,
                    'spectrum_type': spectrum_type,
                    'stain_type': stain_type,
                    'acquisition_time': acquisition_time,
                    'created_by': created_by
                })
            except ImportError:
                pass
            
            # Update corresponding IR record if it exists
            if coress_ir is not None:
                coress_ir.has_VIS = new_tissue_image.unique_id
                
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            raise

def add_ir(sample_id, path, preparation, data_type, fields, rows, sample_ids, Tissue_Images, db, user_id=None, created_by='system'):
    
    # Validate sample_id is not empty
    if not sample_id:
        sample_id = get_sample_id_from_path(path)
    
    parsed_preparation = get_preparation_from_path(path)
    if parsed_preparation is not None:
        preparation = parsed_preparation
    
    # Get spectrum type from path
    spectrum_type = get_spectrum_type_from_path(path)
    
    # Get stain type from path
    stain_type = get_stain_type_from_path(path)
    
    # Determine image type from path (default to IR for .hdr files)
    image_type = get_image_type_from_path(path) or "IR"
    
    # Normalize path to use /mnt/archive instead of Z: drive
    sample_path = path.replace('\\', '/').replace('Z:', '/mnt/archive')
    
    try:
        files = os.listdir(path)
    except Exception as e:
        raise
    
    for file in files:
        f_path = os.path.join(path, file)
        ext = os.path.splitext(file)[-1].lower()
        
        if ext == ".hdr":
            
            try:
                [band_names, pixel_size, dimensions, acquisition_time] = get_info(f_path)
            except Exception as e:
                continue
            
            coress_vis = Tissue_Images.query.filter(Tissue_Images.sample_id == sample_id).first()
            
            new_tissue_image = Tissue_Images(
                sample_id=sample_id, 
                image_type=image_type, 
                directory=sample_path,
                filename=file, 
                bands=band_names, 
                dimensions=dimensions,
                pixel_size=pixel_size, 
                tissue_preparation=preparation,
                data_type=data_type,
                spectrum_type=spectrum_type,
                stain_type=stain_type,
                acquisition_time=acquisition_time,
                user_id=user_id,
                created_by=created_by,
                created_at=datetime.now()
            )
            
            # Check if path exists and set sync_path accordingly
            new_tissue_image.sync_path = os.path.exists(sample_path)
            
            if coress_vis is not None:
                new_tissue_image.has_VIS = coress_vis.unique_id
                
            # Add CSV data if available
            if sample_id in sample_ids:
                try:
                    sample_idx = sample_ids.index(sample_id)
                    add_data_row = rows[sample_idx]
                    [organ_idx, proc_idx, bloc_idx, preop_idx, site_idx, reason_idx, interpret_idx] = get_idx(fields)
                    new_tissue_image.organ = add_data_row[organ_idx]
                    new_tissue_image.procedure = add_data_row[proc_idx]
                    new_tissue_image.block = add_data_row[bloc_idx]
                    new_tissue_image.preop_diagnosis = add_data_row[preop_idx]
                    new_tissue_image.site = add_data_row[site_idx]
                    new_tissue_image.reason_for_frozen = add_data_row[reason_idx]
                    new_tissue_image.interpretation = add_data_row[interpret_idx]
                except Exception as e:
                    pass
            # Check for duplicate
            repeated = Tissue_Images.query.filter(
                Tissue_Images.sample_id == sample_id,
                Tissue_Images.image_type == image_type,
                Tissue_Images.directory == sample_path,
                Tissue_Images.filename == file,
                Tissue_Images.tissue_preparation == preparation,
                Tissue_Images.data_type == data_type
            ).first()
            
            if not repeated:
                try:
                    db.session.add(new_tissue_image)
                    db.session.flush()
                    
                    # Create audit log if function exists
                    try:
                        from app import create_audit_log
                        create_audit_log('tissue_images', new_tissue_image.unique_id, 'CREATE', None, {
                            'sample_id': sample_id,
                            'image_type': image_type,
                            'directory': sample_path,
                            'filename': file,
                            'bands': band_names,
                            'dimensions': dimensions,
                            'pixel_size': pixel_size,
                            'tissue_preparation': preparation,
                            'data_type': data_type,
                            'spectrum_type': spectrum_type,
                            'stain_type': stain_type,
                            'acquisition_time': acquisition_time,
                            'created_by': created_by
                        })
                    except ImportError:
                        pass
                    
                    # Update corresponding VIS record if it exists
                    if coress_vis is not None:
                        coress_vis.has_IR = new_tissue_image.unique_id
                        
                    db.session.commit()
                except Exception as e:
                    db.session.rollback()
                    raise

def get_csv_info(filename):
    fields = []
    rows = []
    with open(filename, 'r') as csvfile:
        csvreader = csv.reader(csvfile)
        # extracting field names through first row
        fields = next(csvreader)
        # extracting each data row one by one
        for row in csvreader:
            rows.append(row)
    sample_id_idx = fields.index('Sample ID from John Sheet')
    samples_ids = [row[sample_id_idx] for row in rows]
    return [fields, rows, samples_ids]

def get_idx(fields):
    organ_idx = fields.index('Organ')
    proc_idx = fields.index('Procedure')
    bloc_idx = fields.index('Block')
    preop_idx = fields.index('Preop Diagnosis')
    site_idx = fields.index('Site')
    reason_idx = fields.index('Reason for Frozen')
    interpret_idx = fields.index('Interpretation')
    print([organ_idx, proc_idx, bloc_idx, preop_idx, site_idx, reason_idx, interpret_idx])
    return [organ_idx, proc_idx, bloc_idx, preop_idx, site_idx, reason_idx, interpret_idx]