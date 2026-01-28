#!/usr/bin/env python3
"""
Dry-run script to analyze what would be filtered without making changes.
This helps verify the filtering logic before applying it.
"""

import os
import sqlite3
import re
from collections import defaultdict

# Paths
DB_PATH = '/home/labuser/SocketInference/viewer/instance/tissue_images.db'
FROZEN_DIR = '/mnt/archive/Processed/Frozen/'
IR_DIR = '/mnt/archive/Processed/IR/'

def get_all_processed_folders():
    """Get all folders from Frozen and IR directories"""
    frozen_folders = set()
    ir_folders = set()
    
    if os.path.exists(FROZEN_DIR):
        frozen_folders = {f for f in os.listdir(FROZEN_DIR) 
                         if os.path.isdir(os.path.join(FROZEN_DIR, f))}
    
    if os.path.exists(IR_DIR):
        ir_folders = {f for f in os.listdir(IR_DIR) 
                     if os.path.isdir(os.path.join(IR_DIR, f))}
    
    return frozen_folders, ir_folders

def extract_base_sample_id(sample_id):
    """Extract base sample ID by removing _IR, _VIS, _HE suffixes"""
    base = re.sub(r'_(IR|VIS|HE)$', '', sample_id)
    return base

def check_if_frozen(sample_id, frozen_folders):
    """Check if a sample should be marked as frozen"""
    base_id = extract_base_sample_id(sample_id)
    
    if base_id in frozen_folders:
        return True
    
    for frozen_folder in frozen_folders:
        if base_id.startswith(frozen_folder) or frozen_folder.startswith(base_id):
            return True
    
    return False

def should_retain_entry(directory, sample_id, frozen_folders, ir_folders):
    """Determine if an entry should be retained"""
    if not directory:
        return False, None, "No directory path"
    
    # Normalize path - handle both Z: and /mnt/archive paths
    normalized_path = directory.replace('\\', '/').replace('Z:', '/mnt/archive')
    # Also handle /mnt/archive/Mayo paths
    normalized_path = normalized_path.replace('/mnt/archive/Mayo', '/mnt/archive')
    
    if '/Processed/' not in normalized_path:
        return False, None, "Not in Processed directory"
    
    path_parts = normalized_path.split('/Processed/')
    if len(path_parts) < 2:
        return False, None, "Invalid path structure"
    
    after_processed = path_parts[1]
    parts = [p for p in after_processed.split('/') if p]  # Filter out empty parts
    
    # Handle cases where files are directly in HE/VIS directories (not in subfolders)
    if len(parts) == 1 and parts[0] in ['HE', 'VIS']:
        # Extract base sample ID from the sample_id field
        base_sample = extract_base_sample_id(sample_id)
        # Remove _HE_REG, _VIS_REG, etc suffixes
        base_sample = base_sample.replace('_HE_REG', '').replace('_VIS_REG', '').replace('_HE', '').replace('_VIS', '')
        
        if base_sample in ir_folders or base_sample in frozen_folders:
            if check_if_frozen(base_sample, frozen_folders):
                return True, 'frozen', f"Exists in {parts[0]}/ (frozen source, base: {base_sample})"
            else:
                return True, 'ffpe', f"Exists in {parts[0]}/ (ffpe, base: {base_sample})"
        else:
            return False, None, f"{parts[0]} sample '{base_sample}' not found in IR or Frozen"
    
    if len(parts) < 2:
        return False, None, "Insufficient path depth"
    
    category = parts[0]  # Frozen, IR, HE, or VIS
    folder_name = parts[1]  # The actual sample folder
    
    # For Frozen directory
    if category == 'Frozen':
        if folder_name in frozen_folders:
            return True, 'frozen', f"Exists in Frozen/{folder_name}"
        else:
            return False, None, f"Frozen folder '{folder_name}' not found"
    
    # For IR directory
    elif category == 'IR':
        if folder_name in ir_folders:
            if check_if_frozen(folder_name, frozen_folders):
                return True, 'frozen', f"Exists in IR/{folder_name} (frozen source)"
            else:
                return True, 'ffpe', f"Exists in IR/{folder_name} (ffpe)"
        else:
            return False, None, f"IR folder '{folder_name}' not found"
    
    # For HE and VIS directories - they must correspond to an existing IR or Frozen folder
    elif category in ['HE', 'VIS']:
        # First try to find the base folder name without suffixes
        base_folder = folder_name.replace('_HE_REG', '').replace('_VIS_REG', '').replace('_HE', '').replace('_VIS', '')
        
        if base_folder in ir_folders or base_folder in frozen_folders:
            if check_if_frozen(base_folder, frozen_folders):
                return True, 'frozen', f"Exists in {category}/{folder_name} (frozen source)"
            else:
                return True, 'ffpe', f"Exists in {category}/{folder_name} (ffpe)"
        # Also check if the folder name itself exists
        elif folder_name in ir_folders or folder_name in frozen_folders:
            if check_if_frozen(folder_name, frozen_folders):
                return True, 'frozen', f"Exists in {category}/{folder_name} (frozen source)"
            else:
                return True, 'ffpe', f"Exists in {category}/{folder_name} (ffpe)"
        else:
            return False, None, f"{category} folder '{folder_name}' not found in IR or Frozen"
    
    return False, None, f"Category '{category}' not processed"

