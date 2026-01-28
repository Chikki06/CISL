from flask import Flask, send_from_directory, jsonify, make_response, render_template, request, redirect, url_for, session
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_compress import Compress
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import logging
from zipfile import ZipFile
import os
import csv
import json
from functools import wraps
import barcode_utils
import base64
from datetime import datetime, timedelta
import pytz
import re
import uuid
import threading
import time

try:
    import firebase_auth
    FIREBASE_ENABLED = firebase_auth.init_firebase()
    if FIREBASE_ENABLED:
        logging.info("Firebase authentication enabled")
    else:
        logging.warning("Firebase authentication disabled - using local authentication only")
except Exception as e:
    logging.warning(f"Could not import firebase_auth: {e}")
    FIREBASE_ENABLED = False

def parse_acquisition_time(time_str):
    """Parse acquisition time string into datetime object"""
    if not time_str:
        return None
    
    clean_time_str = time_str.strip()
    # Remove timezone info
    clean_time_str = re.sub(r'[+-]\d{2}:\d{2}$', '', clean_time_str)
    clean_time_str = re.sub(r'[+-]\d{4}$', '', clean_time_str)
    clean_time_str = re.sub(r'Z$', '', clean_time_str)
    
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S.%f",
    ]
    
    for fmt in formats:
        try:
            return datetime.strptime(clean_time_str, fmt)
        except ValueError:
            continue
    
    # Handle ISO format with long microseconds
    try:
        iso_pattern = r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\.(\d+)$'
        match = re.match(iso_pattern, clean_time_str)
        if match:
            base_time = match.group(1)
            microseconds = match.group(2)[:6].ljust(6, '0')
            datetime_str = f"{base_time}.{microseconds}"
            return datetime.strptime(datetime_str, "%Y-%m-%dT%H:%M:%S.%f")
    except Exception:
        pass
    
    return None

app = Flask(__name__, static_url_path='', template_folder='static/html', static_folder='static')

# SECURITY: Set SECRET_KEY via environment variable in production
# Generate a secure key with: python -c "import secrets; print(secrets.token_hex(32))"
app.config['SECRET_KEY'] = os.environ.get('FLASK_SECRET_KEY', 'dev-only-insecure-key-change-in-production')

# Session configuration for production with HTTPS
app.config['SESSION_COOKIE_SECURE'] = True  # Production with HTTPS
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = 3600  # 1 hour
app.config['SESSION_COOKIE_NAME'] = 'tissue_viewer_session'

CORS(app)
Compress(app)
logging.basicConfig(level=logging.INFO)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to access this page.'
login_manager.session_protection = 'strong'  # Enhanced session protection

# Database configuration
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///tissue_images.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)
migrate = Migrate(app, db)

# File serving configuration
FILES_DIRECTORY = "files"
CACHE_TIMEOUT = 3600
DZI_CACHE_TIMEOUT = 7200

# Central Time configuration
CENTRAL_TZ = pytz.timezone('America/Chicago')

def get_central_time():
    """Get current time in Central Time zone"""
    return datetime.now(CENTRAL_TZ)

def utc_to_central(utc_dt):
    """Convert UTC datetime to Central Time"""
    if utc_dt.tzinfo is None:
        utc_dt = pytz.UTC.localize(utc_dt)
    return utc_dt.astimezone(CENTRAL_TZ)

def central_to_utc(central_dt):
    """Convert Central Time to UTC for database storage"""
    if central_dt.tzinfo is None:
        central_dt = CENTRAL_TZ.localize(central_dt)
    return central_dt.astimezone(pytz.UTC).replace(tzinfo=None)

def get_available_images_from_db():
    """Get available images from database"""
    images = AvailableImage.query.filter_by(is_active=True).all()
    return [{'name': img.name, 'resolution': img.resolution, 'image_type': img.image_type} for img in images]

def get_image_subdir(image_name):
    """Get subdirectory for an image from database"""
    img = AvailableImage.query.filter_by(name=image_name, is_active=True).first()
    return img.image_type if img else 'IR'  # Default to IR if not found

subscribers = []

# User roles
ROLE_GUEST = 'guest'
ROLE_ADMIN = 'admin'

def is_admin_email(email):
    """Check if email belongs to an admin user in the database"""
    user = User.query.filter_by(email=email, role=ROLE_ADMIN).first()
    return user is not None

# Database Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), nullable=True)
    role = db.Column(db.String(20), nullable=False, default=ROLE_GUEST)
    firebase_uid = db.Column(db.String(128), unique=True, nullable=True)  # Firebase UID
    email = db.Column(db.String(120), unique=True, nullable=True)  # User email

    def __repr__(self):
        return f'<User {self.email or self.username or self.id}>'

class Tissue_Images(db.Model):
    unique_id = db.Column(db.Integer, primary_key=True)
    sample_id = db.Column(db.String(200), nullable=False, default="NA")
    organ = db.Column(db.String(200), nullable=False, default="NA")
    procedure = db.Column(db.String(200), nullable=False, default="NA")
    block = db.Column(db.String(200), nullable=False, default="NA")
    preop_diagnosis = db.Column(db.String(200), nullable=False, default="NA")
    site = db.Column(db.String(200), nullable=False, default="NA")
    reason_for_frozen = db.Column(db.String(200), nullable=False, default="NA")
    interpretation = db.Column(db.String(200), nullable=False, default="NA")
    tissue_type = db.Column(db.String(200), nullable=False, default="NA")
    stain_type = db.Column(db.String(200), nullable=False, default="NA")
    tissue_preparation = db.Column(db.String(200), nullable=False, default="NA")
    image_type = db.Column(db.String(200), nullable=False, default="NA")
    spectrum_type = db.Column(db.String(200), nullable=False, default="Multispectral")
    directory = db.Column(db.String(200), nullable=False, default="NA")
    filename = db.Column(db.String(200), nullable=False, default="NA")
    bands = db.Column(db.String(200), nullable=False, default="NA")
    dimensions = db.Column(db.String(200), nullable=False, default="NA")
    pixel_size = db.Column(db.String(200), nullable=False, default="NA")
    acquisition_time = db.Column(db.DateTime, nullable=True)
    has_IR = db.Column(db.String(200), nullable=False, default="NA")
    has_VIS = db.Column(db.String(200), nullable=False, default="NA")
    sync_path = db.Column(db.Boolean, nullable=False, default=True)
    QR = db.Column(db.String(200), nullable=False, default="NA")
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_by = db.Column(db.String(100), default='system')
    created_at = db.Column(db.DateTime, default=lambda: central_to_utc(get_central_time()))
    data_type = db.Column(db.String(100), nullable=False, default='RAW')
    
    # Relationship to User model
    user = db.relationship('User', backref='tissue_images')

    def __repr__(self):
        return f'<Tissue_Images {self.unique_id}>'

    @property
    def created_at_central(self):
        """Get created_at time in Central Time"""
        if self.created_at:
            if self.created_at.tzinfo is None:
                # Assume UTC if no timezone info
                utc_dt = pytz.UTC.localize(self.created_at)
            else:
                utc_dt = self.created_at
            return utc_dt.astimezone(CENTRAL_TZ)
        return None

