import socket
import os
import struct
import json
from pathlib import Path

class FileReceiver:
    def __init__(self, host='0.0.0.0', port=12345, download_dir='D:/MAYO'):
        self.host = host
        self.port = port
        self.download_dir = Path(download_dir)
        self.download_dir.mkdir(exist_ok=True)
    
    def recv_exact(self, conn, size):
        """Receive exactly 'size' bytes from the connection"""
        data = b''
        while len(data) < size:
            try:
                chunk = conn.recv(size - len(data))
                if not chunk:
                    raise ConnectionError("Connection closed unexpectedly")
                data += chunk
            except socket.timeout:
                raise TimeoutError(f"Timeout waiting for {size} bytes")
            except socket.error as e:
                raise ConnectionError(f"Socket error: {e}")
        return data
    
    def receive_file(self, conn):
        """Receive a single file from the connection"""
        try:
            print("Waiting for metadata length...")
            # Receive metadata length (4 bytes)
            metadata_length_data = self.recv_exact(conn, 4)
            metadata_length = struct.unpack('!I', metadata_length_data)[0]
            print(f"Metadata length: {metadata_length} bytes")
            
            if metadata_length > 10000:  # Sanity check
                raise ValueError(f"Metadata length too large: {metadata_length}")
            
            # Receive metadata
            print("Receiving metadata...")
            metadata_data = self.recv_exact(conn, metadata_length)
            
            try:
                metadata = json.loads(metadata_data.decode('utf-8'))
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid metadata JSON: {e}")
            
            filename = metadata.get('filename')
            filesize = metadata.get('filesize')
            relative_path = metadata.get('relative_path', '')
            
            if not filename or filesize is None:
                raise ValueError("Missing filename or filesize in metadata")
            
            print(f"Receiving: {relative_path}{filename} ({filesize} bytes)")
            
            # Create file path with subfolder structure
            if relative_path:
                file_dir = self.download_dir / relative_path
                file_dir.mkdir(parents=True, exist_ok=True)
                file_path = file_dir / filename
            else:
                file_path = self.download_dir / filename
            
            # Receive file data
            received_bytes = 0
            with open(file_path, 'wb') as f:
                while received_bytes < filesize:
                    remaining = filesize - received_bytes
                    chunk_size = min(8192, remaining)
                    
                    chunk = conn.recv(chunk_size)
                    if not chunk:
                        raise ConnectionError("Connection closed while receiving file data")
                    
                    f.write(chunk)
                    received_bytes += len(chunk)
            
            print(f"File received: {file_path}")
            
            # Verify file size
            actual_size = file_path.stat().st_size
            if actual_size != filesize:
                print(f"Warning: File size mismatch. Expected {filesize}, got {actual_size}")
            
            # Send acknowledgment
            conn.sendall(b'ACK')
            print("Acknowledgment sent")
            return True
            
        except Exception as e:
            print(f"Error receiving file: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def start_server(self):
        """Start the file receiver server"""
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        
        try:
            server_socket.bind((self.host, self.port))
            server_socket.listen(1)
            print(f"File receiver listening on {self.host}:{self.port}")
            print(f"Files will be saved to: {self.download_dir.absolute()}")
            
            while True:
                print("\nWaiting for connection...")
                conn, addr = server_socket.accept()
                print(f"Connected to {addr}")
                
                # Set socket timeout to prevent hanging
                conn.settimeout(30)  # 30 second timeout
                
                try:
                    print("Waiting for file count...")
                    # Receive number of files
                    num_files_data = self.recv_exact(conn, 4)
                    num_files = struct.unpack('!I', num_files_data)[0]
                    print(f"Expecting {num_files} files")
                    
                    if num_files > 1000:  # Sanity check
                        print(f"Warning: Large number of files: {num_files}")
                    
                    # Receive each file
                    successful_files = 0
                    for i in range(num_files):
                        print(f"\n--- File {i+1}/{num_files} ---")
                        if self.receive_file(conn):
                            successful_files += 1
                        else:
                            print(f"Failed to receive file {i+1}")
                            # Continue with next file instead of breaking
                    
                    print(f"\nTransfer complete! {successful_files}/{num_files} files received successfully.")
                    
                except TimeoutError:
                    print("Error: Connection timed out")
                except ConnectionError as e:
                    print(f"Connection error: {e}")
                except Exception as e:
                    print(f"Error during transfer: {e}")
                    import traceback
                    traceback.print_exc()
                
                finally:
                    try:
                        conn.close()
                        print("Connection closed")
                    except:
                        pass
                    
        except KeyboardInterrupt:
            print("\nServer stopped by user")
        except Exception as e:
            print(f"Server error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            try:
                server_socket.close()
            except:
                pass

def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='File Transfer Receiver')
    parser.add_argument('--host', default='0.0.0.0', help='Host to bind to (default: 0.0.0.0)')
    parser.add_argument('--port', type=int, default=12345, help='Port to listen on (default: 12345)')
    parser.add_argument('--dir', default='D:/MAYO', help='Directory to save files (default: D:/MAYO)')
    
    args = parser.parse_args()
    
    # Validate directory
    try:
        Path(args.dir).mkdir(parents=True, exist_ok=True)
    except Exception as e:
        print(f"Error creating directory {args.dir}: {e}")
        return
    
    receiver = FileReceiver(args.host, args.port, args.dir)
    receiver.start_server()

if __name__ == "__main__":
    main()