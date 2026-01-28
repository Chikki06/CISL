'''
Inference Controller - Monitors folder for uploads and triggers inference
cd services
pyinstaller --onefile --windowed --name InferenceController inferenceexe.py
'''
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, filedialog
import subprocess
import threading
import os
import queue
import time
import sys
import psutil
from pathlib import Path

# ============================================================================
# CONFIGURATION FLAG
# ============================================================================
ENABLE_IR_VIS_MODE = False  # Set to False to hide IR+VIS option (IR only mode)
ENABLE_FOLDER_MONITORING = False
# ============================================================================

class InferenceController:
    def __init__(self, root):
        self.root = root
        self.root.title("Inference Controller")
        self.root.geometry("1000x750")
        
        # Queue for thread-safe GUI updates
        self.output_queue = queue.Queue()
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
        
        # Default paths
        self.project_root = Path("C:/Users/CislUser/SocketInference-master")
        self.default_watch_path = self.project_root / "inference-project/files"
        self.viewer_path = self.project_root / "viewer"
        self.services_path = self.project_root / "services"
        
        # Create default directories
        self.default_watch_path.mkdir(parents=True, exist_ok=True)
        
        # Python configuration
        self.python_exe = self.find_conda_python()
        
        # Initialize UI
        self.setup_dark_mode()
        self.setup_ui()
        
        # Handle window close event
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        # Start queue processing
        self.start_monitor_thread()

    def find_conda_python(self):
        """Find the Python executable in the conda environment"""
        possible_paths = [
            Path(os.path.expanduser("~/miniconda3/envs/torchenv/python.exe")),
            Path(os.path.expanduser("~/anaconda3/envs/torchenv/python.exe")),
            Path("C:/Users/CislUser/miniconda3/envs/torchenv/python.exe"),
            Path("C:/Users/CislUser/anaconda3/envs/torchenv/python.exe"),
            Path(sys.executable)
        ]
        
        for path in possible_paths:
            if path.exists():
                return str(path)
        
        return sys.executable

    def setup_dark_mode(self):
        """Configure dark mode theme"""
        self.root.configure(bg=self.dark_bg)
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TFrame', background=self.dark_bg)
        style.configure('TLabel', background=self.dark_bg, foreground=self.dark_fg)
        style.configure('TButton', background=self.dark_button_bg, foreground=self.dark_fg)
        style.map('TButton', background=[('active', self.dark_select_bg)])
        style.configure('TEntry', fieldbackground=self.dark_entry_bg, foreground=self.dark_fg)
        style.configure('TNotebook', background=self.dark_bg, borderwidth=0)
        style.configure('TNotebook.Tab', background=self.dark_button_bg, foreground=self.dark_fg, padding=[10, 5])
        style.map('TNotebook.Tab', background=[('selected', self.dark_select_bg)])
        
    def setup_ui(self):
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky="nsew")
        
        # Folder selection
        ttk.Label(main_frame, text="Watch Folder:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.folder_var = tk.StringVar(value=str(self.default_watch_path))
        folder_entry = ttk.Entry(main_frame, textvariable=self.folder_var, width=70)
        folder_entry.grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Button(main_frame, text="Browse", command=self.browse_folder).grid(row=0, column=2, padx=5)
        
        # Model selection (conditionally shown based on flag)
        if ENABLE_IR_VIS_MODE:
            ttk.Label(main_frame, text="Model Type:").grid(row=1, column=0, sticky=tk.W, pady=5)
            self.model_var = tk.StringVar(value="IR")
            model_frame = ttk.Frame(main_frame)
            model_frame.grid(row=1, column=1, sticky=tk.W, pady=5)
            
            ttk.Radiobutton(model_frame, text="IR Only", variable=self.model_var, value="IR").pack(side=tk.LEFT, padx=10)
            ttk.Radiobutton(model_frame, text="IR + VIS", variable=self.model_var, value="IR+VIS").pack(side=tk.LEFT, padx=10)
            button_row = 2
        else:
            # Force IR mode when IR+VIS is disabled
            self.model_var = tk.StringVar(value="IR")
            button_row = 1
        
        # Control buttons
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=button_row, column=0, columnspan=3, pady=15)
        
        self.start_btn = ttk.Button(button_frame, text="▶ Start System", command=self.start_monitoring)
        self.start_btn.pack(side=tk.LEFT, padx=5)
        
        self.stop_btn = ttk.Button(button_frame, text="⏹ Stop All", command=self.stop_all, state='disabled')
        self.stop_btn.pack(side=tk.LEFT, padx=5)
        
        ttk.Button(button_frame, text="🗑 Clear Output", command=self.clear_output).pack(side=tk.LEFT, padx=5)
        
        # Process All Folders button
        self.process_all_btn = ttk.Button(button_frame, text="📂 Process All Folders", command=self.process_all_folders, state='disabled')
        self.process_all_btn.pack(side=tk.LEFT, padx=5)
        
        # Status bar
        status_frame = ttk.Frame(main_frame)
        status_frame.grid(row=button_row+1, column=0, columnspan=3, sticky="ew", pady=5)
        
        ttk.Label(status_frame, text="Status:").pack(side=tk.LEFT, padx=5)
        self.status_var = tk.StringVar(value="Ready to start")
        status_label = ttk.Label(status_frame, textvariable=self.status_var, foreground="#00ff00")
        status_label.pack(side=tk.LEFT, padx=5)
        
        # Separator
        ttk.Separator(main_frame, orient='horizontal').grid(row=button_row+2, column=0, columnspan=3, sticky="ew", pady=10)
        
        # Output notebook with tabs
        self.notebook = ttk.Notebook(main_frame)
        self.notebook.grid(row=button_row+3, column=0, columnspan=3, sticky="nsew", pady=5)
        
        # Create tabs
        tab_configs = [
            ("📊 Combined Output", "Combined Output", True),
            ("🌐 Flask Viewer", "Flask Viewer", False),
            ("🔬 Inference Monitor", "Inference Monitor", False)
        ]
        
        for tab_label, widget_name, is_default in tab_configs:
            frame = ttk.Frame(self.notebook)
            self.notebook.add(frame, text=tab_label)
            
            output_widget = scrolledtext.ScrolledText(
                frame, wrap=tk.WORD, width=110, height=30,
                bg=self.dark_entry_bg, fg=self.dark_fg,
                font=('Consolas', 9)
            )
            output_widget.pack(expand=True, fill='both', padx=5, pady=5)
            self.output_widgets[widget_name] = output_widget
        
        # Configure grid weights
        main_frame.columnconfigure(1, weight=1)
        main_frame.rowconfigure(button_row+3, weight=1)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        
        # Initial log message
        self.log_to_combined(f"{'='*70}\n")
        self.log_to_combined(f"Inference Controller Ready\n")
        if not ENABLE_IR_VIS_MODE:
            self.log_to_combined(f"Mode: IR Only (IR+VIS disabled)\n")
        self.log_to_combined(f"{'='*70}\n")
        self.log_to_combined(f"Python: {self.python_exe}\n")
        self.log_to_combined(f"Project Root: {self.project_root}\n")
        self.log_to_combined(f"{'='*70}\n\n")

    def browse_folder(self):
        folder = filedialog.askdirectory(initialdir=str(self.default_watch_path))
        if folder:
            self.folder_var.set(folder)

    def start_monitoring(self):
        watch_folder = Path(self.folder_var.get())
        if not watch_folder.exists():
            try:
                watch_folder.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                messagebox.showerror("Error", f"Failed to create watch folder: {str(e)}")
                return
        
        # Disable start button, enable stop and process buttons
        self.start_btn.config(state='disabled')
        self.stop_btn.config(state='normal')
        self.process_all_btn.config(state='normal')
        
        try:
            self.log_to_combined(f"\n{'='*70}\n")
            self.log_to_combined(f"SYSTEM STARTUP - {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            self.log_to_combined(f"{'='*70}\n")
            self.log_to_combined(f"Watch Folder: {watch_folder}\n")
            self.log_to_combined(f"Model Type: {self.model_var.get()}\n")
            if self.model_var.get() == "IR":
                self.log_to_combined(f"Note: _VIS folders will be ignored\n")
            if not ENABLE_FOLDER_MONITORING:
                self.log_to_combined(f"Mode: Manual Processing Only (folder monitoring disabled)\n")
            self.log_to_combined(f"{'='*70}\n\n")
            
            # Start Flask viewer
            self.log_to_combined("[1/2] Starting Flask Viewer...\n")
            flask_cmd = [
                self.python_exe,
                "-m", "waitress",
                "--listen=0.0.0.0:8000",
                "wsgi:app"
            ]
            
            self.start_process(
                "Flask Viewer",
                flask_cmd,
                cwd=str(self.viewer_path)
            )
            
            time.sleep(1.5)
            
            # Start inference monitoring
            self.log_to_combined("[2/2] Starting Inference Monitor...\n")
            model_num = "1" if self.model_var.get() == "IR+VIS" else "0"
            monitor_flag = "1" if ENABLE_FOLDER_MONITORING else "0"
            monitor_cmd = [
                self.python_exe,
                "inference.py",
                str(watch_folder),
                model_num,
                monitor_flag
            ]
            
            self.start_process(
                "Inference Monitor",
                monitor_cmd,
                cwd=str(self.services_path)
            )
            
            mode_text = f"{self.model_var.get()} Mode"
            if not ENABLE_FOLDER_MONITORING:
                mode_text += " (Manual)"
            self.status_var.set(f"🟢 System Running - {mode_text}")
            self.log_to_combined("\n✓ All systems operational\n")
            self.log_to_combined(f"{'='*70}\n\n")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to start monitoring: {str(e)}")
            self.status_var.set("❌ Failed to start")
            self.start_btn.config(state='normal')
            self.stop_btn.config(state='disabled')
            self.process_all_btn.config(state='disabled')
            import traceback
            self.log_to_combined(traceback.format_exc())

    def start_monitor_thread(self):
        """Start background thread for monitoring processes"""
        self.monitor_thread = threading.Thread(target=self.process_monitor, daemon=True)
        self.monitor_thread.start()

    def process_monitor(self):
        """Background thread for monitoring processes and updating GUI"""
        while True:
            try:
                # Process output queue
                if not self.output_queue.empty():
                    self.root.after(0, self.update_gui)
                
                # Check for dead processes
                for name, process in list(self.processes.items()):
                    if process.poll() is not None:
                        status = "✓ Completed" if process.returncode == 0 else f"❌ Error (code {process.returncode})"
                        msg = f"\n{'─'*70}\n{name} ended: {status}\n{'─'*70}\n"
                        self.output_queue.put((name, msg))
                        self.output_queue.put(("Combined Output", f"[{name}] {msg}"))
                        del self.processes[name]
                        
                        # If all processes died, reset buttons
                        if not self.processes:
                            self.root.after(0, lambda: self.start_btn.config(state='normal'))
                            self.root.after(0, lambda: self.stop_btn.config(state='disabled'))
                            self.root.after(0, lambda: self.process_all_btn.config(state='disabled'))
                            self.root.after(0, lambda: self.status_var.set("⚪ System Stopped"))
                        
            except Exception as e:
                print(f"Monitor error: {str(e)}")
            
            time.sleep(0.1)

    def read_output(self, name, process):
        """Read output from process in separate thread"""
        try:
            while True:
                line = process.stdout.readline()
                if not line:
                    break
                
                self.output_queue.put((name, line))
                
                # Add to combined with process prefix
                prefix = "🌐 Flask" if name == "Flask Viewer" else "🔬 Monitor"
                self.output_queue.put(("Combined Output", f"[{prefix}] {line}"))
                    
        except Exception as e:
            self.output_queue.put((name, f"Error reading output: {str(e)}\n"))

    def update_gui(self):
        """Update GUI with queued output (runs in main thread)"""
        try:
            count = 0
            while not self.output_queue.empty() and count < 200:
                name, text = self.output_queue.get_nowait()
                if name in self.output_widgets:
                    widget = self.output_widgets[name]
                    widget.insert(tk.END, text)
                    widget.see(tk.END)
                count += 1
                    
        except Exception as e:
            print(f"Failed to update GUI: {str(e)}")

    def log_to_combined(self, text):
        """Helper to log directly to combined output (main thread only)"""
        if "Combined Output" in self.output_widgets:
            self.output_widgets["Combined Output"].insert(tk.END, text)
            self.output_widgets["Combined Output"].see(tk.END)

    def log_to_widget(self, widget_name, text):
        """Helper to log directly to a specific widget (main thread only)"""
        if widget_name in self.output_widgets:
            self.output_widgets[widget_name].insert(tk.END, text)
            self.output_widgets[widget_name].see(tk.END)

    def stop_all(self):
        """Stop all running processes"""
        if not self.processes:
            self.log_to_combined("\n⚠ No processes to stop\n")
            return
        
        try:
            self.log_to_combined(f"\n{'='*70}\n")
            self.log_to_combined(f"STOPPING ALL PROCESSES - {time.strftime('%H:%M:%S')}\n")
            self.log_to_combined(f"{'='*70}\n")
            
            for name, process in list(self.processes.items()):
                try:
                    self.log_to_combined(f"Terminating {name}...\n")
                    parent = psutil.Process(process.pid)
                    
                    # Kill all child processes first
                    for child in parent.children(recursive=True):
                        try:
                            child.terminate()
                        except psutil.NoSuchProcess:
                            pass
                    
                    # Kill parent
                    parent.terminate()
                    
                    # Wait for termination
                    try:
                        parent.wait(timeout=3)
                        self.log_to_combined(f"✓ {name} stopped\n")
                    except psutil.TimeoutExpired:
                        parent.kill()
                        self.log_to_combined(f"✓ {name} force killed\n")
                        
                except psutil.NoSuchProcess:
                    self.log_to_combined(f"✓ {name} already stopped\n")
                except Exception as e:
                    self.log_to_combined(f"⚠ Error stopping {name}: {str(e)}\n")
                    
            self.processes.clear()
            self.status_var.set("⚪ System Stopped")
            self.start_btn.config(state='normal')
            self.stop_btn.config(state='disabled')
            self.process_all_btn.config(state='disabled')
            
            self.log_to_combined(f"{'='*70}\n")
            self.log_to_combined("All processes stopped\n")
            self.log_to_combined(f"{'='*70}\n\n")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to stop processes: {str(e)}")
            self.log_to_combined(f"\n❌ ERROR: {str(e)}\n")

    def process_all_folders(self):
        """Trigger processing of all existing folders by creating a trigger file"""
        watch_folder = Path(self.folder_var.get())
        
        if not watch_folder.exists():
            messagebox.showwarning("Warning", "Watch folder does not exist")
            return
        
        if "Inference Monitor" not in self.processes:
            messagebox.showwarning("Warning", "System must be running to process folders")
            return
        
        try:
            # Check if watch folder itself contains dat/hdr files
            has_dat = any(watch_folder.glob("*.dat"))
            has_hdr = any(watch_folder.glob("*.hdr"))
            
            # Create trigger file
            trigger_file = watch_folder / ".process_all"
            
            if has_dat and has_hdr:
                # Process only the selected folder
                trigger_file.write_text("single")
                self.log_to_combined(f"\n{'='*70}\n")
                self.log_to_combined(f"TRIGGER: Process Selected Folder - {time.strftime('%H:%M:%S')}\n")
                self.log_to_combined(f"{'='*70}\n")
                self.log_to_combined(f"Trigger file created: {trigger_file}\n")
                self.log_to_combined(f"Processing single folder with dat/hdr pair\n")
                self.log_to_combined(f"{'='*70}\n\n")
            else:
                # Process all subfolders
                trigger_file.write_text("all")
                self.log_to_combined(f"\n{'='*70}\n")
                self.log_to_combined(f"TRIGGER: Process All Folders - {time.strftime('%H:%M:%S')}\n")
                self.log_to_combined(f"{'='*70}\n")
                self.log_to_combined(f"Trigger file created: {trigger_file}\n")
                self.log_to_combined(f"Inference monitor will process all existing subfolders\n")
                self.log_to_combined(f"{'='*70}\n\n")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to create trigger file: {str(e)}")
            self.log_to_combined(f"\n❌ ERROR: {str(e)}\n")

    def on_closing(self):
        """Handle window close event"""
        if self.processes:
            response = messagebox.askyesno(
                "Confirm Exit", 
                "Processes are still running. Stop them and exit?"
            )
            if response:
                self.stop_all()
                time.sleep(0.5)  # Give processes time to stop
                self.root.quit()
        else:
            self.root.quit()

    def clear_output(self):
        """Clear all output windows"""
        for widget in self.output_widgets.values():
            widget.delete(1.0, tk.END)
        
        self.log_to_combined(f"{'='*70}\n")
        self.log_to_combined(f"Output Cleared - {time.strftime('%H:%M:%S')}\n")
        self.log_to_combined(f"{'='*70}\n\n")

    def start_process(self, name, command, cwd=None):
        """Start a single process with output redirection"""
        try:
            if name not in self.output_widgets:
                messagebox.showerror("Error", f"No output widget for {name}")
                return
            
            env = os.environ.copy()
            
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True,
                cwd=cwd,
                env=env,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            
            self.processes[name] = process
            
            threading.Thread(
                target=self.read_output,
                args=(name, process),
                daemon=True
            ).start()
            
            self.log_to_widget(name, f"\n{'─'*70}\n")
            self.log_to_widget(name, f"Process Started: {name}\n")
            self.log_to_widget(name, f"Working Directory: {cwd}\n")
            self.log_to_widget(name, f"{'─'*70}\n\n")
            
        except Exception as e:
            error_msg = f"Failed to start {name}: {str(e)}"
            self.log_to_combined(f"\n❌ ERROR: {error_msg}\n")
            messagebox.showerror("Error", error_msg)
            import traceback
            self.log_to_combined(f"\n❌ ERROR:\n{traceback.format_exc()}\n")

if __name__ == "__main__":
    try:
        root = tk.Tk()
        app = InferenceController(root)
        root.mainloop()
    except Exception as e:
        print(f"Fatal error: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)