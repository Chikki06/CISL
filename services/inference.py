"""
Folder monitoring script for inference
Watches for new folders and triggers inference when stable
Single-threaded processing with proper queue management and error handling
"""
import sys
import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import subprocess
import os
from pathlib import Path
from queue import Queue
import threading

# Fix Windows console encoding for Unicode characters
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except:
        pass

class FolderHandler(FileSystemEventHandler):
    def __init__(self, model_num, watch_path):
        self.model_num = model_num
        self.watch_path = Path(watch_path).resolve()
        self.queue = Queue()
        self.current_process = None
        self.lock = threading.Lock()
        self.is_processing = False
        self.processing_thread_alive = True
        
        # Paths
        self.project_root = Path("C:/Users/CislUser/SocketInference-master")
        self.src_path = self.project_root / "inference-project/src"
        
        # Folder monitoring for stability
        self.folder_last_modified = {}
        self.stability_delay = 3
        
        # For IR+VIS, track pending folders
        self.pending_folders = {}
        self.processed_folders = set()
        
        # Track which folders we've seen to avoid duplicate processing
        self.seen_folders = set()
        
        self.print_header("Inference Monitor Initialization")
        print(f"Watch Path: {self.watch_path}")
        print(f"Model Type: {'IR+VIS' if self.model_num == '1' else 'IR'}")
        print(f"Source Path: {self.src_path}")
        self.print_separator()
        
        # Check for existing folders on startup (but don't process)
        self.check_existing_folders()

    def print_header(self, title):
        """Print a formatted header"""
        print(f"\n{'='*70}")
        print(f"  {title}")
        print(f"{'='*70}")
        sys.stdout.flush()

    def print_separator(self):
        """Print a separator line"""
        print(f"{'-'*70}")
        sys.stdout.flush()

    def print_status(self, message, prefix="INFO"):
        """Print a formatted status message"""
        timestamp = time.strftime('%H:%M:%S')
        print(f"[{timestamp}] [{prefix}] {message}")
        sys.stdout.flush()

    def check_existing_folders(self):
        """Check for folders that already exist in the watch directory - SKIP PROCESSING"""
        try:
            self.print_status("Scanning for existing folders...")
            
            if not self.watch_path.exists():
                self.watch_path.mkdir(parents=True, exist_ok=True)
                self.print_status("Watch directory created", "SETUP")
                return
            
            folders = [f for f in self.watch_path.iterdir() if f.is_dir()]
            
            # Filter out _VIS folders if model is IR only
            if self.model_num == "0":
                folders = [f for f in folders if not f.name.endswith("_VIS")]
            
            if folders:
                self.print_status(f"Found {len(folders)} existing folder(s) - SKIPPING", "SCAN")
                for folder in folders:
                    print(f"  - {folder.name}")
                    # Mark as seen but NOT processed
                    self.seen_folders.add(str(folder))
                    
                self.print_status("Use 'Process All Folders' button to process existing folders", "INFO")
            else:
                self.print_status("No existing folders found", "SCAN")
                    
        except Exception as e:
            self.print_status(f"Error scanning folders: {str(e)}", "ERROR")
            
    def process_all_existing_folders(self):
        """Queue all existing folders for processing"""
        try:
            if not self.watch_path.exists():
                self.print_status("Watch directory does not exist", "ERROR")
                return
            
            folders = [f for f in self.watch_path.iterdir() if f.is_dir()]
            
            # Filter out _VIS folders if model is IR only
            if self.model_num == "0":
                folders = [f for f in folders if not f.name.endswith("_VIS")]
            
            if not folders:
                self.print_status("No folders found to process", "INFO")
                return
            
            self.print_header("Processing All Existing Folders")
            
            if self.model_num == "1":
                # For IR+VIS, pair up folders
                base_names = set()
                for folder in folders:
                    if folder.name.endswith("_VIS"):
                        base_names.add(folder.name[:-4])
                    else:
                        base_names.add(folder.name)
                
                queued_count = 0
                for base_name in sorted(base_names):
                    ir_folder = self.watch_path / base_name
                    vis_folder = self.watch_path / f"{base_name}_VIS"
                    
                    if ir_folder.exists() and vis_folder.exists():
                        self.print_status(f"Queuing: {base_name} + {base_name}_VIS", "QUEUE")
                        self.queue.put((ir_folder, vis_folder))
                        self.processed_folders.add(base_name)
                        queued_count += 1
                    else:
                        self.print_status(f"Incomplete pair, skipping: {base_name}", "WARNING")
                
                self.print_status(f"Queued {queued_count} folder pair(s) for processing", "SUCCESS")
            else:
                # For IR only
                queued_count = 0
                for folder in sorted(folders):
                    self.print_status(f"Queuing: {folder.name}", "QUEUE")
                    self.queue.put((folder,))
                    self.processed_folders.add(folder.name)
                    queued_count += 1
                
                self.print_status(f"Queued {queued_count} folder(s) for processing", "SUCCESS")
            
            self.print_separator()
                    
        except Exception as e:
            self.print_status(f"Error queuing folders: {str(e)}", "ERROR")
            import traceback
            print(traceback.format_exc())
            sys.stdout.flush()

    def on_created(self, event):
        """Handle folder creation events"""
        try:
            if not event.is_directory:
                return
                
            folder_path = Path(event.src_path).resolve()
            
            # Verify this is a direct child of watch_path
            if folder_path.parent != self.watch_path:
                return
            
            # Skip if we already saw this folder
            if str(folder_path) in self.seen_folders:
                return
            
            self.seen_folders.add(str(folder_path))
            folder_name = folder_path.name
            
            # Skip _VIS folders if model is IR only
            if self.model_num == "0" and folder_name.endswith("_VIS"):
                self.print_status(f"Ignoring VIS folder (IR mode): {folder_name}", "SKIP")
                return
            
            self.print_status(f"New folder detected: {folder_name}", "EVENT")
            
            if self.model_num == "1":
                self.handle_irvis_folder(folder_path)
            else:
                self.monitor_folder_stability(folder_path)
                
        except Exception as e:
            self.print_status(f"Error in on_created: {str(e)}", "ERROR")
            import traceback
            print(traceback.format_exc())
            sys.stdout.flush()

    def on_modified(self, event):
        """Track folder modifications to determine stability"""
        try:
            if event.is_directory:
                folder_path = Path(event.src_path).resolve()
                if folder_path.parent == self.watch_path:
                    self.folder_last_modified[str(folder_path)] = time.time()
        except Exception as e:
            pass

    def handle_irvis_folder(self, folder_path):
        """Handle IR+VIS folder pairing logic"""
        folder_name = folder_path.name
        parent = folder_path.parent
        
        if folder_name.endswith("_VIS"):
            base_name = folder_name[:-4]
            ir_folder = parent / base_name
            
            self.print_status(f"VIS folder detected: {folder_name}", "IR+VIS")
            
            if ir_folder.exists() and str(ir_folder) in self.seen_folders:
                self.print_status(f"IR pair found: {base_name}", "IR+VIS")
                if base_name not in self.processed_folders:
                    self.monitor_folder_stability((ir_folder, folder_path))
                    self.processed_folders.add(base_name)
                else:
                    self.print_status(f"Already processed: {base_name}", "SKIP")
            else:
                if base_name not in self.pending_folders:
                    self.pending_folders[base_name] = {
                        'ir': None,
                        'vis': folder_path,
                        'timestamp': time.time()
                    }
                    self.print_status(f"Waiting for IR pair: {base_name}", "PENDING")
                    threading.Thread(
                        target=self.wait_for_pair,
                        args=(base_name,),
                        daemon=True
                    ).start()
        else:
            base_name = folder_name
            vis_folder = parent / f"{base_name}_VIS"
            
            self.print_status(f"IR folder detected: {folder_name}", "IR+VIS")
            
            if vis_folder.exists() and str(vis_folder) in self.seen_folders:
                self.print_status(f"VIS pair found: {base_name}_VIS", "IR+VIS")
                if base_name not in self.processed_folders:
                    self.monitor_folder_stability((folder_path, vis_folder))
                    self.processed_folders.add(base_name)
                else:
                    self.print_status(f"Already processed: {base_name}", "SKIP")
            else:
                if base_name not in self.pending_folders:
                    self.pending_folders[base_name] = {
                        'ir': folder_path,
                        'vis': None,
                        'timestamp': time.time()
                    }
                    self.print_status(f"Waiting for VIS pair: {base_name}_VIS", "PENDING")
                    threading.Thread(
                        target=self.wait_for_pair,
                        args=(base_name,),
                        daemon=True
                    ).start()

    def wait_for_pair(self, base_name, timeout=30):
        """Wait for the paired folder to appear"""
        start_time = time.time()
        parent = self.watch_path
        
        while time.time() - start_time < timeout:
            if base_name not in self.pending_folders:
                return
                
            pending = self.pending_folders[base_name]
            
            if pending['ir'] is None:
                ir_folder = parent / base_name
                if ir_folder.exists() and str(ir_folder) in self.seen_folders:
                    self.print_status(f"IR pair arrived: {base_name}", "IR+VIS")
                    pending['ir'] = ir_folder
                    
            if pending['vis'] is None:
                vis_folder = parent / f"{base_name}_VIS"
                if vis_folder.exists() and str(vis_folder) in self.seen_folders:
                    self.print_status(f"VIS pair arrived: {base_name}_VIS", "IR+VIS")
                    pending['vis'] = vis_folder
            
            if pending['ir'] and pending['vis']:
                self.print_status(f"Complete pair ready: {base_name}", "IR+VIS")
                self.monitor_folder_stability((pending['ir'], pending['vis']))
                self.processed_folders.add(base_name)
                del self.pending_folders[base_name]
                return
                
            time.sleep(1)
        
        self.print_status(f"Timeout waiting for pair: {base_name}", "WARNING")
        if base_name in self.pending_folders:
            del self.pending_folders[base_name]

    def monitor_folder_stability(self, folders):
        """Add folder(s) to monitoring queue for stability check"""
        if isinstance(folders, tuple):
            for folder in folders:
                self.folder_last_modified[str(folder)] = time.time()
            folder_names = f"{folders[0].name} + {folders[1].name}"
        else:
            self.folder_last_modified[str(folders)] = time.time()
            folder_names = folders.name
        
        self.print_status(f"Monitoring stability: {folder_names}", "STABILITY")
        
        threading.Thread(
            target=self.check_stability_and_queue,
            args=(folders,),
            daemon=True
        ).start()

    def check_stability_and_queue(self, folders):
        """Wait for folder(s) to be stable before adding to processing queue"""
        if isinstance(folders, tuple):
            folder_paths = folders
        else:
            folder_paths = (folders,)
        
        stable_checks = 0
        required_stable_checks = 3
        
        while stable_checks < required_stable_checks:
            time.sleep(1)
            
            current_time = time.time()
            all_stable = True
            
            for folder in folder_paths:
                last_mod = self.folder_last_modified.get(str(folder), 0)
                if current_time - last_mod < self.stability_delay:
                    all_stable = False
                    stable_checks = 0
                    break
            
            if all_stable:
                stable_checks += 1
        
        # Verify folders exist and have content
        all_exist = all(folder.exists() for folder in folder_paths)
        has_content = all(any(folder.iterdir()) for folder in folder_paths if folder.exists())
        
        if all_exist and has_content:
            folder_names = " + ".join([f.name for f in folder_paths])
            self.print_status(f"Stable and ready: {folder_names}", "QUEUE")
            self.print_status(f"Queue position: {self.queue.qsize() + 1}", "QUEUE")
            self.queue.put(folder_paths)
            
            for folder in folder_paths:
                self.folder_last_modified.pop(str(folder), None)
        else:
            folder_names = " + ".join([f.name for f in folder_paths])
            self.print_status(f"Invalid folders (empty or missing): {folder_names}", "ERROR")

    def start_processing(self):
        """Process folders from queue one at a time - ALWAYS continues processing"""
        self.print_status("Processing thread ready", "INIT")
        
        while self.processing_thread_alive:
            try:
                # Use timeout to avoid blocking forever
                folders = self.queue.get(timeout=1)
            except:
                # Queue is empty, continue waiting
                continue
            
            # Process the folder(s) and ALWAYS mark task as done
            try:
                self.is_processing = True
                self.process_folders(folders)
            except Exception as e:
                folder_names = " + ".join([f.name for f in folders])
                self.print_status(f"CRITICAL ERROR during processing: {folder_names}", "ERROR")
                self.print_status(str(e), "ERROR")
                import traceback
                print(traceback.format_exc())
                sys.stdout.flush()
            finally:
                # CRITICAL: Always mark task as done and reset processing flag
                self.is_processing = False
                self.queue.task_done()
                
                # Show remaining queue after each completion
                remaining = self.queue.qsize()
                if remaining > 0:
                    self.print_status(f"Continuing: {remaining} folder(s) remaining in queue", "QUEUE")
    
    def process_folders(self, folders):
        """Process one or more folders with inference"""
        folder_names = " + ".join([f.name for f in folders])
        
        try:
            if not self.src_path.exists():
                raise Exception(f"Source directory not found: {self.src_path}")
            
            main_script = self.src_path / "main.py"
            if not main_script.exists():
                raise Exception(f"main.py not found: {main_script}")
            
            # Prepare folder argument
            if self.model_num == "1" and len(folders) == 2:
                folder_arg = f"{folders[0]}"
                self.print_header(f"Processing: {folders[0].name} + {folders[1].name}")
            else:
                folder_arg = str(folders[0])
                self.print_header(f"Processing: {folders[0].name}")
            
            # Build command
            cmd = [
                sys.executable,
                str(main_script),
                f"--folder={folder_arg}",
                f"--model={self.model_num}"
            ]
            
            self.print_status(f"Executing: {' '.join(cmd)}", "CMD")
            self.print_separator()
            
            # Start inference process
            self.current_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                cwd=str(self.src_path)
            )
            
            # Stream output
            while True:
                output = self.current_process.stdout.readline()
                if output == '' and self.current_process.poll() is not None:
                    break
                if output:
                    print(f"  {output.rstrip()}")
                    sys.stdout.flush()
            
            self.print_separator()
            
            # Check result
            if self.current_process.returncode == 0:
                self.print_status("Processing completed successfully", "SUCCESS")
            else:
                self.print_status(f"Processing failed (exit code: {self.current_process.returncode})", "ERROR")
                self.print_status("Continuing to next item in queue...", "INFO")
            
            self.print_separator()
            
            # Show queue status
            remaining = self.queue.qsize()
            if remaining > 0:
                self.print_status(f"{remaining} folder(s) remaining in queue", "QUEUE")
            else:
                self.print_status("Queue empty - waiting for new folders", "QUEUE")
            
            print()
            sys.stdout.flush()
            
        except Exception as e:
            self.print_status(f"Exception during processing: {str(e)}", "ERROR")
            import traceback
            print(traceback.format_exc())
            sys.stdout.flush()
            # Don't re-raise - let the finally block in start_processing handle cleanup
        finally:
            self.current_process = None

    def process_single_folder(self, folder_path):
        """Process a single folder that contains dat/hdr files"""
        try:
            # Check for dat and hdr files
            dat_files = list(folder_path.glob("*.dat"))
            hdr_files = list(folder_path.glob("*.hdr"))
            
            if not dat_files or not hdr_files:
                self.print_status("No dat/hdr files found in selected folder", "ERROR")
                return
            
            self.print_header("Processing Single Folder")
            self.print_status(f"Queuing: {folder_path.name}", "QUEUE")
            self.print_status(f"Queue position: {self.queue.qsize() + 1}", "QUEUE")
            self.queue.put((folder_path,))
            self.print_separator()
            
        except Exception as e:
            self.print_status(f"Error queuing single folder: {str(e)}", "ERROR")
            import traceback
            print(traceback.format_exc())
            sys.stdout.flush()


