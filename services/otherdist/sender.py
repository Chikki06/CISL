import socket
import os
import struct
import json
import time
from pathlib import Path
from threading import Thread, Lock
import logging
from datetime import datetime
import argparse
import sys

class ContinuousFileSender:
    def __init__(self, target_host, target_port=12345, allowed_extensions=None, 
                 monitor_interval=5, pair_wait_time=30):
        self.target_host = target_host
        self.target_port = target_port
        self.allowed_extensions = allowed_extensions or ['.bsq', '.hdr', '.bip', '.bil', '.dat', '.img']
        self.allowed_extensions = [ext.lower() for ext in self.allowed_extensions]
        
        # Monitor settings
        self.monitor_interval = monitor_interval  # seconds between folder checks
        self.pair_wait_time = pair_wait_time  # seconds to wait for file pairs
        self.is_running = False
        self.monitored_folders = set()
        self.sent_files = set()  # Track sent files to avoid duplicates
        self.file_timestamps = {}  # Track file modification times
        self.logged_pairs = set()  # Track logged pairs to avoid repeated messages
        self.lock = Lock()
        
        # File pairing requirements
        self.pair_extensions = {'.hdr', '.bsq'}  # These files should come in pairs
        
        logging.info(f"Initialized sender for {target_host}:{target_port}")
        logging.info(f"Allowed extensions: {', '.join(self.allowed_extensions)}")
        logging.info(f"Monitor interval: {monitor_interval}s, Pair wait time: {pair_wait_time}s")
    
    def add_monitor_folder(self, folder_path):
        """Add a folder to monitor"""
        folder = Path(folder_path)
        if not folder.exists():
            logging.error(f"Folder {folder_path} does not exist")
            return False
        
        with self.lock:
            self.monitored_folders.add(folder.resolve())
            logging.info(f"Added folder to monitor: {folder.resolve()}")
        return True
    
    def remove_monitor_folder(self, folder_path):
        """Remove a folder from monitoring"""
        folder = Path(folder_path)
        with self.lock:
            self.monitored_folders.discard(folder.resolve())
            logging.info(f"Removed folder from monitor: {folder.resolve()}")
    
    def is_allowed_file(self, file_path):
        """Check if file has an allowed extension"""
        return file_path.suffix.lower() in self.allowed_extensions
    
    def get_file_pairs(self, folder_path):
        """Get files that have their pairs (hdr+bsq) or standalone files"""
        folder = Path(folder_path)
        if not folder.exists():
            return []
        
        all_files = {}
        ready_files = []
        
        # Collect all files (root folder and 1 level subfolders)
        for file_path in folder.rglob('*'):
            if file_path.is_file() and self.is_allowed_file(file_path):
                # Use file stem (name without extension) as key
                stem = file_path.stem
                relative_dir = file_path.parent.relative_to(folder)
                key = f"{relative_dir}/{stem}" if str(relative_dir) != '.' else stem
                
                if key not in all_files:
                    all_files[key] = {}
                all_files[key][file_path.suffix.lower()] = file_path
        
        # Check which files are ready to send
        for key, files in all_files.items():
            file_extensions = set(files.keys())
            
            # Check if this is a pair that needs both .hdr and .bsq
            if '.hdr' in file_extensions or '.bsq' in file_extensions:
                # This is a potential pair - check if both are present
                if '.hdr' in file_extensions and '.bsq' in file_extensions:
                    # Both files present - check if they're old enough (stable)
                    hdr_file = files['.hdr']
                    bsq_file = files['.bsq']
                    
                    if self.are_files_stable([hdr_file, bsq_file]):
                        ready_files.extend([hdr_file, bsq_file])
                        # Only log if we haven't logged this pair before
                        pair_key = f"{folder_path}:{key}"
                        if pair_key not in self.logged_pairs:
                            logging.info(f"Found complete pair: {key}")
                            self.logged_pairs.add(pair_key)
                else:
                    # Only one file of the pair - check if we should wait
                    single_file = list(files.values())[0]
                    if self.should_wait_for_pair(single_file):
                        continue  # Still waiting, don't log repeatedly
                    else:
                        # Waited long enough, send the single file
                        if self.are_files_stable([single_file]):
                            ready_files.append(single_file)
                            logging.info(f"Sending single file after wait: {key}")
            else:
                # Not a pair file, send if stable
                file_list = list(files.values())
                if self.are_files_stable(file_list):
                    ready_files.extend(file_list)
        
        return ready_files
    
    def are_files_stable(self, file_paths, stability_time=5):
        """Check if files haven't been modified recently (stable)"""
        current_time = time.time()
        
        for file_path in file_paths:
            try:
                mtime = file_path.stat().st_mtime
                if current_time - mtime < stability_time:
                    return False
            except (OSError, FileNotFoundError):
                return False
        
        return True
    
    def should_wait_for_pair(self, file_path):
        """Check if we should wait for the pair file"""
        if file_path.suffix.lower() not in self.pair_extensions:
            return False
        
        # Check when we first saw this file
        file_key = str(file_path)
        current_time = time.time()
        
        if file_key not in self.file_timestamps:
            self.file_timestamps[file_key] = current_time
            return True
        
        # Check if we've waited long enough
        wait_time = current_time - self.file_timestamps[file_key]
        return wait_time < self.pair_wait_time
    
    def get_files_to_send(self, folder_path):
        """Get list of new files ready to send"""
        ready_files = self.get_file_pairs(folder_path)
        
        # Filter out already sent files
        new_files = []
        for file_path in ready_files:
            file_key = f"{folder_path}:{file_path.relative_to(folder_path)}"
            if file_key not in self.sent_files:
                new_files.append(file_path)
        
        return new_files
    
    def mark_files_as_sent(self, folder_path, file_paths):
        """Mark files as sent to avoid duplicates"""
        for file_path in file_paths:
            file_key = f"{folder_path}:{file_path.relative_to(folder_path)}"
            self.sent_files.add(file_key)
    
    def send_with_retry(self, sock, data, description="data"):
        """Send data with retry logic and better error handling"""
        try:
            sock.sendall(data)
            return True
        except socket.error as e:
            logging.error(f"Socket error sending {description}: {e}")
            return False
        except Exception as e:
            logging.error(f"Unexpected error sending {description}: {e}")
            return False
    
    def recv_with_timeout(self, sock, size, timeout=10):
        """Receive data with timeout"""
        sock.settimeout(timeout)
        try:
            data = sock.recv(size)
            return data
        except socket.timeout:
            logging.warning(f"Timeout waiting for {size} bytes")
            return None
        except socket.error as e:
            logging.error(f"Socket error receiving data: {e}")
            return None
        finally:
            sock.settimeout(None)
    
    def send_file(self, sock, file_path, base_folder):
        """Send a single file over the socket"""
        try:
            file_size = file_path.stat().st_size
            
            # Calculate relative path from base folder
            base_path = Path(base_folder)
            relative_path = ''
            if file_path.parent != base_path:
                relative_path = str(file_path.parent.relative_to(base_path)) + '/'
            
            # Prepare metadata
            metadata = {
                'filename': file_path.name,
                'filesize': file_size,
                'relative_path': relative_path
            }
            metadata_json = json.dumps(metadata).encode('utf-8')
            
            # Send metadata length and metadata
            if not self.send_with_retry(sock, struct.pack('!I', len(metadata_json)), "metadata length"):
                return False
            
            if not self.send_with_retry(sock, metadata_json, "metadata"):
                return False
            
            display_path = f"{relative_path}{file_path.name}" if relative_path else file_path.name
            logging.info(f"Sending: {display_path} ({file_size} bytes)")
            
            # Send file data in chunks
            sent_bytes = 0
            chunk_size = 8192
            
            with open(file_path, 'rb') as f:
                while sent_bytes < file_size:
                    remaining = file_size - sent_bytes
                    current_chunk_size = min(chunk_size, remaining)
                    
                    chunk = f.read(current_chunk_size)
                    if not chunk:
                        break
                    
                    if not self.send_with_retry(sock, chunk, f"file chunk ({len(chunk)} bytes)"):
                        return False
                    
                    sent_bytes += len(chunk)
            
            logging.info(f"Successfully sent: {display_path}")
            
            # Wait for acknowledgment
            ack = self.recv_with_timeout(sock, 3, timeout=30)
            if ack == b'ACK':
                return True
            else:
                logging.warning(f"Unexpected acknowledgment: {ack}")
                return False
                
        except Exception as e:
            logging.error(f"Error sending file {file_path.name}: {e}")
            return False
    
    def send_files_batch(self, folder_path, files_to_send):
        """Send a batch of files"""
        if not files_to_send:
            return True
        
        logging.info(f"Sending {len(files_to_send)} files from {folder_path}")
        
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            
            sock.connect((self.target_host, self.target_port))
            time.sleep(0.1)
            
            # Send number of files
            if not self.send_with_retry(sock, struct.pack('!I', len(files_to_send)), "file count"):
                return False
            
            # Send each file
            successful_transfers = 0
            for file_path in files_to_send:
                if self.send_file(sock, file_path, folder_path):
                    successful_transfers += 1
                else:
                    logging.error(f"Failed to send {file_path.name}")
            
            logging.info(f"Batch complete: {successful_transfers}/{len(files_to_send)} files sent successfully")
            
            if successful_transfers > 0:
                self.mark_files_as_sent(folder_path, files_to_send[:successful_transfers])
            
            return successful_transfers == len(files_to_send)
            
        except Exception as e:
            logging.error(f"Error during batch transfer: {e}")
            return False
        finally:
            try:
                sock.close()
            except:
                pass
    
    def monitor_folders(self):
        """Main monitoring loop"""
        logging.info("Starting folder monitoring...")
        
        while self.is_running:
            try:
                with self.lock:
                    folders_to_check = list(self.monitored_folders)
                
                any_activity = False
                for folder_path in folders_to_check:
                    if not self.is_running:
                        break
                    
                    try:
                        files_to_send = self.get_files_to_send(folder_path)
                        
                        if files_to_send:
                            any_activity = True
                            self.send_files_batch(folder_path, files_to_send)
                    
                    except Exception as e:
                        logging.error(f"Error processing folder {folder_path}: {e}")
                
                # Sleep before next check
                time.sleep(self.monitor_interval)
                
            except Exception as e:
                logging.error(f"Error in monitoring loop: {e}")
                time.sleep(self.monitor_interval)
        
        logging.info("Folder monitoring stopped")
    
    def start_monitoring(self):
        """Start the monitoring thread"""
        if self.is_running:
            logging.warning("Monitoring already running")
            return
        
        self.is_running = True
        self.monitor_thread = Thread(target=self.monitor_folders, daemon=True)
        self.monitor_thread.start()
        logging.info("Monitoring started")
    
    def stop_monitoring(self):
        """Stop the monitoring thread"""
        self.is_running = False
        if hasattr(self, 'monitor_thread'):
            self.monitor_thread.join(timeout=10)
        logging.info("Monitoring stopped")
    
    def status(self):
        """Get current status"""
        with self.lock:
            return {
                'running': self.is_running,
                'monitored_folders': list(self.monitored_folders),
                'sent_files_count': len(self.sent_files),
                'target': f"{self.target_host}:{self.target_port}"
            }

