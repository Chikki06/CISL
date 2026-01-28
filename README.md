# Hyperspectral Tissue Viewer & Inference Pipeline

A complete end-to-end pipeline for hyperspectral infrared (IR) image processing, neural network inference, and web-based tissue visualization. This system converts multi-channel hyperspectral data into RGB images using deep learning models.

---

## Table of Contents

1. [Overview](#overview)
2. [Project Structure](#project-structure)
3. [Folder Descriptions](#folder-descriptions)
4. [Archive Structure](#archive-structure)
5. [Installation & Setup](#installation--setup)
6. [Local Development](#local-development)
7. [Windows Services Compilation](#windows-services-compilation)
8. [Firebase Configuration](#firebase-configuration)
9. [Server Deployment](#server-deployment)
10. [Security](#security)
11. [License](#license)

---

## Overview

This project provides:

- **Neural Network Inference**: ResNet50-based encoder-decoder with attention mechanisms for IR-to-RGB translation
- **Web Viewer**: Flask-based web application for browsing and viewing processed tissue images
- **File Transfer Services**: Socket-based file transfer between acquisition workstations and inference servers
- **Windows GUI**: Desktop application for monitoring and triggering inference jobs

---

## Project Structure

```
├── endpoint/               # Socket-based inference server
├── inference-project/      # Core inference logic and model definitions
│   ├── src/               # Source code for inference pipeline
│   ├── files/             # Input folder for files to process
│   ├── graphs/            # Output statistics and analysis
│   └── saved_models/      # Pre-trained model weights
├── services/              # Windows services and monitoring tools
│   └── otherdist/         # File transfer utilities (sender/receiver)
├── viewer/                # Flask web application
│   ├── static/            # CSS, JavaScript, HTML templates
│   ├── files/             # Served image files
│   └── thumbnail/         # Generated thumbnails
├── MODEL_ARCHITECTURE.md  # Detailed neural network documentation
├── Server.md              # Server deployment guide
└── requirements.txt       # Python dependencies
```

---

## Folder Descriptions

### `/endpoint`

**Purpose**: High-performance socket-based inference server

- `server.py` - TCP socket server that receives raw hyperspectral data, performs GPU inference, and returns RGB images
- Implements the full neural network model (ResNet50 encoder, CBAM attention, U-Net decoder)
- Designed for real-time inference with low latency

**Usage**: Run on GPU-equipped server to process incoming hyperspectral data streams.

---

### `/inference-project`

**Purpose**: Core inference pipeline and batch processing

| Subfolder | Description |
|-----------|-------------|
| `src/` | Main inference scripts, dataset loaders, model converters |
| `files/` | Input directory - place hyperspectral folders here for processing |
| `saved_models/` | Pre-trained model weights (.pth, .onnx, .engine, .ts formats) |
| `graphs/` | Output statistics and performance analysis |
| `imagesT/` | Temporary image processing directory |

**Key Scripts in `src/`**:

| Script | Description |
|--------|-------------|
| `main.py` | Primary inference entry point |
| `DRB.py` | Model architecture definition |
| `tensorrt_inference_server.py` | TensorRT-optimized inference |
| `convert_tiff_to_szi.py` | TIFF to SZI format converter |
| `thumbnail.py` | Generate image thumbnails |

---

### `/services`

**Purpose**: Windows desktop application and file transfer utilities

- `inference.py` - Folder monitoring script (watches for new uploads, triggers inference)
- `inferenceexe.py` - Windows GUI application for inference control

**Subfolder: `otherdist/`**

| File | Description |
|------|-------------|
| `sender.py` | Monitors folders and sends hyperspectral files to remote server |
| `receiver.py` | Receives files from acquisition workstations |
| `run_IR.bat` | Batch script to run IR-only inference |
| `run_IR+VIS.bat` | Batch script to run combined IR+VIS inference |
| `run_flask.bat` | Start local Flask development server |

---

### `/viewer`

**Purpose**: Flask web application for image viewing and management

- `app.py` - Main Flask application with REST API endpoints
- `wsgi.py` - WSGI entry point for production deployment (Gunicorn)
- `barcode_utils.py` - Utilities for parsing sample barcode data
- `firebase_auth.py` - Firebase authentication integration

| Subfolder | Description |
|-----------|-------------|
| `static/` | CSS, JavaScript, HTML templates |
| `files/` | Processed images served to clients |
| `thumbnail/` | Auto-generated image thumbnails |
| `instance/` | SQLite database (auto-generated) |

---

## Archive Structure

The archive (`/mnt/archive`) contains all processed and raw hyperspectral data:

```
/mnt/archive/
├── Processed/          # Inference output (RGB images)
│   ├── Frozen/         # Frozen section samples
│   ├── HE/             # H&E stained samples
│   ├── IR/             # Infrared-only processed
│   └── VIS/            # Visible light processed
└── RAW/                # Original acquisition data
    ├── Trip0/          # Acquisition sessions
    │   ├── HE/         # H&E brightfield images
    │   └── IR_VIS/     # Combined IR + visible data
    ├── Trip1/
    └── ...
```

**Tissue Categories**:
- `Frozen/` - Cryosectioned frozen tissue
- `HE/` - Hematoxylin & Eosin stained slides
- `IR/` - Pure infrared spectral data
- `VIS/` - Visible wavelength data

### RAW Folder Structure

Raw data is organized by acquisition trip/session:

```
RAW/Trip<N>/
├── <SampleID1>/
    ├──IR/
    └──VIS/
├── <SampleID2>/
└── <SampleID3>/
```

---

## Installation & Setup

### Prerequisites

- Python 3.10+
- NVIDIA GPU with CUDA support
- Miniconda/Anaconda

### Environment Setup

```bash
# Create conda environment
conda create -n torchenv python=3.13
conda activate torchenv

# Install PyTorch with CUDA
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu130

# Install pyvips for image processing
conda install -c conda-forge pyvips

# Install remaining dependencies
pip install -r requirements.txt
```

---

## Local Development

### Running the Viewer Locally

```bash
cd viewer
python app.py
```

Access at: `http://localhost:5000`

### Running Inference Locally

```bash
cd inference-project/src
python main.py
```

### Folder Monitoring (Windows)

```bash
cd services
python inference.py
```

---

## Windows Services Compilation

The inference controller can be compiled into a standalone Windows executable:

### Prerequisites

```bash
pip install pyinstaller
```

### Build Executable

```bash
cd services
pyinstaller --onefile --windowed --name inference inferenceexe.py
```

The executable will be created in `services/dist/inference.exe`

### File Transfer Utilities

Build sender/receiver executables:

```bash
cd services/otherdist

# Build receiver
pyinstaller --onefile --windowed --name receiver receiverexe.py

# Build sender  
pyinstaller --onefile --windowed --name sender senderexe.py
```

### Configuration

Edit paths in `inferenceexe.py` before compiling:

```python
self.project_root = Path("C:/Users/YourUser/project-folder")
self.default_watch_path = self.project_root / "inference-project/files"
```

---

## Firebase Configuration

Firebase is used for user authentication in the web viewer. Follow these steps to configure:

### 1. Create Firebase Project

1. Go to [Firebase Console](https://console.firebase.google.com/)
2. Create a new project or select existing
3. Enable **Authentication** → **Sign-in methods** → Enable Email/Password

### 2. Generate Service Account Key

1. Go to **Project Settings** → **Service Accounts**
2. Click **Generate new private key**
3. Save as `privatekey.json` in the `viewer/` folder

### 3. Get Web App Configuration

1. Go to **Project Settings** → **General**
2. Under "Your apps", add a Web app
3. Copy the configuration object

### 4. Create Configuration File

Create `viewer/firebase_config.py` from the template:

```bash
cp viewer/firebase_config.py.example viewer/firebase_config.py
```

Edit with your credentials:

```python
# Firebase Admin SDK configuration (from privatekey.json)
FIREBASE_ADMIN_CONFIG = {
    "type": "service_account",
    "project_id": "your-project-id",
    "private_key_id": "your-key-id",
    "private_key": "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n",
    "client_email": "firebase-adminsdk-xxxxx@your-project.iam.gserviceaccount.com",
    "client_id": "123456789",
    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
    "token_uri": "https://oauth2.googleapis.com/token",
    "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
    "client_x509_cert_url": "https://www.googleapis.com/robot/v1/metadata/x509/..."
}

# Pyrebase configuration (from web app config)
FIREBASE_CONFIG = {
    "apiKey": "your-api-key",
    "authDomain": "your-project.firebaseapp.com",
    "databaseURL": "https://your-project.firebaseio.com",
    "projectId": "your-project-id",
    "storageBucket": "your-project.appspot.com",
    "messagingSenderId": "123456789",
    "appId": "1:123456789:web:abcdef123456"
}
```

### 5. Security Notes

- **NEVER** commit `firebase_config.py` or `privatekey.json` to version control
- These files are already in `.gitignore`
- Use environment variables for production deployments

---

## Server Deployment

For full server deployment (Nginx, SSL, systemd), see [Server.md](Server.md).

Quick start:

```bash
# Enable and start the viewer service
sudo systemctl enable --now viewer.service

# Check status
sudo systemctl status viewer.service
```

---

## Model Architecture

For detailed documentation on the neural network architecture (ResNet50 encoder, CBAM attention, FPN decoder), see [MODEL_ARCHITECTURE.md](MODEL_ARCHITECTURE.md).

---

## Security

For security configuration, best practices, and production deployment checklist, see [SECURITY.md](SECURITY.md).

Key points:
- Set `FLASK_SECRET_KEY` environment variable in production
- Configure `firebase_config.py` from the provided template
- Never commit sensitive files (`.gitignore` is pre-configured)
- Use HTTPS in production

---

## License

This project is licensed under the MIT License.