class Annotation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    image_id = db.Column(db.String(200), nullable=False)
    image_type = db.Column(db.String(50), nullable=False, default='IR')  # 'IR', 'IR+VIS', 'VIS', 'HE', etc.
    annotation_data = db.Column(db.Text, nullable=False)  # JSON string
    created_at = db.Column(db.DateTime, default=lambda: central_to_utc(get_central_time()))
    updated_at = db.Column(db.DateTime, default=lambda: central_to_utc(get_central_time()), 
                           onupdate=lambda: central_to_utc(get_central_time()))
    
    # Relationship
    user = db.relationship('User', backref='annotations')
    
    @property
    def created_at_central(self):
        """Get created_at time in Central Time"""
        if self.created_at:
            if self.created_at.tzinfo is None:
                utc_dt = pytz.UTC.localize(self.created_at)
            else:
                utc_dt = self.created_at
            return utc_dt.astimezone(CENTRAL_TZ)
        return None
    
    @property
    def updated_at_central(self):
        """Get updated_at time in Central Time"""
        if self.updated_at:
            if self.updated_at.tzinfo is None:
                utc_dt = pytz.UTC.localize(self.updated_at)
            else:
                utc_dt = self.updated_at
            return utc_dt.astimezone(CENTRAL_TZ)
        return None

class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    table_name = db.Column(db.String(50), nullable=False)
    record_id = db.Column(db.Integer, nullable=False)
    action = db.Column(db.String(20), nullable=False)  # CREATE, UPDATE, DELETE
    old_values = db.Column(db.Text)  # JSON string of old values
    new_values = db.Column(db.Text)  # JSON string of new values
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    timestamp = db.Column(db.DateTime, default=lambda: central_to_utc(get_central_time()))

    @property
    def timestamp_central(self):
        """Get timestamp in Central Time"""
        if self.timestamp:
            if self.timestamp.tzinfo is None:
                # Assume UTC if no timezone info
                utc_dt = pytz.UTC.localize(self.timestamp)
            else:
                utc_dt = self.timestamp
            return utc_dt.astimezone(CENTRAL_TZ)
        return None

class AvailableImage(db.Model):
    __tablename__ = 'available_image'
    __table_args__ = (db.UniqueConstraint('name', 'image_type', name='uix_name_image_type'),)
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    resolution = db.Column(db.String(50), nullable=False)
    image_type = db.Column(db.String(50), nullable=False, index=True)  # 'IR', 'IR+VIS', 'VIS', 'HE', etc.
    added_at = db.Column(db.DateTime, nullable=False, default=lambda: central_to_utc(get_central_time()))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    
    def __repr__(self):
        return f'<AvailableImage {self.name} - {self.resolution} - {self.image_type}>'
    
    @property
    def added_at_central(self):
        """Get added_at time in Central Time"""
        if self.added_at:
            if self.added_at.tzinfo is None:
                utc_dt = pytz.UTC.localize(self.added_at)
            else:
                utc_dt = self.added_at
            return utc_dt.astimezone(CENTRAL_TZ)
        return None
    
    @property
    def subdir(self):
        """Get subdirectory based on image_type"""
        return self.image_type

def create_audit_log(table_name, record_id, action, old_values=None, new_values=None):
    """Create audit log entry"""
    # Convert datetime objects to ISO format strings for JSON serialization
    def convert_datetime_for_json(obj):
        if isinstance(obj, dict):
            return {k: convert_datetime_for_json(v) for k, v in obj.items()}
        elif isinstance(obj, datetime):
            return obj.isoformat()
        else:
            return obj
    
    old_values_json = None
    new_values_json = None
    
    if old_values:
        old_values_converted = convert_datetime_for_json(old_values)
        old_values_json = json.dumps(old_values_converted)
    
    if new_values:
        new_values_converted = convert_datetime_for_json(new_values)
        new_values_json = json.dumps(new_values_converted)
    
    # Safe check for current_user - handle case where it's None (background threads)
    user_id = None
    if current_user and hasattr(current_user, 'is_authenticated') and current_user.is_authenticated:
        user_id = current_user.id
    
    audit = AuditLog(
        table_name=table_name,
        record_id=record_id,
        action=action,
        old_values=old_values_json,
        new_values=new_values_json,
        user_id=user_id
    )
    db.session.add(audit)

# Initialize database and create default admin user
def init_database():
    """Initialize database tables and create default admin user if needed"""
    try:
        # Create all tables
        db.create_all()
        logging.info("Database tables created successfully")
        
            
    except Exception as e:
        logging.error(f"Error initializing database: {str(e)}")
        # If there's an error, try to rollback
        try:
            db.session.rollback()
        except:
            pass

# Initialize database when app starts
with app.app_context():
    init_database()

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != ROLE_ADMIN:
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

@login_manager.user_loader
def load_user(user_id):
    try:
        return User.query.get(int(user_id))
    except Exception as e:
        logging.error(f"Error loading user {user_id}: {str(e)}")
        return None

# Add session validation before each request
@app.before_request
def before_request():
    # Skip validation for static files, login page, and public routes
    if request.endpoint and (
        request.endpoint.startswith('static') or 
        request.endpoint in ['login', 'serve_viewer', 'get_available_images'] or
        request.endpoint.startswith('get_') or  # Image serving endpoints
        request.endpoint.startswith('api')  # API endpoints
    ):
        return
    
    # For admin-required routes, ensure user is still valid
    admin_endpoints = [
        'tissue_images', 'tissue_images_detailed', 'addData', 'qr_page', 'update', 'sync_me', 
        'sync_all', 'delete', 'received_add_data', 'received_numqrs', 'QRlink',
        'maintenance', 'user_control'
    ]
    
    if request.endpoint in admin_endpoints:
        if not current_user.is_authenticated:
            return redirect(url_for('login', next=request.url))
        
        # Verify user still exists in database and has admin role
        try:
            user = User.query.get(current_user.id)
            if not user or user.role != ROLE_ADMIN:
                logout_user()
                return redirect(url_for('login', next=request.url))
        except Exception as e:
            logging.error(f"Error validating user session: {str(e)}")
            logout_user()
            return redirect(url_for('login', next=request.url))

# Helper functions for image serving
def get_szi_zip(image_id, subdir):
    szi_path = os.path.join(FILES_DIRECTORY, subdir, f"{image_id}.szi")
    return ZipFile(szi_path, 'r')

def get_dzi_content(image_id, subdir):
    with get_szi_zip(image_id, subdir) as z:
        for name in z.namelist():
            if name.endswith('.dzi'):
                return z.read(name)
    raise FileNotFoundError("No .dzi file found in archive")

# Authentication routes
@app.route('/login', methods=['GET', 'POST'])
def login():
    """Login page with Firebase Google Sign-In"""
    # If user is already authenticated, redirect them
    if current_user.is_authenticated:
        next_page = request.args.get('next')
        if next_page:
            return redirect(next_page)
        # Redirect admin users to database, others to viewer
        if current_user.role == ROLE_ADMIN:
            return redirect(url_for('tissue_images'))
        else:
            return redirect(url_for('serve_viewer'))
    
    return render_template('login.html', next=request.args.get('next'))

@app.route('/logout')
@login_required
def logout():
    logout_user()
    # Clear Firebase session data if present
    session.pop('firebase_user', None)
    return redirect(url_for('serve_viewer'))