def main():
    try:
        parser = argparse.ArgumentParser(description='Continuous File Transfer Monitor')
        parser.add_argument('folders', nargs='+', help='Folders to monitor')
        parser.add_argument('target_ip', help='IP address of the receiver')
        parser.add_argument('--port', type=int, default=12345, help='Port of the receiver (default: 12345)')
        parser.add_argument('--interval', type=int, default=5, help='Monitor interval in seconds (default: 5)')
        parser.add_argument('--pair-wait', type=int, default=30, help='Wait time for file pairs in seconds (default: 30)')
        parser.add_argument('--extensions', nargs='+', default=['.bsq', '.hdr', '.bip', '.bil', '.dat', '.img'], 
                           help='Allowed file extensions')
        
        args = parser.parse_args()
        
        # Create sender
        sender = ContinuousFileSender(
            target_host=args.target_ip,
            target_port=args.port,
            allowed_extensions=args.extensions,
            monitor_interval=args.interval,
            pair_wait_time=args.pair_wait
        )
        
        # Add folders to monitor
        for folder in args.folders:
            if not sender.add_monitor_folder(folder):
                print(f"Failed to add folder: {folder}")
                continue
        
        # Start monitoring
        sender.start_monitoring()
        
        print(f"Monitoring started for {len(args.folders)} folders")
        print(f"Target: {args.target_ip}:{args.port}")
        print(f"Monitor interval: {args.interval}s")
        print("Press Ctrl+C to stop")
        print("=" * 50)
        
        try:
            while True:
                time.sleep(60)  # Check every minute instead of every second
                
                # Only print status if there's been activity or on request
                status = sender.status()
                if status['sent_files_count'] > 0:
                    print(f"Status: {status['sent_files_count']} files sent total")
        
        except KeyboardInterrupt:
            print("\nStopping monitor...")
            sender.stop_monitoring()
            print("Monitor stopped.")
    except Exception as e:
        logging.error(f"Error in main: {e}", exc_info=True)
        raise

if __name__ == "__main__":
    # Ensure log directory exists
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(exist_ok=True)
    
    # Set up logging with absolute path
    log_file = log_dir / "file_monitor.log"
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(str(log_file)),
            logging.StreamHandler()
        ]
    )
    
    try:
        main()
    except Exception as e:
        logging.critical("Fatal error occurred", exc_info=True)
        sys.exit(1)