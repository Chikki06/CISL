#!/usr/bin/env python3
"""
Script to filter the tissue_images database to only include entries that exist in:
- /mnt/archive/Processed/Frozen/
- /mnt/archive/Processed/IR/

Rules:
1. Backup the current database first
2. If a sample's parent folder exists in Frozen, mark as 'frozen'
3. Otherwise, mark as 'ffpe'
4. Only retain entries that exist in these processed directories
"""

import os
import shutil
import sqlite3
from datetime import datetime
import re

# Paths
DB_PATH = '/home/labuser/SocketInference/viewer/instance/tissue_images.db'
FROZEN_DIR = '/mnt/archive/Processed/Frozen/'
IR_DIR = '/mnt/archive/Processed/IR/'
PROCESSED_DIR = '/mnt/archive/Processed/'

def backup_database():
    """Create a timestamped backup of the database"""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_path = f"{DB_PATH}.backup_{timestamp}"
    shutil.copy2(DB_PATH, backup_path)
    print(f"✓ Database backed up to: {backup_path}")
    return backup_path

def get_all_processed_folders():
    """Get all folders from Frozen and IR directories"""
    frozen_folders = set()
    ir_folders = set()
    
    # Get Frozen folders
    if os.path.exists(FROZEN_DIR):
        frozen_folders = {f for f in os.listdir(FROZEN_DIR) 
                         if os.path.isdir(os.path.join(FROZEN_DIR, f))}
        print(f"✓ Found {len(frozen_folders)} folders in Frozen/")
    
    # Get IR folders
    if os.path.exists(IR_DIR):
        ir_folders = {f for f in os.listdir(IR_DIR) 
                     if os.path.isdir(os.path.join(IR_DIR, f))}
        print(f"✓ Found {len(ir_folders)} folders in IR/")
    
    return frozen_folders, ir_folders

def extract_base_sample_id(sample_id):
    """
    Extract base sample ID from various formats:
    - 6209_Endomyomet -> 6209_Endomyomet
    - 6209_Endomyomet_IR -> 6209_Endomyomet
    - 6209_Endomyomet_VIS -> 6209_Endomyomet
    - 6248_Breast-1 -> 6248_Breast-1
    - Prostate_6223-4 -> Prostate_6223-4
    """
    # Remove _IR, _VIS, _HE suffixes
    base = re.sub(r'_(IR|VIS|HE)$', '', sample_id)
    return base

def check_if_frozen(sample_id, frozen_folders):
    """
    Check if a sample should be marked as frozen based on frozen_folders
    """
    base_id = extract_base_sample_id(sample_id)
    
    # Direct match
    if base_id in frozen_folders:
        return True
    
    # Check if any frozen folder is a prefix of this sample
    for frozen_folder in frozen_folders:
        if base_id.startswith(frozen_folder) or frozen_folder.startswith(base_id):
            return True
    
    return False

def should_retain_entry(directory, sample_id, frozen_folders, ir_folders):
    """
    Determine if an entry should be retained based on processed directories
    Returns: (should_retain, preparation_type)
    """
    if not directory:
        return False, None
    
    # Normalize path - handle both Z: and /mnt/archive paths
    normalized_path = directory.replace('\\', '/').replace('Z:', '/mnt/archive')
    # Also handle /mnt/archive/Mayo paths
    normalized_path = normalized_path.replace('/mnt/archive/Mayo', '/mnt/archive')
    
    # Check if path is under Processed
    if '/Processed/' not in normalized_path:
        return False, None
    
    # Extract the relevant folder name from path
    # e.g., /mnt/archive/Processed/IR/045C2_A -> 045C2_A
    # e.g., /mnt/archive/Processed/Frozen/6209_Endomyomet -> 6209_Endomyomet
    
    path_parts = normalized_path.split('/Processed/')
    if len(path_parts) < 2:
        return False, None
    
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
                return True, 'frozen'
            else:
                return True, 'ffpe'
        else:
            return False, None
    
    if len(parts) < 2:
        return False, None
    
    # parts[0] should be 'Frozen', 'IR', 'HE', or 'VIS'
    # parts[1] should be the folder name
    category = parts[0]
    folder_name = parts[1]
    
    # Check if this folder exists in our processed directories
    if category == 'Frozen':
        if folder_name in frozen_folders:
            return True, 'frozen'
    elif category == 'IR':
        if folder_name in ir_folders:
            # Check if this sample is from a frozen source
            if check_if_frozen(folder_name, frozen_folders):
                return True, 'frozen'
            else:
                return True, 'ffpe'
    elif category in ['HE', 'VIS']:
        # For HE/VIS, check if the folder exists in IR or Frozen
        # First try to find the base folder name without suffixes
        base_folder = folder_name.replace('_HE_REG', '').replace('_VIS_REG', '').replace('_HE', '').replace('_VIS', '')
        
        if base_folder in ir_folders or base_folder in frozen_folders:
            if check_if_frozen(base_folder, frozen_folders):
                return True, 'frozen'
            else:
                return True, 'ffpe'
        # Also check if the folder name itself exists
        elif folder_name in ir_folders or folder_name in frozen_folders:
            if check_if_frozen(folder_name, frozen_folders):
                return True, 'frozen'
            else:
                return True, 'ffpe'
    
    return False, None