# Firebase Authentication Routes
@app.route('/api/firebase/verify-token', methods=['POST'])
def firebase_verify_token():
    """Verify Firebase ID token and create/login user"""
    if not FIREBASE_ENABLED:
        return jsonify({'error': 'Firebase authentication not enabled'}), 503
    
    try:
        data = request.get_json()
        id_token = data.get('idToken')
        
        if not id_token:
            return jsonify({'error': 'Missing ID token'}), 400
        
        # Verify the token
        decoded_token = firebase_auth.verify_firebase_token(id_token)
        
        if not decoded_token:
            return jsonify({'error': 'Invalid or expired token'}), 401
        
        firebase_uid = decoded_token.get('uid')
        email = decoded_token.get('email')
        name = decoded_token.get('name', email.split('@')[0] if email else 'user')
        
        # Determine role based on whitelist in database
        is_admin = is_admin_email(email)
        role = ROLE_ADMIN if is_admin else ROLE_GUEST
        
        # Log authentication attempt
        app.logger.info(f"Firebase auth attempt - Email: {email}, UID: {firebase_uid}, Admin: {is_admin}")
        
        # Find or create user in database
        user = User.query.filter_by(firebase_uid=firebase_uid).first()
        
        if not user:
            # Check if user exists by email
            user = User.query.filter_by(email=email).first()
            if user:
                # Link existing user to Firebase UID (preserve existing role)
                user.firebase_uid = firebase_uid
            else:
                # Create new user with default role
                user = User(
                    username=name,
                    email=email,
                    firebase_uid=firebase_uid,
                    role=role
                )
                db.session.add(user)
        # else: existing user found - preserve their current role, don't overwrite
        
        db.session.commit()
        
        # Log the user in
        login_user(user, remember=True)
        
        # Store Firebase user info in session
        session['firebase_user'] = {
            'uid': firebase_uid,
            'email': email,
            'name': name,
            'picture': decoded_token.get('picture')
        }
        
        return jsonify({
            'success': True,
            'user': {
                'id': user.id,
                'username': user.email or user.username,
                'email': user.email,
                'role': user.role
            }
        })
        
    except Exception as e:
        logging.error(f"Firebase token verification error: {str(e)}")
        return jsonify({'error': 'Authentication failed'}), 500

@app.route('/api/firebase/register', methods=['POST'])
def firebase_register():
    """Register a new user via Firebase"""
    if not FIREBASE_ENABLED:
        return jsonify({'error': 'Firebase authentication not enabled'}), 503
    
    try:
        data = request.get_json()
        email = data.get('email')
        password = data.get('password')
        display_name = data.get('displayName')
        
        if not email or not password:
            return jsonify({'error': 'Email and password required'}), 400
        
        # Create user in Firebase
        firebase_user = firebase_auth.create_firebase_user(email, password, display_name)
        
        if not firebase_user:
            return jsonify({'error': 'Failed to create Firebase user'}), 500
        
        # Create user in local database
        user = User(
            username=display_name or email.split('@')[0],
            email=email,
            firebase_uid=firebase_user.uid,
            role=ROLE_GUEST
        )
        db.session.add(user)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'User registered successfully',
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email
            }
        })
        
    except Exception as e:
        logging.error(f"Firebase registration error: {str(e)}")
        return jsonify({'error': 'Registration failed'}), 500

@app.route('/api/firebase/current-user')
@login_required
def firebase_current_user():
    """Get current user information"""
    firebase_user = session.get('firebase_user', {})
    
    return jsonify({
        'user': {
            'id': current_user.id,
            'username': current_user.email or current_user.username,
            'email': current_user.email,
            'role': current_user.role,
            'firebase_uid': current_user.firebase_uid,
            'firebase_info': firebase_user
        }
    })

@app.route('/api/firebase/status')
def firebase_status():
    """Check if Firebase authentication is enabled"""
    return jsonify({
        'enabled': FIREBASE_ENABLED,
        'authenticated': current_user.is_authenticated,
        'has_firebase': current_user.firebase_uid is not None if current_user.is_authenticated else False
    })

@app.route('/api/firebase/client-config')
def firebase_client_config():
    """
    Return Firebase client configuration for browser SDK initialization.
    Only returns public client-safe values (no private keys).
    The apiKey here is safe to expose - it only identifies the project.
    Firebase security is handled by Security Rules, not the API key.
    """
    if not FIREBASE_ENABLED:
        return jsonify({'error': 'Firebase not configured'}), 503
    
    try:
        from firebase_config import FIREBASE_CONFIG
        # Return only the client-safe config values
        return jsonify({
            'apiKey': FIREBASE_CONFIG.get('apiKey'),
            'authDomain': FIREBASE_CONFIG.get('authDomain'),
            'projectId': FIREBASE_CONFIG.get('projectId'),
            'storageBucket': FIREBASE_CONFIG.get('storageBucket'),
            'messagingSenderId': FIREBASE_CONFIG.get('messagingSenderId'),
            'appId': FIREBASE_CONFIG.get('appId')
        })
    except ImportError:
        return jsonify({'error': 'Firebase config not found'}), 503
    except Exception as e:
        logging.error(f"Error loading Firebase client config: {str(e)}")
        return jsonify({'error': 'Configuration error'}), 500

# Main routes
@app.route('/')
def serve_viewer():
    image_id = request.args.get('image')
    is_admin = current_user.is_authenticated and current_user.role == ROLE_ADMIN
    return render_template('viewer.html', 
                         image_id=image_id,
                         is_admin=is_admin,
                         current_user=current_user)

def remove_suffixes(sample_id):
    """Remove known suffixes from sample ID to get base name"""
    import re
    base_name = sample_id
    
    suffixes = ['_IR', '_HE', '_VIS']
    for suffix in suffixes:
        if base_name.upper().endswith(suffix):
            base_name = base_name[:-len(suffix)]
            break
    
    return base_name

@app.route('/database')
@admin_required
def tissue_images():
    tissue_images = Tissue_Images.query.order_by(Tissue_Images.unique_id)
    row_count = db.session.query(Tissue_Images).count()
    
    available_models = {}
    available_images_list = get_available_images_from_db()
    for img in available_images_list:
        available_models[img['name']] = available_models.get(img['name'], []) + [img['image_type']]
    
    grouped_samples = {}
    for tissue in tissue_images:
        base_name = remove_suffixes(tissue.sample_id)
        if base_name not in grouped_samples:
            grouped_samples[base_name] = []
        tissue_dict = {
            'unique_id': tissue.unique_id,
            'sample_id': tissue.sample_id,
            'QR': tissue.QR,
            'organ': tissue.organ,
            'procedure': tissue.procedure,
            'block': tissue.block,
            'preop_diagnosis': tissue.preop_diagnosis,
            'site': tissue.site,
            'reason_for_frozen': tissue.reason_for_frozen,
            'interpretation': tissue.interpretation,
            'tissue_type': tissue.tissue_type,
            'stain_type': tissue.stain_type,
            'tissue_preparation': tissue.tissue_preparation,
            'image_type': tissue.image_type,
            'data_type': tissue.data_type,
            'spectrum_type': tissue.spectrum_type,
            'directory': tissue.directory,
            'filename': tissue.filename,
            'bands': tissue.bands,
            'dimensions': tissue.dimensions,
            'pixel_size': tissue.pixel_size,
            'acquisition_time': str(tissue.acquisition_time) if tissue.acquisition_time else None,
            'has_IR': tissue.has_IR,
            'has_VIS': tissue.has_VIS,
            'created_by': tissue.created_by,
            'created_at': str(tissue.created_at) if tissue.created_at else None,
            'sync_path': tissue.sync_path
        }
        grouped_samples[base_name].append(tissue_dict)
    
    sorted_base_names = sorted(grouped_samples.keys())
    
    all_sample_ids = [tissue.sample_id for tissue in tissue_images]
    unique_samples = set(all_sample_ids)
    all_procedures = [tissue.procedure for tissue in tissue_images]
    unique_procedures = set(all_procedures)
    all_organs = [tissue.organ for tissue in tissue_images]
    unique_organs = set(all_organs)
    all_blocks = [tissue.block for tissue in tissue_images]
    unique_blocks = set(all_blocks)
    
    for summ in [unique_samples, unique_procedures, unique_organs, unique_blocks]:
        if 'NA' in summ: 
            summ.remove('NA')
    
    return render_template("tissue_images.html", 
                     images=tissue_images, 
                     row_count=row_count,
                     grouped_samples=grouped_samples,
                     sorted_base_names=sorted_base_names,
                     unique_samples=len(unique_samples),
                     procedures=len(unique_procedures),
                     organs=len(unique_organs),
                     blocks=len(unique_blocks),
                     available_models=available_models)

