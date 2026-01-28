"""
Firebase Authentication Module
Handles Firebase authentication integration for the viewer application
"""

import firebase_admin
from firebase_admin import credentials, auth
import pyrebase
import logging
from functools import wraps
from flask import request, jsonify, session

# Initialize Firebase Admin SDK
firebase_admin_initialized = False
firebase_client = None

def init_firebase():
    """Initialize Firebase Admin SDK and Pyrebase"""
    global firebase_admin_initialized, firebase_client
    
    try:
        # Import Firebase configuration
        try:
            from firebase_config import FIREBASE_ADMIN_CONFIG, FIREBASE_CONFIG
        except ImportError:
            logging.warning("firebase_config.py not found. Firebase authentication disabled.")
            logging.warning("Copy firebase_config.py.example to firebase_config.py and configure it.")
            return False
        
        # Initialize Firebase Admin SDK (for server-side verification)
        if not firebase_admin_initialized:
            try:
                cred = credentials.Certificate(FIREBASE_ADMIN_CONFIG)
                firebase_admin.initialize_app(cred)
                firebase_admin_initialized = True
                logging.info("Firebase Admin SDK initialized successfully")
            except Exception as e:
                logging.error(f"Failed to initialize Firebase Admin SDK: {str(e)}")
                return False
        
        # Initialize Pyrebase (for client-side authentication)
        try:
            firebase_client = pyrebase.initialize_app(FIREBASE_CONFIG)
            logging.info("Pyrebase initialized successfully")
        except Exception as e:
            logging.error(f"Failed to initialize Pyrebase: {str(e)}")
            return False
        
        return True
    
    except Exception as e:
        logging.error(f"Error initializing Firebase: {str(e)}")
        return False

def get_firebase_auth():
    """Get Pyrebase auth instance"""
    if firebase_client:
        return firebase_client.auth()
    return None

def verify_firebase_token(id_token):
    """
    Verify Firebase ID token
    
    Args:
        id_token: Firebase ID token from client
        
    Returns:
        dict: Decoded token with user information, or None if invalid
    """
    if not firebase_admin_initialized:
        logging.error("Firebase Admin SDK not initialized")
        return None
    
    try:
        decoded_token = auth.verify_id_token(id_token)
        return decoded_token
    except auth.InvalidIdTokenError:
        logging.error("Invalid Firebase ID token")
        return None
    except auth.ExpiredIdTokenError:
        logging.error("Expired Firebase ID token")
        return None
    except Exception as e:
        logging.error(f"Error verifying Firebase token: {str(e)}")
        return None

def create_firebase_user(email, password, display_name=None):
    """
    Create a new Firebase user
    
    Args:
        email: User email
        password: User password
        display_name: Optional display name
        
    Returns:
        User record or None if failed
    """
    if not firebase_admin_initialized:
        logging.error("Firebase Admin SDK not initialized")
        return None
    
    try:
        user = auth.create_user(
            email=email,
            password=password,
            display_name=display_name
        )
        logging.info(f"Successfully created Firebase user: {user.uid}")
        return user
    except Exception as e:
        logging.error(f"Error creating Firebase user: {str(e)}")
        return None

def update_firebase_user(uid, email=None, password=None, display_name=None):
    """
    Update Firebase user information
    
    Args:
        uid: User ID
        email: New email (optional)
        password: New password (optional)
        display_name: New display name (optional)
        
    Returns:
        Updated user record or None if failed
    """
    if not firebase_admin_initialized:
        logging.error("Firebase Admin SDK not initialized")
        return None
    
    try:
        updates = {}
        if email:
            updates['email'] = email
        if password:
            updates['password'] = password
        if display_name:
            updates['display_name'] = display_name
        
        user = auth.update_user(uid, **updates)
        logging.info(f"Successfully updated Firebase user: {uid}")
        return user
    except Exception as e:
        logging.error(f"Error updating Firebase user: {str(e)}")
        return None

def delete_firebase_user(uid):
    """
    Delete a Firebase user
    
    Args:
        uid: User ID
        
    Returns:
        True if successful, False otherwise
    """
    if not firebase_admin_initialized:
        logging.error("Firebase Admin SDK not initialized")
        return False
    
    try:
        auth.delete_user(uid)
        logging.info(f"Successfully deleted Firebase user: {uid}")
        return True
    except Exception as e:
        logging.error(f"Error deleting Firebase user: {str(e)}")
        return False

def get_firebase_user_by_email(email):
    """
    Get Firebase user by email
    
    Args:
        email: User email
        
    Returns:
        User record or None if not found
    """
    if not firebase_admin_initialized:
        logging.error("Firebase Admin SDK not initialized")
        return None
    
    try:
        user = auth.get_user_by_email(email)
        return user
    except auth.UserNotFoundError:
        logging.warning(f"Firebase user not found: {email}")
        return None
    except Exception as e:
        logging.error(f"Error getting Firebase user: {str(e)}")
        return None

def firebase_required(f):
    """
    Decorator to require Firebase authentication for a route
    
    Usage:
        @app.route('/protected')
        @firebase_required
        def protected_route():
            # Access user info from session
            user_info = session.get('firebase_user')
            return jsonify(user_info)
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Check for Firebase token in Authorization header
        auth_header = request.headers.get('Authorization', '')
        
        if not auth_header.startswith('Bearer '):
            return jsonify({'error': 'Missing or invalid authorization header'}), 401
        
        id_token = auth_header.split('Bearer ')[1]
        
        # Verify the token
        decoded_token = verify_firebase_token(id_token)
        
        if not decoded_token:
            return jsonify({'error': 'Invalid or expired token'}), 401
        
        # Store user info in session
        session['firebase_user'] = {
            'uid': decoded_token.get('uid'),
            'email': decoded_token.get('email'),
            'name': decoded_token.get('name'),
            'picture': decoded_token.get('picture')
        }
        
        return f(*args, **kwargs)
    
    return decorated_function

# Optional: Custom claims for role-based access control
def set_custom_user_claims(uid, claims):
    """
    Set custom claims for a user (e.g., admin role)
    
    Args:
        uid: User ID
        claims: Dictionary of custom claims
        
    Returns:
        True if successful, False otherwise
    """
    if not firebase_admin_initialized:
        logging.error("Firebase Admin SDK not initialized")
        return False
    
    try:
        auth.set_custom_user_claims(uid, claims)
        logging.info(f"Successfully set custom claims for user: {uid}")
        return True
    except Exception as e:
        logging.error(f"Error setting custom claims: {str(e)}")
        return False