def filter_database():
    """Main function to filter the database"""
    print("="*60)
    print("Database Filtering Script")
    print("="*60)
    
    # Step 1: Backup
    backup_path = backup_database()
    
    # Step 2: Get processed folders
    print("\nScanning processed directories...")
    frozen_folders, ir_folders = get_all_processed_folders()
    
    # Step 3: Connect to database
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Get total count
    cursor.execute("SELECT COUNT(*) FROM tissue__images")
    total_count = cursor.fetchone()[0]
    print(f"\n✓ Total entries in database: {total_count}")
    
    # Step 4: Analyze entries
    cursor.execute("SELECT unique_id, sample_id, directory, tissue_preparation FROM tissue__images")
    entries = cursor.fetchall()
    
    to_delete = []
    to_update_frozen = []
    to_update_ffpe = []
    retained_count = 0
    
    print("\nAnalyzing entries...")
    for unique_id, sample_id, directory, current_prep in entries:
        should_retain, new_prep = should_retain_entry(directory, sample_id, frozen_folders, ir_folders)
        
        if should_retain:
            retained_count += 1
            # Check if we need to update the preparation type
            if new_prep and new_prep != current_prep:
                if new_prep == 'frozen':
                    to_update_frozen.append(unique_id)
                else:
                    to_update_ffpe.append(unique_id)
        else:
            to_delete.append(unique_id)
    
    print(f"\n✓ Entries to retain: {retained_count}")
    print(f"✓ Entries to delete: {len(to_delete)}")
    print(f"✓ Entries to update to 'frozen': {len(to_update_frozen)}")
    print(f"✓ Entries to update to 'ffpe': {len(to_update_ffpe)}")
    
    # Step 5: Confirm with user
    print("\n" + "="*60)
    print("SUMMARY:")
    print(f"  Original entries: {total_count}")
    print(f"  Will be retained: {retained_count}")
    print(f"  Will be deleted:  {len(to_delete)}")
    print(f"  Update to frozen: {len(to_update_frozen)}")
    print(f"  Update to ffpe:   {len(to_update_ffpe)}")
    print("="*60)
    
    response = input("\nProceed with filtering? (yes/no): ").strip().lower()
    
    if response != 'yes':
        print("❌ Operation cancelled")
        conn.close()
        return
    
    # Step 6: Update preparations
    if to_update_frozen:
        print(f"\nUpdating {len(to_update_frozen)} entries to 'frozen'...")
        cursor.executemany(
            "UPDATE tissue__images SET tissue_preparation = 'frozen' WHERE unique_id = ?",
            [(uid,) for uid in to_update_frozen]
        )
    
    if to_update_ffpe:
        print(f"Updating {len(to_update_ffpe)} entries to 'ffpe'...")
        cursor.executemany(
            "UPDATE tissue__images SET tissue_preparation = 'ffpe' WHERE unique_id = ?",
            [(uid,) for uid in to_update_ffpe]
        )
    
    # Step 7: Delete entries
    if to_delete:
        print(f"\nDeleting {len(to_delete)} entries...")
        # Delete in batches of 500 to avoid SQL limits
        batch_size = 500
        for i in range(0, len(to_delete), batch_size):
            batch = to_delete[i:i+batch_size]
            placeholders = ','.join(['?'] * len(batch))
            cursor.execute(
                f"DELETE FROM tissue__images WHERE unique_id IN ({placeholders})",
                batch
            )
            if (i + batch_size) % 5000 == 0:
                print(f"  Deleted {i + batch_size} entries...")
    
    # Commit changes
    conn.commit()
    
    # Verify final count
    cursor.execute("SELECT COUNT(*) FROM tissue__images")
    final_count = cursor.fetchone()[0]
    
    # Get counts by preparation type
    cursor.execute("SELECT tissue_preparation, COUNT(*) FROM tissue__images GROUP BY tissue_preparation")
    prep_counts = cursor.fetchall()
    
    conn.close()
    
    print("\n" + "="*60)
    print("✓ FILTERING COMPLETE")
    print("="*60)
    print(f"  Original entries: {total_count}")
    print(f"  Final entries:    {final_count}")
    print(f"  Deleted:          {total_count - final_count}")
    print("\nBreakdown by preparation type:")
    for prep, count in prep_counts:
        print(f"  {prep or 'NULL'}: {count}")
    print(f"\n  Backup saved at: {backup_path}")
    print("="*60)

if __name__ == '__main__':
    filter_database()