@app.route('/databasedetailed')
@admin_required
def tissue_images_detailed():
    tissue_images = Tissue_Images.query.order_by(Tissue_Images.unique_id)
    row_count = db.session.query(Tissue_Images).count()
    
    available_models = {}
    available_images_list = get_available_images_from_db()
    for img in available_images_list:
        available_models[img['name']] = available_models.get(img['name'], []) + [img['image_type']]
    
    all_sample_ids = [tissue.sample_id for tissue in tissue_images]
    unique_samples = set(all_sample_ids)
    all_procedures = [tissue.procedure for tissue in tissue_images]
    unique_procedures = set(all_procedures)
    all_organs = [tissue.organ for tissue in tissue_images]
    unique_organs = set(all_organs)
    all_blocks = [tissue.block for tissue in tissue_images]
    unique_blocks = set(all_blocks)
    
    for summ in [unique_samples, unique_procedures, unique_organs, unique_blocks]:
        if 'NA' in summ: 
            summ.remove('NA')
    
    return render_template("tissue_images_detailed.html", 
                     images=tissue_images, 
                     row_count=row_count,
                     unique_samples=len(unique_samples),
                     procedures=len(unique_procedures),
                     organs=len(unique_organs),
                     blocks=len(unique_blocks),
                     available_models=available_models)

@app.route("/addData")
@admin_required
def addData():
    return render_template("addData.html")

@app.route("/qr_page")
@admin_required
def qr_page():
    return render_template('qr_page.html')

# API routes for available images
@app.route('/api/available-images')
def get_available_images():
    """API endpoint to get available images from database"""
    available_images = get_available_images_from_db()
    return jsonify(available_images)

@app.route('/api/image-types')
def get_image_types():
    """API endpoint to get distinct image types from database"""
    image_types = db.session.query(AvailableImage.image_type).filter_by(is_active=True).distinct().all()
    return jsonify([it[0] for it in image_types])

class TaskResultsManager:
    def __init__(self, max_age_hours=24, cleanup_interval_minutes=30):
        self.task_results = {}
        self.max_age = timedelta(hours=max_age_hours)
        self.cleanup_interval = cleanup_interval_minutes * 60
        self._lock = threading.Lock()
        self._start_cleanup_thread()
    
    def _start_cleanup_thread(self):
        def cleanup_old_tasks():
            while True:
                time.sleep(self.cleanup_interval)
                self.cleanup_expired_tasks()
        
        cleanup_thread = threading.Thread(target=cleanup_old_tasks, daemon=True)
        cleanup_thread.start()
    
    def cleanup_expired_tasks(self):
        current_time = datetime.now()
        with self._lock:
            expired_tasks = []
            for task_id, task_data in self.task_results.items():
                task_time = task_data.get('completed_at') or task_data.get('started_at')
                if task_time and (current_time - task_time) > self.max_age:
                    expired_tasks.append(task_id)
            
            for task_id in expired_tasks:
                del self.task_results[task_id]
                print(f"Cleaned up expired task: {task_id}")
    
    def set_task(self, task_id, data):
        with self._lock:
            self.task_results[task_id] = data
    
    def get_task(self, task_id):
        with self._lock:
            return self.task_results.get(task_id)
    
    def update_task(self, task_id, updates):
        with self._lock:
            if task_id in self.task_results:
                self.task_results[task_id].update(updates)
    
    # New method to update just the stats
    def update_task_stats(self, task_id, success_count=None, error_count=None, message=None):
        with self._lock:
            if task_id in self.task_results:
                if 'stats' not in self.task_results[task_id]:
                    self.task_results[task_id]['stats'] = {}
                
                if success_count is not None:
                    self.task_results[task_id]['stats']['success_count'] = success_count
                if error_count is not None:
                    self.task_results[task_id]['stats']['error_count'] = error_count
                if message is not None:
                    self.task_results[task_id]['message'] = message

task_manager = TaskResultsManager(max_age_hours=24, cleanup_interval_minutes=30)

@app.route("/received-addData", methods=["POST", "GET"])
@admin_required
def received_add_data():
    if request.method == "POST":
        path = request.form.get("path")
        prep = request.form.get("prep")
        data_type = request.form.get("type")

        if not path or not prep or not data_type:
            error_statement = "All form fields required!"
            return render_template("addData.html", error_statement=error_statement,
                                   path=path, prep=prep, type=data_type)
        
        task_id = str(uuid.uuid4())
        
        # Initialize task with manager
        task_manager.set_task(task_id, {
            'status': 'STARTING',
            'message': 'Initializing...',
            'started_at': datetime.now()
        })
        
        thread = threading.Thread(
            target=process_directory_background,
            args=(task_id, path, prep, data_type,
                  current_user.id if current_user.is_authenticated else None,
                  (current_user.email or current_user.username) if current_user.is_authenticated else 'system')
        )
        thread.daemon = True
        thread.start()
        
        return render_template("received-addData.html", 
                               task_id=task_id,
                               path=path, prep=prep, data_type=data_type)
    
    else:
        result_task_id = request.args.get('result')
        if result_task_id:
            task_data = task_manager.get_task(result_task_id)
            if task_data and task_data['status'] == 'SUCCESS':
                processing_info = task_data['result']
                success = (processing_info.get('error_count', 0) == 0)
                return render_template("received-addData.html", 
                                       processing_info=processing_info,
                                       success=success)
        
        return redirect(url_for('addData'))

@app.route('/task-status/<task_id>')
@admin_required
def task_status(task_id):
    task_info = task_manager.get_task(task_id)
    
    if not task_info:
        return jsonify({'status': 'NOT_FOUND', 'error': 'Task not found'})
    
    if task_info['status'] == 'PROGRESS':
        response = {
            'status': 'PROGRESS',
            'message': task_info.get('message', 'Processing...'),
            'stats': task_info.get('stats', {})
        }
    elif task_info['status'] == 'SUCCESS':
        response = {'status': 'SUCCESS', 'message': 'Processing completed successfully!'}
    elif task_info['status'] == 'FAILURE':
        response = {'status': 'FAILURE', 'error': task_info.get('message', 'Unknown error occurred')}
    else:
        response = {'status': task_info['status'], 'message': task_info.get('message', '')}
    
    return jsonify(response)

