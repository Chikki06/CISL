from flask import Flask, send_from_directory, jsonify, make_response
import time
import logging
from zipfile import ZipFile
from io import BytesIO
import os
from functools import lru_cache
from flask_compress import Compress
import PIL.Image

PIL.Image.MAX_IMAGE_PIXELS = None

app = Flask(__name__, static_url_path='')
Compress(app)
logging.basicConfig(level=logging.INFO)

# Local storage configuration
FILES_DIRECTORY = "files"

# Cache settings
CACHE_TIMEOUT = 3600  # 1 hour
DZI_CACHE_TIMEOUT = 7200  # 2 hours for DZI files

image_list_cache = {'timestamp': 0, 'data': []}

def get_szi_zip(image_id):
    file_path = os.path.join(FILES_DIRECTORY, f"{image_id}.szi")
    return ZipFile(file_path, 'r')

@lru_cache(maxsize=64)
def get_dzi_content(image_id):
    with get_szi_zip(image_id) as z:
        for name in z.namelist():
            if name.endswith('.dzi'):
                return z.read(name)
    raise FileNotFoundError("No .dzi file found in archive")

@app.route('/')
def serve_viewer():
    return send_from_directory('.', 'static/viewer.html')

@app.route('/static/<path:path>')
def serve_static(path):
    return send_from_directory('static', path)

@app.route('/dzi/<image_id>.dzi')
def get_dzi(image_id):
    try:
        dzi_content = get_dzi_content(image_id)
        response = make_response(dzi_content, 200)
        response.headers['Content-Type'] = 'application/xml'
        response.headers['Cache-Control'] = f'public, max-age={DZI_CACHE_TIMEOUT}'
        response.headers['X-Accel-Buffering'] = 'no'  # Disable nginx buffering if applicable
        return response
    except Exception as e:
        logging.error(f"Failed to serve .dzi for {image_id}: {str(e)}")
        return jsonify({"error": "Failed to serve .dzi", "details": str(e)}), 404

@app.route('/dzi/<image_id>_files/<int:level>/<int:col>_<int:row>.<format>')
def get_tile(image_id, level, col, row, format):
    try:
        with get_szi_zip(image_id) as z:
            tile_path = f"{image_id}_files/{level}/{col}_{row}.{format}"
            if tile_path not in z.namelist():
                raise FileNotFoundError(f"Tile {tile_path} not found in archive.")
            tile_data = z.read(tile_path)
            response = make_response(tile_data)
            response.headers['Content-Type'] = f'image/{format}'
            response.headers['Cache-Control'] = f'public, max-age={CACHE_TIMEOUT}'
            return response
    except Exception as e:
        logging.error(f"Failed to serve tile {image_id} {level}/{col}_{row}: {str(e)}")
        return jsonify({"error": "Failed to fetch tile", "details": str(e)}), 404

@app.route('/available-images')
def get_available_images():
    try:
        current_time = time.time()
        if current_time - image_list_cache['timestamp'] < CACHE_TIMEOUT:
            return jsonify(image_list_cache['data'])

        available_file = os.path.join(FILES_DIRECTORY, 'available.txt')
        with open(available_file, 'r') as f:
            available_data = f.read()

        images = [line.strip() for line in available_data.split('\n') if line.strip()]

        image_list_cache['timestamp'] = current_time
        image_list_cache['data'] = images

        response = make_response(jsonify(images))
        response.headers['Cache-Control'] = f'public, max-age={CACHE_TIMEOUT}'
        return response
    except Exception as e:
        logging.error(f"Error in get_available_images: {str(e)}")
        return jsonify({"error": "Failed to fetch available images", "details": str(e)}), 500

# Configure for production
app.config['PROPAGATE_EXCEPTIONS'] = True
app.config['PREFERRED_URL_SCHEME'] = 'https'
