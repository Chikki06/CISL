# Inference Server setup guide

## Expectations

`/mnt/archive` points to archive of all samples processed either on a remote or local disk.

Refer to end to format 20TB disk (default WDC on dell workstations), and download archive on it from source.

2 subfolders:
```
├── Processed
├── RAW
```

## Setup Overview

There are 3 main things to be setup to enable this suite of programs from inference to viewer output.

Visit https://pytorch.org/get-started/locally/ and find appropriate version of https://developer.nvidia.com/cuda-toolkit

Here we are using Python 3.13, CUDA 13.0, PyTorch 2.9.0 on a Ubuntu 24.04 LTS system.

## 1. Conda Install and Setup

```bash
wget https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh
bash Miniconda3-latest-Linux-x86_64.sh
export PATH="$HOME/miniconda3/bin:$PATH"
source ~/.bashrc
conda --version
conda create -n torchenv python=3.13
```

## 2. CUDA and Driver Install

```bash
sudo apt-get install -y nvidia-driver-580-open
wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64/cuda-ubuntu2404.pin
sudo mv cuda-ubuntu2404.pin /etc/apt/preferences.d/cuda-repository-pin-600
wget https://developer.download.nvidia.com/compute/cuda/13.0.2/local_installers/cuda-repo-ubuntu2404-13-0-local_13.0.2-580.95.05-1_amd64.deb
sudo dpkg -i cuda-repo-ubuntu2404-13-0-local_13.0.2-580.95.05-1_amd64.deb
sudo cp /var/cuda-repo-ubuntu2404-13-0-local/cuda-*-keyring.gpg /usr/share/keyrings/
sudo apt-get update
sudo apt-get -y install cuda-toolkit-13-0
echo 'export PATH=/usr/local/cuda-13.0/bin:$PATH' >> ~/.bashrc
echo 'export LD_LIBRARY_PATH=/usr/local/cuda-13.0/lib64:$LD_LIBRARY_PATH' >> ~/.bashrc
source ~/.bashrc
```

## 3. Git and Repo Setup

```bash
sudo apt install git
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
sudo apt install gh
gh auth login
git clone https://github.com/Chikki06/SocketInference
cd SocketInference
```

## 4. Torch and Package Install

```bash
conda activate torchenv
conda install -c conda-forge pyvips
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu130
pip install -r requirements.txt
```

**Note:** Not needed for local host implementation. Intended for main server.

## 5. Nginx, Systemctl and UFW

```bash
sudo apt update
sudo apt install -y nginx
sudo apt install -y ufw
```

## 6. Setup viewer.service

```bash
sudo chown -R labuser:labuser /home/labuser/SocketInference
sudo chmod 755 /home/labuser/SocketInference/viewer
sudo nano /etc/systemd/system/viewer.service
```

Enter the following:

```ini
[Unit]
Description=Gunicorn app with Conda env
After=network.target

[Service]
User=labuser
Group=www-data
WorkingDirectory=/home/labuser/SocketInference/viewer
ExecStart=/bin/bash -c 'source /home/labuser/miniconda3/etc/profile.d/conda.sh && conda activate torchenv && gunicorn --workers 3 --bind unix:/home/labuser/SocketInference/viewer/viewer.sock wsgi:app'
Restart=always
Environment="PYTHONUNBUFFERED=1"

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now viewer.service
sudo systemctl status viewer.service --no-pager
```

## 7. Setup SSL Certificate with Certbot

```bash
sudo apt update
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d cisl-inference.beckman.illinois.edu
```

## 8. Setup Nginx

```bash
sudo nano /etc/nginx/sites-available/viewer
```

Enter the following:

```nginx
server {
    listen 443 ssl;
    server_name cisl-inference.beckman.illinois.edu;

    ssl_certificate /etc/letsencrypt/live/cisl-inference.beckman.illinois.edu/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/cisl-inference.beckman.illinois.edu/privkey.pem;
    include /etc/letsencrypt/options-ssl-nginx.conf;
    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;

    location / {
        proxy_pass http://unix:/home/labuser/SocketInference/viewer/viewer.sock:;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

server {
    listen 80;
    server_name cisl-inference.beckman.illinois.edu;
    return 301 https://$host$request_uri;
}
```

```bash
sudo usermod -a -G labuser www-data
sudo chmod 755 /home/labuser
sudo chmod 755 /home/labuser/SocketInference
sudo chmod 755 /home/labuser/SocketInference/viewer
sudo ln -s /etc/nginx/sites-available/viewer /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

## 9. Firewall Setup

```bash
sudo ufw enable
sudo ufw allow 22/tcp
sudo ufw allow 'Nginx Full'
sudo ufw status verbose
```

---

## EXTRAS

### 20TB Disk Setup

#### 1. Find Disk Name

Find disk name using the command (disk size will be listed in T):

```bash
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT
```

#### 2. Format Disk

Use disk name in this example we will call it `<disk>`, we will format it call it `<disk>` again with a partition called `<disk>1`.

```bash
sudo wipefs -a /dev/<disk>
sudo parted /dev/<disk> --script mklabel gpt
sudo parted /dev/<disk> --script mkpart primary ext4 0% 100%
sudo mkfs.ext4 -L data20TB /dev/<disk>1
sudo mkdir -p /mnt/archive
sudo mount /dev/<disk>1 /mnt/archive
sudo blkid /dev/<disk>1
```

#### 3. Get UUID

Expected output:
```
UUID="1234abcd-..." TYPE="ext4" PARTLABEL="primary"
```

Now add the UUID to the line below:
```
/dev/disk/by-uuid/<UUID> /mnt/archive ext4 defaults 0 2
```

#### 4. Update fstab

In the following file add the line above with your UUID:

```bash
sudo nano /etc/fstab
sudo mount -a
```

#### 5. Give Edit Permissions

```bash
sudo chown labuser:labuser /mnt/archive
```