def process_directory_background(task_id, path, prep, data_type, user_id, username):
    with app.app_context():
        try:
            task_manager.set_task(task_id, {
                'status': 'ERROR',
                'message': 'Add directory functionality is currently disabled. Please use the reinitialize_database script in misc/ instead.',
                'stats': {'success_count': 0, 'error_count': 1},
                'started_at': datetime.now()
            })
            
            success_count = 0
            error_count = 1
            errors_list = ['Add directory functionality disabled - use reinitialize_database.py']
            
            task_manager.set_task(task_id, {
                'status': 'SUCCESS',
                'message': 'Processing completed',
                'stats': {'success_count': success_count, 'error_count': error_count},
                'result': {
                    'path': path, 
                    'preparation': prep, 
                    'data_type': data_type,
                    'success_count': success_count, 
                    'error_count': error_count,
                    'errors_list': errors_list[:50]
                },
                'completed_at': datetime.now()
            })
            
        except Exception as e:
            task_manager.set_task(task_id, {
                'status': 'FAILURE',
                'message': f'Error: {str(e)}',
                'completed_at': datetime.now()
            })
@app.route("/received-numqrs", methods=["POST", "GET"])
@admin_required
def received_numqrs():
    if request.method == "GET" and request.args.get("encoded"):
        encoded = request.args.get("encoded")
        try:
            new_qrs = json.loads(base64.urlsafe_b64decode(encoded.encode()).decode())
        except Exception:
            new_qrs = []
            encoded = ""
        share_url = url_for('received_numqrs', encoded=encoded, _external=True)
        return render_template("received-numqrs.html", new_qrs=new_qrs, encoded=encoded, share_url=share_url)

    num_qrs = request.form.get("num_qrs")
    inst_name = request.form.get("inst_name")
    try: 
        num_qrs = int(num_qrs)
    except:
        error_statement = "Input must be a number!"
        return render_template("qr_page.html", error_statement=error_statement,
                               num_qrs=num_qrs, inst_name=inst_name)
    if not num_qrs or num_qrs == 0 or not inst_name or inst_name == 'institution name':
        error_statement = "All form fields required!"
        return render_template("qr_page.html", error_statement=error_statement,
                               num_qrs=num_qrs, inst_name=inst_name)
    if len(inst_name) > 2:
        error_statement = "Institution name cannot exceed two characters!"
        return render_template("qr_page.html", error_statement=error_statement,
                               num_qrs=num_qrs, inst_name=inst_name)
    qr_len = 4
    existing_samples_with_codes = Tissue_Images.query.filter(Tissue_Images.QR != 'NA').all()
    existing_codes = [sample.QR for sample in existing_samples_with_codes]
    new_codes = barcode_utils.generate_alphanum_codes(num_qrs, qr_len, inst_name, existing_codes)
    encoded = base64.urlsafe_b64encode(json.dumps(new_codes).encode()).decode()
    share_url = url_for('received_numqrs', encoded=encoded, _external=True)
    return render_template("received-numqrs.html", new_qrs=new_codes, encoded=encoded, share_url=share_url)

@app.route("/print-qr/<encoded>", methods=["GET", "POST"])
def print_qr(encoded):
    try:
        codes = json.loads(base64.urlsafe_b64decode(encoded.encode()).decode())
    except Exception as e:
        return "Invalid QR code data", 400

    if request.method == "POST":
        # Only add to DB after successful print (client POSTs after print)
        for code in codes:
            new_tissue_image = Tissue_Images(QR=code)
            db.session.add(new_tissue_image)
        db.session.commit()
        return jsonify({"success": True, "added": codes})

    # Render a page for printing (client JS will POST after print)
    return render_template("print_qr.html", codes=codes, encoded=encoded)

@app.route("/QRlink/<qr>")
def QRlink(qr):
    return render_template('QRlink.html', qr=qr)

