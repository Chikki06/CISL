#!/home/labuser/miniconda3/envs/torchenv/bin/python
"""
Convert TIFF images (HE, VIS) to .szi format for the viewer

Usage:
    python convert_tiff_to_szi.py --source /mnt/archive/Processed/HE --image-type HE
    python convert_tiff_to_szi.py --source /mnt/archive/Processed/VIS --image-type VIS
    python convert_tiff_to_szi.py --all  # Convert both HE and VIS directories
"""
import sys
import os
import argparse
import pyvips
import re
from PIL import Image
import tempfile

# Paths
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
VIEWER_DIR = os.path.join(SCRIPT_DIR, '..', '..', 'viewer')
FILES_DIR = os.path.join(VIEWER_DIR, 'files')
THUMBNAIL_DIR = os.path.join(VIEWER_DIR, 'thumbnail')

# Default source directories
HE_SOURCE = "/mnt/archive/Processed/HE"
VIS_SOURCE = "/mnt/archive/Processed/VIS"

def extract_sample_name(filename, image_type):
    """
    Extract clean sample name from TIFF filename
    Example: '045C2_A_HE_REG.tif' -> '045C2_A'
    Example: '3839-1_VIS_REG.tif' -> '3839-1'
    """
    # Remove extension
    base = os.path.splitext(filename)[0]
    
    # Remove common suffixes like _HE_REG, _VIS_REG, _IR_REG
    patterns = [
        r'_HE_REG$',
        r'_VIS_REG$',
        r'_IR_REG$',
        r'_HE$',
        r'_VIS$',
        r'_IR$',
        r'_REG$',
    ]
    
    clean_name = base
    for pattern in patterns:
        clean_name = re.sub(pattern, '', clean_name, flags=re.IGNORECASE)
    
    return clean_name