def analyze_database():
    """Analyze the database without making changes"""
    print("="*70)
    print("DATABASE FILTERING ANALYSIS (DRY RUN)")
    print("="*70)
    
    # Get processed folders
    print("\n1. Scanning processed directories...")
    frozen_folders, ir_folders = get_all_processed_folders()
    print(f"   Frozen folders: {len(frozen_folders)}")
    print(f"   IR folders: {len(ir_folders)}")
    
    # List frozen folders
    print(f"\n   Frozen folders:")
    for folder in sorted(frozen_folders):
        print(f"     - {folder}")
    
    # Connect to database
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Get total count
    cursor.execute("SELECT COUNT(*) FROM tissue__images")
    total_count = cursor.fetchone()[0]
    print(f"\n2. Total entries in database: {total_count}")
    
    # Analyze entries
    cursor.execute("""
        SELECT unique_id, sample_id, directory, tissue_preparation, 
               image_type, filename 
        FROM tissue__images 
        ORDER BY sample_id
    """)
    entries = cursor.fetchall()
    
    stats = {
        'retain_frozen': [],
        'retain_ffpe': [],
        'delete': [],
        'update_to_frozen': [],
        'update_to_ffpe': []
    }
    
    delete_reasons = defaultdict(int)
    
    print("\n3. Analyzing entries...")
    for unique_id, sample_id, directory, current_prep, image_type, filename in entries:
        should_retain, new_prep, reason = should_retain_entry(
            directory, sample_id, frozen_folders, ir_folders
        )
        
        if should_retain:
            if new_prep == 'frozen':
                stats['retain_frozen'].append((sample_id, directory, current_prep))
                if current_prep != 'frozen':
                    stats['update_to_frozen'].append((sample_id, directory, current_prep))
            else:  # ffpe
                stats['retain_ffpe'].append((sample_id, directory, current_prep))
                if current_prep != 'ffpe':
                    stats['update_to_ffpe'].append((sample_id, directory, current_prep))
        else:
            stats['delete'].append((sample_id, directory, reason))
            delete_reasons[reason] += 1
    
    conn.close()
    
    # Print summary
    print("\n" + "="*70)
    print("ANALYSIS SUMMARY")
    print("="*70)
    print(f"  Total entries:          {total_count}")
    print(f"  Will be retained:       {len(stats['retain_frozen']) + len(stats['retain_ffpe'])}")
    print(f"    - As frozen:          {len(stats['retain_frozen'])}")
    print(f"    - As ffpe:            {len(stats['retain_ffpe'])}")
    print(f"  Will be deleted:        {len(stats['delete'])}")
    print(f"  Will update to frozen:  {len(stats['update_to_frozen'])}")
    print(f"  Will update to ffpe:    {len(stats['update_to_ffpe'])}")
    
    # Show delete reasons
    if delete_reasons:
        print("\n  Deletion reasons:")
        for reason, count in sorted(delete_reasons.items(), key=lambda x: x[1], reverse=True):
            print(f"    - {reason}: {count}")
    
    # Show sample retained entries
    print("\n" + "="*70)
    print("SAMPLE RETAINED ENTRIES (first 10 of each type)")
    print("="*70)
    
    print("\n  Frozen samples:")
    for sample_id, directory, current_prep in stats['retain_frozen'][:10]:
        print(f"    {sample_id}: {directory}")
        if current_prep != 'frozen':
            print(f"      (will update from '{current_prep}' to 'frozen')")
    
    print(f"\n  FFPE samples:")
    for sample_id, directory, current_prep in stats['retain_ffpe'][:10]:
        print(f"    {sample_id}: {directory}")
        if current_prep != 'ffpe':
            print(f"      (will update from '{current_prep}' to 'ffpe')")
    
    # Show sample deleted entries
    print("\n" + "="*70)
    print("SAMPLE DELETED ENTRIES (first 10)")
    print("="*70)
    for sample_id, directory, reason in stats['delete'][:10]:
        print(f"  {sample_id}")
        print(f"    Directory: {directory}")
        print(f"    Reason: {reason}")
    
    print("\n" + "="*70)
    print("To proceed with actual filtering, run:")
    print("  python3 filter_database_by_processed.py")
    print("="*70)

if __name__ == '__main__':
    analyze_database()
