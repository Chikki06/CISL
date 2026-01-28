'''
cd services
pyinstaller --onefile --windowed --name infer receiverexe.py
'''
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, filedialog
import subprocess
import threading
import os
import queue
import time
import signal
import sys
import psutil
from collections import deque
from pathlib import Path

class DeploymentController:
    def __init__(self, root):
        self.root = root
        self.root.title("Deployment Controller")
        self.root.geometry("800x600")
        
        # Queue for thread-safe GUI updates
        self.output_queue = queue.Queue()
        self.batch_queue = deque(maxlen=1000)  # Circular buffer for batching
        self.last_update_time = time.time()
        self.update_interval = 0.1  # Seconds between GUI updates
        self.is_updating = False
        self.monitor_thread = None
        
        # Store process references and output widgets
        self.processes = {}
        self.output_widgets = {}
        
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
        self.start_monitor_thread()
        
        # Add buffer size limit and batch processing settings
        self.max_buffer_size = 1000  # Maximum lines to keep in output
        self.queue_batch_size = 10   # Number of messages to process at once
        self.queue_interval = 250    # Queue processing interval in milliseconds
        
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
        style.configure('TRadiobutton', background=self.dark_bg, foreground=self.dark_fg)
        style.configure('TNotebook', background=self.dark_bg, borderwidth=0)
        style.configure('TNotebook.Tab', background=self.dark_button_bg, foreground=self.dark_fg, padding=[8, 4])
        style.map('TNotebook.Tab', background=[('selected', self.dark_select_bg)])
        
    def setup_ui(self):
        # Main frame
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky="nsew")
        
        # Model selection
        ttk.Label(main_frame, text="Select Model:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.model_var = tk.StringVar(value="IR")
        model_frame = ttk.Frame(main_frame)
        model_frame.grid(row=0, column=1, sticky=tk.W, pady=5)
        
        ttk.Radiobutton(model_frame, text="IR", variable=self.model_var, value="IR").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(model_frame, text="IR+VIS", variable=self.model_var, value="IR+VIS").pack(side=tk.LEFT, padx=5)
        
        # Control buttons
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=1, column=0, columnspan=2, pady=10, sticky=tk.W)
        
        ttk.Button(button_frame, text="Start Deployment", command=self.start_deployment).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Stop All", command=self.stop_all).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Clear Output", command=self.clear_output).pack(side=tk.LEFT, padx=5)
        
        # Status
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(main_frame, text="Status:").grid(row=2, column=0, sticky=tk.W, pady=5)
        ttk.Label(main_frame, textvariable=self.status_var).grid(row=2, column=1, sticky=tk.W, pady=5)
        
        # Output notebook
        self.notebook = ttk.Notebook(main_frame)
        self.notebook.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=10)
        
        # Create tabs for each process
        for name in ["Flask", "Model", "Receiver"]:
            frame = ttk.Frame(self.notebook)
            self.notebook.add(frame, text=name)
            
            # Create scrolled text widget with dark mode colors
            output_widget = scrolledtext.ScrolledText(
                frame, wrap=tk.WORD, width=80, height=20,
                bg=self.dark_entry_bg, fg=self.dark_fg
            )
            output_widget.pack(expand=True, fill='both', padx=5, pady=5)
            self.output_widgets[name] = output_widget
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        main_frame.rowconfigure(3, weight=1)
        
        # Bind process output event
        self.root.bind('<<ProcessOutput>>', lambda e: self.update_gui())

    def start_deployment(self):
        """Start all three processes"""
        try:
            # Use the conda Python and environment from run_flask.bat
            python_exe = "C:\\ProgramData\\miniconda3\\python.exe"
            conda_env = "torchenv"
            conda_activate = "C:\\ProgramData\\miniconda3\\Scripts\\activate.bat"
            
            # Setup PATH for conda
            env_path = {
                "PATH": f"C:\\ProgramData\\miniconda3\\Scripts;C:\\ProgramData\\miniconda3\\Library\\bin;{os.environ['PATH']}"
            }
            
            # Start Flask server (keeping this unchanged)
            flask_cmd = f'cmd /c "{conda_activate}" {conda_env} && cd /d "C:\\Users\\labuser\\Project\\viewer" && waitress-serve --listen=0.0.0.0:8000 wsgi:app'
            self.start_process("Flask", flask_cmd, env=env_path)
            
            # Start Model using the appropriate .bat file
            model_bat = "run_IR+VIS.bat" if self.model_var.get() == "IR+VIS" else "run_IR.bat"
            model_bat_path = os.path.join("C:\\Users\\labuser\\Project\\services", model_bat)
            model_cmd = f'cmd /c "{model_bat_path}"'
            self.start_process("Model", model_cmd)
            
            # Start Receiver using receiver.bat
            receiver_bat_path = os.path.join("C:\\Users\\labuser\\Project\\services", "receiver.bat")
            receiver_cmd = f'cmd /c "{receiver_bat_path}"'
            self.start_process("Receiver", receiver_cmd)
            
            self.status_var.set("All processes started")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to start deployment: {str(e)}")
            self.status_var.set("Deployment failed")
    
    def start_process(self, name, command, env=None):
        """Start a single process with output redirection"""
        try:
            # Create output widget if it doesn't exist
            if name not in self.output_widgets:
                frame = ttk.Frame(self.notebook)
                self.notebook.add(frame, text=name)
                
                # Create scrolled text widget with dark mode colors
                output_widget = scrolledtext.ScrolledText(
                    frame, wrap=tk.WORD, width=80, height=20,
                    bg=self.dark_entry_bg, fg=self.dark_fg
                )
                output_widget.pack(expand=True, fill='both', padx=5, pady=5)
                self.output_widgets[name] = output_widget
            
            # Start process with pipe for output
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True,
                shell=True,
                env=dict(os.environ, **env) if env else None
            )
            
            self.processes[name] = process
            
            # Start thread to read output
            threading.Thread(
                target=self.read_output,
                args=(name, process),
                daemon=True
            ).start()
            
            # Log the start in output
            self.output_queue.put((name, f"Starting {name} process...\n"))
            self.status_var.set(f"{name} process started")
            
        except Exception as e:
            error_msg = f"Failed to start {name}: {str(e)}"
            self.output_queue.put((name, f"ERROR: {error_msg}\n"))
            messagebox.showerror("Error", error_msg)
            self.status_var.set(f"{name} failed to start")
    
    def start_monitor_thread(self):
        """Start background thread for monitoring processes"""
        self.monitor_thread = threading.Thread(target=self.process_monitor, daemon=True)
        self.monitor_thread.start()

    def process_monitor(self):
        """Background thread for monitoring processes"""
        while True:
            try:
                # Process any pending output
                if not self.output_queue.empty() and not self.is_updating:
                    self.is_updating = True
                    self.root.after(0, self.update_gui)
                    
                # Check process status
                for name, process in list(self.processes.items()):
                    if process.poll() is not None:
                        self.output_queue.put((name, f"\nProcess {name} ended with return code: {process.returncode}\n"))
                        del self.processes[name]
                        
            except Exception as e:
                print(f"Monitor error: {str(e)}")
            
            time.sleep(0.1)  # Prevent busy waiting

    def read_output(self, name, process):
        """Read output from process in separate thread"""
        try:
            while True:
                line = process.stdout.readline()
                if not line:
                    break
                    
                # Queue the output for GUI update
                self.output_queue.put((name, line))
                
                # Update the GUI if enough time has passed
                current_time = time.time()
                if current_time - self.last_update_time >= self.update_interval:
                    self.root.event_generate('<<ProcessOutput>>')
                    self.last_update_time = current_time
                    
        except Exception as e:
            self.output_queue.put((name, f"Error reading output: {str(e)}\n"))
        finally:
            # Check if process has ended
            if process.poll() is not None:
                self.output_queue.put((name, f"\nProcess ended with return code: {process.returncode}\n"))

    def update_gui(self):
        """Update GUI with queued output"""
        try:
            while not self.output_queue.empty():
                name, text = self.output_queue.get_nowait()
                if name in self.output_widgets:
                    widget = self.output_widgets[name]
                    widget.insert(tk.END, text)
                    widget.see(tk.END)
                    
        except Exception as e:
            messagebox.showerror("Error", f"Failed to update GUI: {str(e)}")
        finally:
            self.is_updating = False

    def stop_all(self):
        """Stop all running processes and their child processes"""
        try:
            for name, process in list(self.processes.items()):
                try:
                    parent = psutil.Process(process.pid)
                    children = parent.children(recursive=True)
                    
                    # Terminate child processes first
                    for child in children:
                        child.terminate()
                    psutil.wait_procs(children, timeout=3)
                    
                    # Terminate parent process
                    parent.terminate()
                    parent.wait(3)
                    
                except psutil.NoSuchProcess:
                    pass
                except Exception as e:
                    self.output_queue.put((name, f"Error stopping process: {str(e)}\n"))
                    
            self.processes.clear()
            self.status_var.set("All processes stopped")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to stop processes: {str(e)}")
            
    def on_closing(self):
        """Handle window close event"""
        try:
            self.stop_all()
            self.root.quit()
        except Exception as e:
            print(f"Error during shutdown: {str(e)}")
            self.root.destroy()
    
    def clear_output(self):
        """Clear all output windows"""
        for widget in self.output_widgets.values():
            widget.delete(1.0, tk.END)

if __name__ == "__main__":
    try:
        root = tk.Tk()
        app = DeploymentController(root)
        root.mainloop()
    except Exception as e:
        print(f"Fatal error: {str(e)}")
        sys.exit(1)