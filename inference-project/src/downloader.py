import os
import subprocess

folders = ["6212_Ovary"]

# Configuration
REMOTE_USER = "akshahi2"
REMOTE_HOST = "bioe-cisl-dlnas.beckman.illinois.edu"
REMOTE_BASE_PATH = "/mnt/pool1/archive/Frozen"
LOCAL_BASE_PATH = "/mnt/archive/Processed/Frozen"
PASSWORD = "P@ssword"

# Create base directory if it doesn't exist
os.makedirs(LOCAL_BASE_PATH, exist_ok=True)

for folder in folders:
    # Create local directories
    local_folder_path = os.path.join(LOCAL_BASE_PATH, folder)
    vis_path = os.path.join(local_folder_path, "VIS")
    ir_path = os.path.join(local_folder_path, "IR")
    
    os.makedirs(vis_path, exist_ok=True)
    os.makedirs(ir_path, exist_ok=True)
    
    print(f"Processing {folder}...")
    
    # Download VIS files
    remote_vis = f"{REMOTE_USER}@{REMOTE_HOST}:{REMOTE_BASE_PATH}/{folder}/VIS/*"
    print(f"Downloading VIS files to {vis_path}")
    scp_vis_cmd = ["sshpass", "-p", PASSWORD, "scp", remote_vis, vis_path]
    subprocess.run(scp_vis_cmd)
    
    # Download IR files
    remote_ir = f"{REMOTE_USER}@{REMOTE_HOST}:{REMOTE_BASE_PATH}/{folder}/IR/*"
    print(f"Downloading IR files to {ir_path}")
    scp_ir_cmd = ["sshpass", "-p", PASSWORD, "scp", remote_ir, ir_path]
    subprocess.run(scp_ir_cmd)
    
    print(f"Completed {folder}\n")

print("All downloads complete!")
