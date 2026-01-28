import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, filedialog
import subprocess
import threading
import os
import queue
import time
import signal
import sys

class SenderController:
    def __init__(self, root):
        self.root = root
        self.root.title("File Transfer Sender")
        self.root.geometry("700x500")
        
        # Queue for thread-safe GUI updates
        self.output_queue = queue.Queue()
        
        # Store process reference
        self.process = None
        
        # Dark mode colors
        self.dark_bg = "#2b2b2b"
        self.dark_fg = "#ffffff"
        self.dark_select_bg = "#404040"
        self.dark_entry_bg = "#404040"
        self.dark_button_bg = "#505050"
        
        # Setup dark mode
        self.setup_dark_mode()
        
        # Setup UI
        self.setup_ui()
        
        # Handle window close event
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        # Start queue processing
        self.process_queue()
        
    def setup_dark_mode(self):
        """Configure dark mode theme"""
        self.root.configure(bg=self.dark_bg)
        
        # Configure ttk styles for dark mode
        style = ttk.Style()
        style.theme_use('clam')
        
        # Configure various widget styles
        style.configure('TFrame', background=self.dark_bg)
        style.configure('TLabel', background=self.dark_bg, foreground=self.dark_fg)
        style.configure('TButton', background=self.dark_button_bg, foreground=self.dark_fg)
        style.map('TButton', background=[('active', self.dark_select_bg)])
        style.configure('TEntry', fieldbackground=self.dark_entry_bg, foreground=self.dark_fg, borderwidth=1)
        style.map('TEntry', focuscolor=[('!focus', self.dark_select_bg)])
        
    def setup_ui(self):
        # Main frame
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Directory selection
        ttk.Label(main_frame, text="Select Directory to Send:").grid(row=0, column=0, sticky=tk.W, pady=5)
        
        dir_frame = ttk.Frame(main_frame)
        dir_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=5)
        
        self.dir_var = tk.StringVar()
        self.dir_entry = ttk.Entry(dir_frame, textvariable=self.dir_var, width=50)
        self.dir_entry.grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 5))
        
        ttk.Button(dir_frame, text="Browse", command=self.browse_directory).grid(row=0, column=1)
        
        # Control buttons
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=2, column=0, pady=10, sticky=tk.W)
        
        ttk.Button(button_frame, text="Start Transfer", command=self.start_transfer).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Stop Transfer", command=self.stop_transfer).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Clear Output", command=self.clear_output).pack(side=tk.LEFT, padx=5)
        
        # Status
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(main_frame, text="Status:").grid(row=3, column=0, sticky=tk.W, pady=5)
        status_label = ttk.Label(main_frame, textvariable=self.status_var, foreground="blue")
        status_label.grid(row=4, column=0, sticky=tk.W, pady=5)
        
        # Output display
        ttk.Label(main_frame, text="Output:").grid(row=5, column=0, sticky=tk.W, pady=(10, 5))
        
        self.output_text = scrolledtext.ScrolledText(
            main_frame, 
            wrap=tk.WORD, 
            height=20,
            bg=self.dark_entry_bg,
            fg=self.dark_fg,
            insertbackground=self.dark_fg,
            selectbackground=self.dark_select_bg,
            selectforeground=self.dark_fg
        )
        self.output_text.grid(row=6, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(6, weight=1)
        dir_frame.columnconfigure(0, weight=1)
        
    def browse_directory(self):
        """Open directory selection dialog"""
        directory = filedialog.askdirectory()
        if directory:
            self.dir_var.set(directory)
    
    def start_transfer(self):
        """Start the file transfer process"""
        directory = self.dir_var.get().strip()
        
        if not directory:
            messagebox.showerror("Error", "Please select a directory first")
            return
        
        if not os.path.exists(directory):
            messagebox.showerror("Error", "Selected directory does not exist")
            return
        
        if not os.path.exists("sender.bat"):
            messagebox.showerror("Error", "sender.bat file not found")
            return
        
        try:
            self.status_var.set("Starting transfer...")
            self.output_text.insert(tk.END, f"Starting transfer for directory: {directory}\n")
            self.output_text.insert(tk.END, "=" * 50 + "\n")
            
            # Get the current working directory
            current_dir = os.getcwd()
            
            # Create environment variables for the subprocess
            env = os.environ.copy()
            env['PYTHONUNBUFFERED'] = '1'  # Force unbuffered output
            env['PYTHONIOENCODING'] = 'utf-8'  # Ensure proper encoding
            
            # Method 1: Try direct Python execution if we can identify the script
            # Check if sender.bat contains a Python script call
            try:
                with open("sender.bat", 'r') as f:
                    bat_content = f.read()
                    self.output_text.insert(tk.END, f"Batch file content:\n{bat_content}\n")
                    self.output_text.insert(tk.END, "=" * 30 + "\n")
            except:
                pass
            
            # Method 2: Enhanced batch file execution with better output capture
            cmd = [
                "cmd.exe", "/c", 
                f"cd /d \"{current_dir}\" && sender.bat \"{directory}\""
            ]
            
            # Alternative method - try without shell=True for better output capture
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=0,  # Unbuffered
                universal_newlines=True,
                env=env,
                cwd=current_dir,
                creationflags=subprocess.CREATE_NO_WINDOW  # Hide console window
            )
            
            # Start thread to read output
            thread = threading.Thread(target=self.read_output_enhanced)
            thread.daemon = True
            thread.start()
            
            self.status_var.set("Transfer in progress...")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to start transfer: {str(e)}")
            self.status_var.set("Error occurred")
            import traceback
            error_details = traceback.format_exc()
            self.output_text.insert(tk.END, f"Error details:\n{error_details}\n")
    
    def read_output_enhanced(self):
        """Enhanced output reading with better error handling and real-time display"""
        try:
            # Read output line by line in real-time
            while True:
                if self.process.poll() is not None:
                    # Process has finished, read any remaining output
                    remaining_output = self.process.stdout.read()
                    if remaining_output:
                        self.output_queue.put(remaining_output)
                    break
                
                # Read with a small timeout to check for process termination
                try:
                    line = self.process.stdout.readline()
                    if line:
                        self.output_queue.put(line)
                    else:
                        # No more output, but process might still be running
                        if self.process.poll() is not None:
                            break
                        time.sleep(0.1)  # Small delay to prevent busy waiting
                except Exception as e:
                    self.output_queue.put(f"Error reading output: {str(e)}\n")
                    break
                    
        except Exception as e:
            self.output_queue.put(f"Error in output reading thread: {str(e)}\n")
        finally:
            # Process finished
            try:
                return_code = self.process.poll()
                if return_code is not None:
                    if return_code == 0:
                        self.output_queue.put("\n" + "="*50 + "\n")
                        self.output_queue.put("Transfer completed successfully!\n")
                        self.output_queue.put("STATUS:SUCCESS")
                    else:
                        self.output_queue.put(f"\n" + "="*50 + "\n")
                        self.output_queue.put(f"Transfer finished with return code: {return_code}\n")
                        self.output_queue.put("STATUS:FINISHED")
            except:
                pass
    
    def read_output(self):
        """Original read output method - kept as fallback"""
        try:
            while True:
                line = self.process.stdout.readline()
                if not line:
                    break
                self.output_queue.put(line)
        except Exception as e:
            self.output_queue.put(f"Error reading output: {str(e)}\n")
        finally:
            # Process finished
            return_code = self.process.poll()
            if return_code is not None:
                if return_code == 0:
                    self.output_queue.put("\nTransfer completed successfully!\n")
                    self.output_queue.put("STATUS:SUCCESS")
                else:
                    self.output_queue.put(f"\nTransfer finished with return code: {return_code}\n")
                    self.output_queue.put("STATUS:FINISHED")
    
    def process_queue(self):
        """Process output queue and update GUI"""
        try:
            while True:
                text = self.output_queue.get_nowait()
                if text.startswith("STATUS:"):
                    # Handle status updates
                    if text == "STATUS:SUCCESS":
                        self.status_var.set("Transfer completed successfully!")
                    elif text == "STATUS:FINISHED":
                        self.status_var.set("Transfer finished")
                else:
                    # Handle regular output
                    self.output_text.insert(tk.END, text)
                    self.output_text.see(tk.END)
                    # Force GUI update
                    self.root.update_idletasks()
        except queue.Empty:
            pass
        
        # Schedule next check
        self.root.after(100, self.process_queue)
    
    def stop_transfer(self):
        """Stop the running transfer process"""
        if self.process and self.process.poll() is None:
            try:
                # Try graceful termination first
                self.process.terminate()
                time.sleep(0.5)  # Give it a moment to terminate
                
                # If still running, force kill
                if self.process.poll() is None:
                    self.process.kill()
                
                self.output_text.insert(tk.END, "\nTransfer stopped by user\n")
                self.status_var.set("Transfer stopped")
            except Exception as e:
                messagebox.showerror("Error", f"Error stopping transfer: {str(e)}")
        else:
            messagebox.showinfo("Info", "No transfer is currently running")
    
    def on_closing(self):
        """Handle window close event"""
        try:
            # Stop the process if it's running
            if self.process and self.process.poll() is None:
                self.process.terminate()
                time.sleep(0.5)
                
                # Force kill if still running
                if self.process.poll() is None:
                    self.process.kill()
            
            # Close the window
            self.root.destroy()
            
        except Exception as e:
            # Force close if there's an error
            self.root.destroy()
    
    def clear_output(self):
        """Clear the output window"""
        self.output_text.delete(1.0, tk.END)

if __name__ == "__main__":
    root = tk.Tk()
    app = SenderController(root)
    root.mainloop()