@app.route("/update/<int:id>", methods=["POST", "GET"])
@admin_required
def update(id):
    image_to_update = Tissue_Images.query.get_or_404(id)
    if request.method == "POST":
        # Check if this is an AJAX partial update (single field)
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        
        # Capture old values for audit
        old_values = {
            'sample_id': image_to_update.sample_id,
            'organ': image_to_update.organ,
            'procedure': image_to_update.procedure,
            'block': image_to_update.block,
            'preop_diagnosis': image_to_update.preop_diagnosis,
            'site': image_to_update.site,
            'reason_for_frozen': image_to_update.reason_for_frozen,
            'interpretation': image_to_update.interpretation,
            'tissue_type': image_to_update.tissue_type,
            'stain_type': image_to_update.stain_type,
            'tissue_preparation': image_to_update.tissue_preparation,
            'image_type': image_to_update.image_type,
            'spectrum_type': image_to_update.spectrum_type,
            'data_type': image_to_update.data_type,
            'directory': image_to_update.directory,
            'filename': image_to_update.filename,
            'bands': image_to_update.bands,
            'dimensions': image_to_update.dimensions,
            'pixel_size': image_to_update.pixel_size,
            'acquisition_time': image_to_update.acquisition_time,
            'has_IR': image_to_update.has_IR,
            'has_VIS': image_to_update.has_VIS,
            'sync_path': image_to_update.sync_path,
            'QR': image_to_update.QR,
            'user_id': image_to_update.user_id,
            'created_by': image_to_update.created_by,
            'created_at': image_to_update.created_at
        }
        
        try:
            # For AJAX requests, only update the specific field that was sent
            if is_ajax:
                # Get the single field that was updated
                for field_name in request.form:
                    if hasattr(image_to_update, field_name):
                        setattr(image_to_update, field_name, request.form.get(field_name))
            else:
                # Full form update - update all values from form
                image_to_update.sample_id = request.form.get('sample_id')
                image_to_update.organ = request.form.get('organ')
                image_to_update.procedure = request.form.get('procedure')
                image_to_update.block = request.form.get('block')
                image_to_update.preop_diagnosis = request.form.get('preop_diagnosis')
                image_to_update.site = request.form.get('site')
                image_to_update.reason_for_frozen = request.form.get('reason_for_frozen')
                image_to_update.interpretation = request.form.get('interpretation')
                image_to_update.tissue_type = request.form.get('tissue_type')
                image_to_update.stain_type = request.form.get('stain_type')
                image_to_update.tissue_preparation = request.form.get('tissue_preparation')
                image_to_update.image_type = request.form.get('image_type')
                image_to_update.spectrum_type = request.form.get('spectrum_type')
                image_to_update.data_type = request.form.get('data_type')
                image_to_update.directory = request.form.get('directory')
                image_to_update.filename = request.form.get('filename')
                image_to_update.bands = request.form.get('bands')
                image_to_update.dimensions = request.form.get('dimensions')
                image_to_update.pixel_size = request.form.get('pixel_size')
                
                # Handle acquisition_time
                acq_time = request.form.get('acquisition_time')
                if acq_time:
                    try:
                        # Try to parse datetime in various formats
                        parsed_time = parse_acquisition_time(acq_time)
                        image_to_update.acquisition_time = parsed_time
                    except:
                        image_to_update.acquisition_time = None
                else:
                    image_to_update.acquisition_time = None
                
                image_to_update.has_IR = request.form.get('has_IR')
                image_to_update.has_VIS = request.form.get('has_VIS')
                
                # Handle sync_path as boolean
                sync_path_val = request.form.get('sync_path')
                if sync_path_val:
                    image_to_update.sync_path = sync_path_val.lower() in ('true', 't', 'yes', 'y', '1')
                
                # Handle empty QR value by setting default 'NA'
                qr_value = request.form.get('QR')
                if qr_value is not None:
                    image_to_update.QR = qr_value if qr_value else 'NA'
                
                # Handle user_id as integer
                user_id = request.form.get('user_id')
                if user_id is not None:
                    image_to_update.user_id = int(user_id) if user_id and user_id.isdigit() else None
                
                if request.form.get('created_by') is not None:
                    image_to_update.created_by = request.form.get('created_by')
                
                # Handle created_at
                created_at_val = request.form.get('created_at')
                if created_at_val:
                    try:
                        parsed_dt = parse_acquisition_time(created_at_val)
                        if parsed_dt:
                            image_to_update.created_at = parsed_dt
                    except:
                        pass  # Keep existing value if parsing fails
            
            # Capture new values for audit
            new_values = {
                'sample_id': image_to_update.sample_id,
                'organ': image_to_update.organ,
                'procedure': image_to_update.procedure,
                'block': image_to_update.block,
                'preop_diagnosis': image_to_update.preop_diagnosis,
                'site': image_to_update.site,
                'reason_for_frozen': image_to_update.reason_for_frozen,
                'interpretation': image_to_update.interpretation,
                'tissue_type': image_to_update.tissue_type,
                'stain_type': image_to_update.stain_type,
                'tissue_preparation': image_to_update.tissue_preparation,
                'image_type': image_to_update.image_type,
                'spectrum_type': image_to_update.spectrum_type,
                'data_type': image_to_update.data_type,
                'directory': image_to_update.directory,
                'filename': image_to_update.filename,
                'bands': image_to_update.bands,
                'dimensions': image_to_update.dimensions,
                'pixel_size': image_to_update.pixel_size,
                'acquisition_time': image_to_update.acquisition_time,
                'has_IR': image_to_update.has_IR,
                'has_VIS': image_to_update.has_VIS,
                'sync_path': image_to_update.sync_path,
                'QR': image_to_update.QR,
                'user_id': image_to_update.user_id,
                'created_by': image_to_update.created_by,
                'created_at': image_to_update.created_at
            }
            
            create_audit_log('tissue_images', id, 'UPDATE', old_values, new_values)
            db.session.commit()
            
            # Check if this is an AJAX request
            if is_ajax:
                return jsonify({'success': True})
            else:
                return redirect('/database')
            
        except Exception as e:
            db.session.rollback()
            logging.error(f"Error updating image: {str(e)}")
            
            # Check if this is an AJAX request
            if is_ajax:
                return jsonify({'success': False, 'error': str(e)}), 400
            else:
                return f"There was an error updating that image: {str(e)}"
    else:
        return render_template('update.html', image_to_update=image_to_update)

@app.route("/sync_me/<int:id>")
@admin_required
def sync_me(id):
    image_to_sync = Tissue_Images.query.get_or_404(id)
    image_to_sync.sync_path = os.path.exists(image_to_sync.directory)
    try:
        db.session.commit()
        return redirect('/database')
    except:
        return "There was an error syncing that image"

@app.route("/sync_all")
@admin_required
def sync_all():
    tissue_images = Tissue_Images.query.order_by(Tissue_Images.unique_id)
    for tissue_image in tissue_images:
        tissue_image.sync_path = os.path.exists(tissue_image.directory)
    try:
        db.session.commit()
        return redirect('/database')
    except:
        return "There was an error syncing the images"

def revert_tissue_image_update(audit):
    """Revert an update to previous values"""
    try:
        if not audit.old_values:
            return False
        
        # Find the record
        record = Tissue_Images.query.get(audit.record_id)
        if not record:
            return False
        
        old_data = json.loads(audit.old_values)
        
        # Restore old values with proper type conversion
        for field, value in old_data.items():
            if hasattr(record, field):
                # Convert datetime strings back to datetime objects
                if field in ['acquisition_time', 'created_at'] and value:
                    try:
                        if isinstance(value, str):
                            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
                            if value.tzinfo is not None:
                                value = value.astimezone(pytz.UTC).replace(tzinfo=None)
                    except (ValueError, TypeError):
                        value = None
                
                setattr(record, field, value)
        
        return True
        
    except Exception as e:
        logging.error(f"Error reverting update: {str(e)}")
        return False

def undo_tissue_image_creation(audit):
    """Delete a record that was created"""
    try:
        record = Tissue_Images.query.get(audit.record_id)
        if record:
            db.session.delete(record)
            return True
        return False
        
    except Exception as e:
        logging.error(f"Error undoing creation: {str(e)}")
        return False

def restore_deleted_tissue_image(audit):
    """Restore a deleted tissue image record"""
    try:
        if not audit.old_values:
            return False
        
        old_data = json.loads(audit.old_values)
        
        # Create new record with old values
        new_record = Tissue_Images(
            sample_id=old_data.get('sample_id', 'NA'),
            organ=old_data.get('organ', 'NA'),
            procedure=old_data.get('procedure', 'NA'),
            block=old_data.get('block', 'NA'),
            preop_diagnosis=old_data.get('preop_diagnosis', 'NA'),
            site=old_data.get('site', 'NA'),
            reason_for_frozen=old_data.get('reason_for_frozen', 'NA'),
            interpretation=old_data.get('interpretation', 'NA'),
            tissue_type=old_data.get('tissue_type', 'NA'),
            stain_type=old_data.get('stain_type', 'NA'),
            tissue_preparation=old_data.get('tissue_preparation', 'NA'),
            image_type=old_data.get('image_type', 'NA'),
            spectrum_type=old_data.get('spectrum_type', 'Multispectral'),
            data_type=old_data.get('data_type', 'RAW'),
            directory=old_data.get('directory', 'NA'),
            filename=old_data.get('filename', 'NA'),
            bands=old_data.get('bands', 'NA'),
            dimensions=old_data.get('dimensions', 'NA'),
            pixel_size=old_data.get('pixel_size', 'NA'),
            acquisition_time=old_data.get('acquisition_time', None),
            has_IR=old_data.get('has_IR', 'NA'),
            has_VIS=old_data.get('has_VIS', 'NA'),
            sync_path=old_data.get('sync_path', True),
            QR=old_data.get('QR', 'NA'),
            user_id=old_data.get('user_id'),
            created_by=old_data.get('created_by')
        )
        
        # Handle created_at field properly
        if old_data.get('created_at'):
            try:
                # Parse the ISO format datetime string back to datetime object
                parsed_dt = datetime.fromisoformat(old_data['created_at'].replace('Z', '+00:00'))
                # Convert to UTC for storage
                if parsed_dt.tzinfo is not None:
                    new_record.created_at = parsed_dt.astimezone(pytz.UTC).replace(tzinfo=None)
                else:
                    new_record.created_at = parsed_dt
            except (ValueError, TypeError):
                # If parsing fails, use current time in Central and convert to UTC
                new_record.created_at = central_to_utc(get_central_time())
        else:
            new_record.created_at = central_to_utc(get_central_time())
        
        # Try to restore with original ID if possible
        if audit.record_id:
            new_record.unique_id = audit.record_id
        
        db.session.add(new_record)
        return True
        
    except Exception as e:
        logging.error(f"Error restoring deleted record: {str(e)}")
        return False