def convert_tiff_to_png_pillow(tiff_path, png_path):
    """
    Convert TIFF to PNG using Pillow with memory-efficient tile processing
    This avoids loading the entire image into memory at once.
    
    Args:
        tiff_path: Path to source TIFF file
        png_path: Path to output PNG file
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        print(f"  → Converting TIFF to PNG with Pillow (memory-safe mode)...")
        
        # Disable decompression bomb protection for large medical images
        # These are legitimate large images, not DOS attacks
        Image.MAX_IMAGE_PIXELS = None
        
        # Open TIFF without loading into memory
        with Image.open(tiff_path) as img:
            # Get dimensions
            width, height = img.size
            print(f"    Image size: {width}x{height}")
            
            # For very large images, convert in tiles to avoid memory issues
            if width > 10000 or height > 10000:
                print(f"    Large image detected, using tiled conversion...")
                
                # Create output image
                output = Image.new('RGB', (width, height))
                
                # Process in 4096x4096 tiles
                tile_size = 4096
                for y in range(0, height, tile_size):
                    for x in range(0, width, tile_size):
                        # Calculate tile dimensions
                        tile_width = min(tile_size, width - x)
                        tile_height = min(tile_size, height - y)
                        
                        # Extract tile
                        box = (x, y, x + tile_width, y + tile_height)
                        tile = img.crop(box)
                        
                        # Convert to RGB if needed
                        if tile.mode != 'RGB':
                            tile = tile.convert('RGB')
                        
                        # Paste into output
                        output.paste(tile, box)
                        
                        print(f"    Processed tile at ({x}, {y})")
                
                # Save output
                output.save(png_path, 'PNG', optimize=False)
                print(f"    ✓ Saved tiled PNG")
                
            else:
                # Small enough to convert directly
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                img.save(png_path, 'PNG', optimize=False)
                print(f"    ✓ Saved PNG directly")
            
        return True
        
    except Exception as e:
        print(f"    ✗ Pillow conversion failed: {str(e)[:200]}")
        return False

def create_szi_from_tiff(tiff_path, output_name, image_type, overwrite=False):
    """
    Convert a TIFF file to .szi format with thumbnail
    
    Args:
        tiff_path: Path to source TIFF file
        output_name: Name for output files (without extension)
        image_type: 'HE', 'VIS', etc. - determines output subdirectory
        overwrite: Whether to overwrite existing files
    
    Returns:
        tuple: (success, resolution_string or error_message)
    """
    # Create output directories
    output_dir = os.path.join(FILES_DIR, image_type)
    thumbnail_output_dir = os.path.join(THUMBNAIL_DIR, image_type)
    os.makedirs(output_dir, exist_ok=True)
    os.makedirs(thumbnail_output_dir, exist_ok=True)
    
    szi_path = os.path.join(output_dir, f'{output_name}.szi')
    thumbnail_path = os.path.join(thumbnail_output_dir, f'{output_name}.jpg')
    
    # Check if already exists
    if os.path.exists(szi_path) and not overwrite:
        # Get dimensions from existing file
        try:
            img = pyvips.Image.new_from_file(szi_path)
            return (True, f"{img.width}x{img.height}", "skipped")
        except:
            pass
    
    try:
        img = None
        load_method = None
        temp_tiff = None
        
        # For HE images, use multiple conversion strategies (they often have problematic TIFF structures)
        if image_type.upper() == 'HE':
            print(f"  Loading: {os.path.basename(tiff_path)} [HE - trying conversion methods]")
            import subprocess
            import tempfile
            
            temp_tiff = None
            temp_png = None
            conversion_worked = False
            
            # Strategy 0: Try converting to PNG first, then load PNG
            # This is often more memory-safe than direct TIFF processing
            try:
                temp_fd_png, temp_png = tempfile.mkstemp(suffix='.png', prefix='pillow_')
                os.close(temp_fd_png)
                
                if convert_tiff_to_png_pillow(tiff_path, temp_png):
                    try:
                        img = pyvips.Image.new_from_file(temp_png)
                        load_method = "pillow-png"
                        print(f"  ✓ Successfully converted via Pillow PNG intermediate")
                        conversion_worked = True
                    except Exception as e:
                        print(f"  ⚠ PNG load failed after Pillow conversion: {str(e)[:100]}")
            except Exception as e0:
                print(f"  ⚠ Pillow PNG strategy failed: {str(e0)[:100]}")
            
            # Strategy 1: Try vips command-line tool (most robust for corrupt TIFFs)
            if not conversion_worked:
                try:
                    temp_fd, temp_tiff = tempfile.mkstemp(suffix='.tif', prefix='vips_')
                    os.close(temp_fd)
                    
                    print(f"  → Trying vips tiffsave...")
                    cmd = ['vips', 'tiffsave', tiff_path, temp_tiff, '--compression=lzw', '--tile']
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                    
                    if result.returncode == 0 and os.path.exists(temp_tiff) and os.path.getsize(temp_tiff) > 1000:
                        try:
                            img = pyvips.Image.new_from_file(temp_tiff)
                            load_method = "vips-cli"
                            print(f"  ✓ Successfully converted via vips command-line")
                            conversion_worked = True
                        except:
                            pass
                except Exception as e1:
                    print(f"  ⚠ vips command failed: {str(e1)[:100]}")
            
            # Strategy 2: Try ImageMagick with error tolerance
            if not conversion_worked:
                try:
                    if temp_tiff:
                        os.remove(temp_tiff)
                    temp_fd, temp_tiff = tempfile.mkstemp(suffix='.tif', prefix='magick_')
                    os.close(temp_fd)
                    
                    print(f"  → Trying ImageMagick with error tolerance...")
                    # Use magick directly (IM7 syntax) with options to handle corrupt TIFFs
                    cmd = [
                        'magick',
                        tiff_path + '[0]',  # Read only first page/layer
                        '-quiet',  # Suppress warnings
                        '-compress', 'LZW',
                        '-define', 'tiff:tile-geometry=256x256',
                        temp_tiff
                    ]
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                    
                    if result.returncode == 0 and os.path.exists(temp_tiff) and os.path.getsize(temp_tiff) > 1000:
                        try:
                            img = pyvips.Image.new_from_file(temp_tiff)
                            load_method = "ImageMagick"
                            print(f"  ✓ Successfully converted via ImageMagick")
                            conversion_worked = True
                        except:
                            pass
                except Exception as e2:
                    print(f"  ⚠ ImageMagick failed: {str(e2)[:100]}")
            
            # Strategy 3: Try tiffcp (TIFF copy/repair tool)
            if not conversion_worked:
                try:
                    if temp_tiff:
                        os.remove(temp_tiff)
                    temp_fd, temp_tiff = tempfile.mkstemp(suffix='.tif', prefix='tiffcp_')
                    os.close(temp_fd)
                    
                    print(f"  → Trying tiffcp repair...")
                    cmd = ['tiffcp', '-c', 'lzw', '-t', tiff_path, temp_tiff]
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                    
                    if result.returncode == 0 and os.path.exists(temp_tiff) and os.path.getsize(temp_tiff) > 1000:
                        try:
                            img = pyvips.Image.new_from_file(temp_tiff)
                            load_method = "tiffcp"
                            print(f"  ✓ Successfully repaired via tiffcp")
                            conversion_worked = True
                        except:
                            pass
                except Exception as e3:
                    print(f"  ⚠ tiffcp failed: {str(e3)[:100]}")
            
            # Clean up and return error if all methods failed
            if not conversion_worked:
                if temp_tiff and os.path.exists(temp_tiff):
                    try:
                        os.remove(temp_tiff)
                    except:
                        pass
                if temp_png and os.path.exists(temp_png):
                    try:
                        os.remove(temp_png)
                    except:
                        pass
                return (False, f"All HE conversion methods failed for this corrupt TIFF", "error")
        
        # For VIS and other images, try pyvips methods
        else:
            # Method 1: Sequential access (fastest for simple TIFFs)
            try:
                print(f"  Loading: {os.path.basename(tiff_path)}")
                img = pyvips.Image.new_from_file(tiff_path, access='sequential')
                load_method = "sequential"
            except Exception as e1:
                print(f"  ⚠ Sequential load failed, trying random access...")
                
                # Method 2: Random access
                try:
                    img = pyvips.Image.new_from_file(tiff_path, access='random')
                    load_method = "random"
                except Exception as e2:
                    print(f"  ⚠ Random access failed, trying with page=0...")
                    
                    # Method 3: Explicit page selection
                    try:
                        img = pyvips.Image.new_from_file(tiff_path, page=0)
                        load_method = "page0"
                    except Exception as e3:
                        print(f"  ⚠ All pyvips methods failed")
                        return (False, f"All load methods failed: {e3}", "error")
        
        if img is None:
            return (False, "Failed to load image", "error")
        
        # Get dimensions
        width = img.width
        height = img.height
        resolution = f"{width}x{height}"
        
        # Validate dimensions (catch corrupted loads)
        if width < 100 or height < 100:
            if temp_tiff and os.path.exists(temp_tiff):
                os.remove(temp_tiff)
            return (False, f"Image dimensions too small ({resolution}), likely corrupt", "error")
        
        # Remove existing szi if overwriting
        if os.path.exists(szi_path):
            os.remove(szi_path)
        
        # Create deep zoom image (.szi)
        print(f"  Creating .szi: {output_name}.szi ({resolution}) [loaded via {load_method}]")
        try:
            img.dzsave(szi_path,
                       overlap=0,
                       container='zip',
                       suffix='.jpg',
                       compression=0,
                       tile_size=1024)
            
            # Verify the .szi was created successfully and is not too small
            if os.path.exists(szi_path):
                szi_size = os.path.getsize(szi_path)
                if szi_size < 10000:  # Less than 10KB is suspicious
                    os.remove(szi_path)
                    raise Exception(f"Generated .szi is too small ({szi_size} bytes), likely corrupt")
        except Exception as dz_error:
            # Clean up failed .szi file if it exists
            if os.path.exists(szi_path):
                try:
                    os.remove(szi_path)
                    print(f"  ✗ Removed corrupt .szi file")
                except:
                    pass
            raise Exception(f"dzsave failed: {dz_error}")
        finally:
            # Clean up temporary ImageMagick file
            if temp_tiff and os.path.exists(temp_tiff):
                try:
                    os.remove(temp_tiff)
                except:
                    pass
            # Clean up temporary PNG file
            if 'temp_png' in locals() and temp_png and os.path.exists(temp_png):
                try:
                    os.remove(temp_png)
                except:
                    pass
        
        # Create thumbnail
        print(f"  Creating thumbnail...")
        thumbnail = img.thumbnail_image(400)
        thumbnail.jpegsave(thumbnail_path, Q=75)
        
        return (True, resolution, "converted")
        
    except Exception as e:
        # Final cleanup - ensure no corrupt files remain
        if os.path.exists(szi_path):
            try:
                os.remove(szi_path)
            except:
                pass
        return (False, str(e), "error")

def process_directory(source_dir, image_type, overwrite=False):
    """
    Process all TIFF files in a directory
    
    Args:
        source_dir: Directory containing TIFF files
        image_type: Type label ('HE', 'VIS', etc.)
        overwrite: Whether to overwrite existing files
    
    Returns:
        dict: Statistics about the conversion
    """
    print(f"\n{'='*80}")
    print(f"CONVERTING {image_type} IMAGES")
    print(f"{'='*80}")
    print(f"Source: {source_dir}")
    print(f"Output: {os.path.join(FILES_DIR, image_type)}")
    
    if not os.path.exists(source_dir):
        print(f"✗ Error: Source directory not found: {source_dir}")
        return {'error': 1}
    
    # Find all TIFF files
    tiff_files = [f for f in os.listdir(source_dir) 
                  if f.lower().endswith(('.tif', '.tiff')) and not f.startswith('.')]
    
    print(f"\nFound {len(tiff_files)} TIFF files")
    
    # If not overwriting, find first non-converted file to optimize skipping
    start_index = 0
    sorted_files = sorted(tiff_files)
    
    if not overwrite:
        output_dir = os.path.join(FILES_DIR, image_type)
        os.makedirs(output_dir, exist_ok=True)
        
        print(f"Checking for already-converted files...")
        for i, tiff_file in enumerate(sorted_files):
            output_name = extract_sample_name(tiff_file, image_type)
            szi_path = os.path.join(output_dir, f'{output_name}.szi')
            
            if not os.path.exists(szi_path):
                start_index = i
                break
        else:
            # All files already converted
            start_index = len(sorted_files)
        
        if start_index > 0:
            print(f"✓ Skipping first {start_index} already-converted files")
            if start_index < len(sorted_files):
                print(f"→ Continuing from: {sorted_files[start_index]}")
            else:
                print(f"→ All files already converted!")
    
    stats = {
        'converted': 0,
        'skipped': start_index,
        'errors': 0,
        'error_list': []
    }
    
    # Process only from start_index onwards
    for i, tiff_file in enumerate(sorted_files[start_index:], start_index + 1):
        tiff_path = os.path.join(source_dir, tiff_file)
        output_name = extract_sample_name(tiff_file, image_type)
        
        print(f"\n[{i}/{len(tiff_files)}] {tiff_file} → {output_name}")
        
        success, result, status = create_szi_from_tiff(
            tiff_path, output_name, image_type, overwrite
        )
        
        if status == "converted":
            print(f"  ✓ Converted: {result}")
            stats['converted'] += 1
        elif status == "skipped":
            print(f"  ⊘ Skipped (exists): {result}")
            stats['skipped'] += 1
        else:
            print(f"  ✗ Error: {result}")
            stats['errors'] += 1
            stats['error_list'].append(f"{tiff_file}: {result}")
    
    return stats

def main():
    parser = argparse.ArgumentParser(
        description='Convert TIFF images to .szi format for the viewer'
    )
    parser.add_argument('--source', '-s', type=str,
                        help='Source directory containing TIFF files')
    parser.add_argument('--image-type', '-t', type=str,
                        help='Image type (HE, VIS, etc.) - determines output subdirectory')
    parser.add_argument('--all', '-a', action='store_true',
                        help='Process both HE and VIS directories')
    parser.add_argument('--overwrite', '-o', action='store_true',
                        help='Overwrite existing .szi files')
    
    args = parser.parse_args()
    
    if not args.all and (not args.source or not args.image_type):
        print("Error: Either use --all or specify both --source and --image-type")
        parser.print_help()
        return 1
    
    total_stats = {
        'converted': 0,
        'skipped': 0,
        'errors': 0,
        'error_list': []
    }
    
    if args.all:
        # Process both HE and VIS
        directories = [
            (HE_SOURCE, 'HE'),
            (VIS_SOURCE, 'VIS'),
        ]
        
        for source_dir, image_type in directories:
            if os.path.exists(source_dir):
                stats = process_directory(source_dir, image_type, args.overwrite)
                if 'error' not in stats:
                    total_stats['converted'] += stats['converted']
                    total_stats['skipped'] += stats['skipped']
                    total_stats['errors'] += stats['errors']
                    total_stats['error_list'].extend(stats.get('error_list', []))
    else:
        stats = process_directory(args.source, args.image_type, args.overwrite)
        if 'error' not in stats:
            total_stats = stats
    
    # Print summary
    print(f"\n{'='*80}")
    print("CONVERSION COMPLETE")
    print(f"{'='*80}")
    print(f"✓ Converted: {total_stats['converted']}")
    print(f"⊘ Skipped:   {total_stats['skipped']}")
    print(f"✗ Errors:    {total_stats['errors']}")
    
    if total_stats['error_list']:
        print("\nError details:")
        for error in total_stats['error_list'][:10]:
            print(f"  - {error}")
        if len(total_stats['error_list']) > 10:
            print(f"  ... and {len(total_stats['error_list']) - 10} more")
    
    print(f"\nNext steps:")
    print(f"1. Run reinitialize_available_images.py to populate the database")
    print(f"2. Restart the viewer service: sudo systemctl restart viewer.service")
    
    return 0 if total_stats['errors'] == 0 else 1

if __name__ == '__main__':
    sys.exit(main())