def main():
    if len(sys.argv) < 3 or len(sys.argv) > 4:
        print("Usage: python inference.py <watch_folder> <model_num> [monitor_flag]")
        print("  watch_folder: Path to monitor for new folders")
        print("  model_num: 0 for IR, 1 for IR+VIS")
        print("  monitor_flag: 1 to enable folder monitoring, 0 for manual only (default: 1)")
        sys.exit(1)

    watch_folder = Path(sys.argv[1]).resolve()
    model_num = sys.argv[2]
    monitor_enabled = sys.argv[3] if len(sys.argv) == 4 else "1"
    
    if not watch_folder.exists():
        print(f"Creating watch folder: {watch_folder}")
        try:
            watch_folder.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            print(f"ERROR: Failed to create watch folder: {str(e)}")
            sys.exit(1)
    
    if model_num not in ["0", "1"]:
        print(f"ERROR: Invalid model number. Use 0 for IR, 1 for IR+VIS")
        sys.exit(1)

    print(f"\n{'='*70}")
    print(f"  INFERENCE MONITOR")
    print(f"{'='*70}")
    print(f"Monitoring Folder: {watch_folder}")
    print(f"Model Type: {'IR+VIS' if model_num == '1' else 'IR'}")
    print(f"Folder Monitoring: {'Enabled' if monitor_enabled == '1' else 'Disabled (Manual Only)'}")
    print(f"Python: {sys.executable}")
    if model_num == "0":
        print(f"Note: _VIS folders will be ignored in IR mode")
    print(f"{'='*70}\n")
    sys.stdout.flush()

    handler = FolderHandler(model_num, watch_folder)
    
    # Start processing thread
    processing_thread = threading.Thread(
        target=handler.start_processing,
        daemon=True
    )
    processing_thread.start()
    
    # Start folder monitoring only if enabled
    observer = None
    if monitor_enabled == "1":
        observer = Observer()
        observer.schedule(handler, str(watch_folder), recursive=False)
        observer.start()
        handler.print_status(f"Actively monitoring: {watch_folder}", "READY")
    else:
        handler.print_status(f"Manual mode - use 'Process All Folders' button", "READY")
    
    # Check for trigger file to process all existing folders
    trigger_file = watch_folder / ".process_all"
    last_trigger_check = 0
    
    print()
    sys.stdout.flush()

    try:
        while True:
            # Check for trigger file every second
            if time.time() - last_trigger_check > 1:
                if trigger_file.exists():
                    try:
                        trigger_mode = trigger_file.read_text().strip()
                    except:
                        trigger_mode = "all"
                    
                    if trigger_mode == "single":
                        handler.print_status("Trigger: Processing selected folder", "TRIGGER")
                        handler.process_single_folder(watch_folder)
                    else:
                        handler.print_status("Trigger: Processing all subfolders", "TRIGGER")
                        handler.process_all_existing_folders()
                    
                    try:
                        trigger_file.unlink()
                    except:
                        pass
                    last_trigger_check = time.time()
            
            time.sleep(1)
            sys.stdout.flush()
    except KeyboardInterrupt:
        print("\n")
        handler.print_status("Shutting down monitor...", "SHUTDOWN")
        handler.processing_thread_alive = False
        if observer:
            observer.stop()
    
    if observer:
        observer.join()
    handler.print_status("Monitor stopped", "SHUTDOWN")


if __name__ == "__main__":
    main()