@app.route('/undo/<int:audit_id>', methods=['POST'])
@admin_required
def undo_action(audit_id):
    try:
        # Get the audit log entry
        audit = AuditLog.query.get_or_404(audit_id)
        
        # Check if this action can be undone (within 24 hours)
        current_time = get_central_time()
        audit_time_central = audit.timestamp_central
        
        if current_time - audit_time_central > timedelta(hours=24):
            return jsonify({
                'success': False, 
                'error': 'Cannot undo actions older than 24 hours'
            }), 400
        
        # Check if this action has already been undone
        existing_undo = AuditLog.query.filter_by(
            table_name=audit.table_name,
            record_id=audit.record_id,
            action='UNDO',
            old_values=json.dumps({'undone_audit_id': audit_id})
        ).first()
        
        if existing_undo:
            return jsonify({
                'success': False, 
                'error': 'This action has already been undone'
            }), 400
        
        success = False
        error_message = None
        
        if audit.table_name == 'tissue_images':
            if audit.action == 'DELETE':
                # Restore deleted record
                success = restore_deleted_tissue_image(audit)
            elif audit.action == 'UPDATE':
                # Revert to old values
                success = revert_tissue_image_update(audit)
            elif audit.action == 'CREATE':
                # Delete the created record
                success = undo_tissue_image_creation(audit)
            else:
                error_message = f"Cannot undo action type: {audit.action}"
        else:
            error_message = f"Cannot undo actions for table: {audit.table_name}"
        
        if success:
            # Create undo audit log entry
            create_audit_log(
                table_name=audit.table_name,
                record_id=audit.record_id,
                action='UNDO',
                old_values={'undone_audit_id': audit_id},
                new_values={'original_action': audit.action}
            )
            db.session.commit()
            
            return jsonify({
                'success': True,
                'message': f'Successfully undid {audit.action.lower()} action'
            })
        else:
            db.session.rollback()
            return jsonify({
                'success': False,
                'error': error_message or f'Failed to undo {audit.action.lower()} action'
            }), 500
            
    except Exception as e:
        db.session.rollback()
        logging.error(f"Error undoing action {audit_id}: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'System error: {str(e)}'
        }), 500
    
@app.route("/delete/<int:id>", methods=['GET', 'POST'])
@admin_required
def delete(id):
    image_to_delete = Tissue_Images.query.get_or_404(id)
    
    # Capture ALL values for audit before deletion (including metadata fields)
    old_values = {
        'sample_id': image_to_delete.sample_id,
        'organ': image_to_delete.organ,
        'procedure': image_to_delete.procedure,
        'block': image_to_delete.block,
        'preop_diagnosis': image_to_delete.preop_diagnosis,
        'site': image_to_delete.site,
        'reason_for_frozen': image_to_delete.reason_for_frozen,
        'interpretation': image_to_delete.interpretation,
        'tissue_type': image_to_delete.tissue_type,
        'stain_type': image_to_delete.stain_type,
        'tissue_preparation': image_to_delete.tissue_preparation,
        'image_type': image_to_delete.image_type,
        'spectrum_type': image_to_delete.spectrum_type,
        'data_type': image_to_delete.data_type,
        'directory': image_to_delete.directory,
        'filename': image_to_delete.filename,
        'bands': image_to_delete.bands,
        'dimensions': image_to_delete.dimensions,
        'pixel_size': image_to_delete.pixel_size,
        'has_IR': image_to_delete.has_IR,
        'has_VIS': image_to_delete.has_VIS,
        'sync_path': image_to_delete.sync_path,
        'QR': image_to_delete.QR,
        'user_id': image_to_delete.user_id,
        'created_by': image_to_delete.created_by,
        'created_at': image_to_delete.created_at,  # Will be converted to ISO string in create_audit_log
        'data_type': image_to_delete.data_type
    }
    
    try:
        create_audit_log('tissue_images', id, 'DELETE', old_values, None)
        db.session.delete(image_to_delete)
        db.session.commit()
        if request.method == 'POST' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': True})
        return redirect('/database')
    except Exception as e:
        db.session.rollback()
        if request.method == 'POST' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': str(e)}), 500
        return "There was a problem deleting that image"

@app.route('/api/annotations/save', methods=['POST'])
@login_required
def save_user_annotations():
    """Save annotations for current user and image"""
    try:
        data = request.json
        image_id = data.get('image_id')
        image_type = data.get('image_type', 'IR')
        annotations = data.get('annotations')
        
        if not image_id or not annotations:
            return jsonify({'success': False, 'error': 'Missing image_id or annotations'}), 400
        
        # Check if annotation exists
        existing = Annotation.query.filter_by(
            user_id=current_user.id,
            image_id=image_id,
            image_type=image_type
        ).first()
        
        if existing:
            existing.annotation_data = json.dumps(annotations)
            existing.updated_at = central_to_utc(get_central_time())
            message = 'Annotations updated'
        else:
            new_annotation = Annotation(
                user_id=current_user.id,
                image_id=image_id,
                image_type=image_type,
                annotation_data=json.dumps(annotations)
            )
            db.session.add(new_annotation)
            message = 'Annotations saved'
        
        db.session.commit()
        return jsonify({'success': True, 'message': message})
    except Exception as e:
        logging.error(f"Error saving annotations: {str(e)}")
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/annotations/load/<image_id>/<image_type>', methods=['GET'])
@login_required
def load_user_annotations(image_id, image_type):
    """Load annotations for current user and image"""
    try:
        annotation = Annotation.query.filter_by(
            user_id=current_user.id,
            image_id=image_id,
            image_type=image_type
        ).first()
        
        if annotation:
            return jsonify({
                'success': True,
                'annotations': json.loads(annotation.annotation_data),
                'updated_at': annotation.updated_at_central.strftime('%Y-%m-%d %H:%M:%S')
            })
        return jsonify({'success': True, 'annotations': []})
    except Exception as e:
        logging.error(f"Error loading annotations: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/annotations/delete/<int:annotation_id>', methods=['DELETE'])
@login_required
def delete_user_annotation(annotation_id):
    """Delete a specific annotation"""
    try:
        annotation = Annotation.query.get_or_404(annotation_id)
        
        # Verify ownership
        if annotation.user_id != current_user.id:
            return jsonify({'success': False, 'error': 'Unauthorized'}), 403
        
        db.session.delete(annotation)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Annotation deleted'})
    except Exception as e:
        logging.error(f"Error deleting annotation: {str(e)}")
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/annotations')
@login_required
def view_annotations():
    """View all saved annotations for current user"""
    user_annotations = Annotation.query.filter_by(user_id=current_user.id)\
        .order_by(Annotation.updated_at.desc()).all()
    
    # Parse annotation data and add count
    for annotation in user_annotations:
        try:
            annotation.parsed_data = json.loads(annotation.annotation_data)
            annotation.count = len(annotation.parsed_data)
        except:
            annotation.parsed_data = []
            annotation.count = 0
    
    return render_template('annotations.html', annotations=user_annotations)

@app.route('/maintenance')
@admin_required
def maintenance():
    recent_audits = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(50).all()
    
    # Add undo eligibility info and user email
    current_time = get_central_time()
    for audit in recent_audits:
        audit_time_central = audit.timestamp_central
        audit.can_undo = (
            audit.action != 'UNDO' and 
            (current_time - audit_time_central) <= timedelta(hours=24) and
            audit.table_name == 'tissue_images'
        )
        
        # Check if already undone
        audit.is_undone = AuditLog.query.filter_by(
            table_name=audit.table_name,
            record_id=audit.record_id,
            action='UNDO',
            old_values=json.dumps({'undone_audit_id': audit.id})
        ).first() is not None
        
        # Get user email for display
        if audit.user_id:
            user = User.query.get(audit.user_id)
            audit.user_display = user.email or user.username if user else f'User {audit.user_id}'
        else:
            audit.user_display = 'System'
    
    return render_template('maintenance.html', audits=recent_audits)

@app.route('/user-control')
@admin_required
def user_control():
    """User control panel for managing users"""
    users = User.query.order_by(User.id.desc()).all()
    return render_template('user_control.html', users=users, ROLE_ADMIN=ROLE_ADMIN, ROLE_GUEST=ROLE_GUEST)

@app.route('/add-user', methods=['POST'])
@admin_required
def add_user():
    """Add a new user"""
    email = request.form.get('email', '').strip().lower()
    role = request.form.get('role', ROLE_GUEST)
    
    if not email:
        return jsonify({'error': 'Email is required'}), 400
    
    # Check if already exists
    existing = User.query.filter_by(email=email).first()
    if existing:
        return jsonify({'error': 'User with this email already exists'}), 400
    
    # Add new user
    new_user = User(
        username=email.split('@')[0],
        email=email,
        role=role
    )
    db.session.add(new_user)
    db.session.flush()
    
    # Log this action
    create_audit_log(
        table_name='user',
        record_id=new_user.id,
        action='CREATE',
        old_values=None,
        new_values={'email': email, 'role': role, 'added_by': current_user.email or current_user.username}
    )
    
    db.session.commit()
    return redirect(url_for('user_control'))

@app.route('/change-user-role/<int:user_id>', methods=['POST'])
@admin_required
def change_user_role(user_id):
    """Change role of a user"""
    user = User.query.get_or_404(user_id)
    new_role = request.form.get('role', ROLE_GUEST)
    
    # Prevent admin from demoting themselves
    if user.id == current_user.id and new_role != ROLE_ADMIN:
        return jsonify({'error': 'Cannot demote yourself'}), 400
    
    old_role = user.role
    user.role = new_role
    
    # Log this change
    create_audit_log(
        table_name='user',
        record_id=user_id,
        action='UPDATE',
        old_values={'email': user.email, 'role': old_role},
        new_values={'email': user.email, 'role': new_role}
    )
    
    db.session.commit()
    return redirect(url_for('user_control'))

@app.route('/remove-user/<int:user_id>', methods=['POST'])
@admin_required
def remove_user(user_id):
    """Remove a user"""
    user = User.query.get_or_404(user_id)
    
    # Prevent admin from deleting themselves
    if user.id == current_user.id:
        return jsonify({'error': 'Cannot delete yourself'}), 400
    
    # Log before deletion
    create_audit_log(
        table_name='user',
        record_id=user_id,
        action='DELETE',
        old_values={'email': user.email, 'role': user.role},
        new_values=None
    )
    
    db.session.delete(user)
    db.session.commit()
    
    return redirect(url_for('user_control'))

@app.route('/static/<path:path>')
def serve_static(path):
    return send_from_directory('static', path)

@app.route('/dzi/<subdir>/<image_id>.dzi')
def get_dzi(subdir, image_id):
    try:
        # Validate that subdirectory exists under FILES_DIRECTORY
        subdir_path = os.path.join(FILES_DIRECTORY, subdir)
        if not os.path.isdir(subdir_path):
            return jsonify({"error": "Invalid subdirectory"}), 400
            
        dzi_content = get_dzi_content(image_id, subdir)
        response = make_response(dzi_content, 200)
        response.headers.update({
            'Content-Type': 'application/xml',
            'Cache-Control': f'public, max-age={DZI_CACHE_TIMEOUT}',
            'X-Accel-Buffering': 'no'
        })
        return response
    except Exception as e:
        logging.error(f"Failed to serve .dzi for {image_id} in {subdir}: {str(e)}")
        return jsonify({"error": "Failed to serve .dzi", "details": str(e)}), 404

@app.route('/dzi/<subdir>/<image_id>_files/<int:level>/<int:col>_<int:row>.<format>')
def get_tile(subdir, image_id, level, col, row, format):
    try:
        # Validate that subdirectory exists under FILES_DIRECTORY
        subdir_path = os.path.join(FILES_DIRECTORY, subdir)
        if not os.path.isdir(subdir_path):
            return jsonify({"error": "Invalid subdirectory"}), 400
            
        with get_szi_zip(image_id, subdir) as z:
            tile_path = f"{image_id}_files/{level}/{col}_{row}.{format}"
            if tile_path not in z.namelist():
                raise FileNotFoundError(f"Tile {tile_path} not found in archive.")
            response = make_response(z.read(tile_path))
            response.headers.update({
                'Content-Type': f'image/{format}',
                'Cache-Control': f'public, max-age={CACHE_TIMEOUT}'
            })
            return response
    except Exception as e:
        logging.error(f"Failed to serve tile {image_id} {level}/{col}_{row} in {subdir}: {str(e)}")
        return jsonify({"error": "Failed to fetch tile", "details": str(e)}), 404

@app.route('/thumbnail/<subdir>/<image_id>')
def get_thumbnail(subdir, image_id):
    try:
        # Validate that subdirectory exists under FILES_DIRECTORY
        subdir_path = os.path.join(FILES_DIRECTORY, subdir)
        if not os.path.isdir(subdir_path):
            return jsonify({"error": "Invalid subdirectory"}), 400
            
        thumbnail_path = os.path.join('thumbnail', subdir)
        return send_from_directory(thumbnail_path, f"{image_id}.jpg", 
                                 max_age=CACHE_TIMEOUT,
                                 mimetype='image/jpeg')
    except Exception as e:
        logging.error(f"Failed to serve thumbnail for {image_id} in {subdir}: {str(e)}")
        return jsonify({"error": "Failed to fetch thumbnail", "details": str(e)}), 404

@app.template_filter('central_time')
def central_time_filter(dt):
    """Template filter to display datetime in Central Time"""
    if dt is None:
        return "N/A"
    
    # If dt is naive, assume it's UTC
    if dt.tzinfo is None:
        dt = pytz.UTC.localize(dt)
    
    # Convert to Central Time
    central_dt = dt.astimezone(CENTRAL_TZ)
    return central_dt.strftime('%Y-%m-%d %I:%M:%S %p %Z')

if __name__ == '__main__':
    app.config['PROPAGATE_EXCEPTIONS'] = True
    app.run(debug=True)