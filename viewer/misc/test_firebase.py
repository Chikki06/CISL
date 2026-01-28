"""
Test script for Firebase authentication integration
Tests both Firebase auth functions and API endpoints
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_firebase_module():
    """Test Firebase authentication module"""
    print("\n" + "=" * 60)
    print("Testing Firebase Authentication Module")
    print("=" * 60)
    
    try:
        import firebase_auth
        print("✓ firebase_auth module imported successfully")
        
        # Test initialization
        firebase_enabled = firebase_auth.init_firebase()
        
        if firebase_enabled:
            print("✓ Firebase initialized successfully")
            print("  - Firebase Admin SDK: initialized")
            print("  - Pyrebase client: initialized")
            return True
        else:
            print("⚠ Firebase not configured")
            print("  This is expected if firebase_config.py doesn't exist")
            print("  Copy firebase_config.py.example and configure it to enable Firebase")
            return False
            
    except ImportError as e:
        print(f"✗ Failed to import firebase_auth: {e}")
        return False
    except Exception as e:
        print(f"✗ Error initializing Firebase: {e}")
        return False

def test_app_integration():
    """Test Firebase integration in Flask app"""
    print("\n" + "=" * 60)
    print("Testing Flask App Integration")
    print("=" * 60)
    
    try:
        from app import app, FIREBASE_ENABLED
        print("✓ Flask app imported successfully")
        print(f"  Firebase enabled: {FIREBASE_ENABLED}")
        
        # Test app context
        with app.app_context():
            from app import User, db
            
            # Check if database has Firebase columns
            inspector = db.inspect(db.engine)
            columns = [col['name'] for col in inspector.get_columns('user')]
            
            required_columns = ['firebase_uid', 'email']
            missing_columns = [col for col in required_columns if col not in columns]
            
            if missing_columns:
                print(f"⚠ Missing database columns: {', '.join(missing_columns)}")
                print("  Run: python migrate_firebase.py")
                return False
            else:
                print("✓ Database schema is up to date")
                print(f"  Columns: {', '.join(required_columns)}")
                
        return True
        
    except Exception as e:
        print(f"✗ Error testing app integration: {e}")
        return False

def test_api_endpoints():
    """Test Firebase API endpoints"""
    print("\n" + "=" * 60)
    print("Testing API Endpoints")
    print("=" * 60)
    
    try:
        from app import app
        
        test_client = app.test_client()
        
        # Test Firebase status endpoint
        response = test_client.get('/api/firebase/status')
        
        if response.status_code == 200:
            data = response.get_json()
            print("✓ /api/firebase/status endpoint works")
            print(f"  Enabled: {data.get('enabled')}")
            print(f"  Authenticated: {data.get('authenticated')}")
        else:
            print(f"✗ Status endpoint failed: {response.status_code}")
            return False
        
        # Test Firebase login page
        response = test_client.get('/firebase-login')
        
        if response.status_code == 200:
            print("✓ /firebase-login page accessible")
        else:
            print(f"✗ Firebase login page failed: {response.status_code}")
            return False
        
        # Test verify token endpoint (should fail without token)
        response = test_client.post('/api/firebase/verify-token',
                                   json={})
        
        if response.status_code in [400, 503]:
            print("✓ /api/firebase/verify-token endpoint responds correctly")
        else:
            print(f"⚠ Unexpected response from verify-token: {response.status_code}")
        
        return True
        
    except Exception as e:
        print(f"✗ Error testing API endpoints: {e}")
        return False

def check_dependencies():
    """Check if required packages are installed"""
    print("\n" + "=" * 60)
    print("Checking Dependencies")
    print("=" * 60)
    
    required_packages = [
        ('firebase_admin', 'firebase-admin'),
        ('pyrebase', 'pyrebase4')
    ]
    
    all_installed = True
    
    for module_name, package_name in required_packages:
        try:
            __import__(module_name)
            print(f"✓ {package_name} is installed")
        except ImportError:
            print(f"✗ {package_name} is NOT installed")
            print(f"  Install with: pip install {package_name}")
            all_installed = False
    
    return all_installed

def check_files():
    """Check if required files exist"""
    print("\n" + "=" * 60)
    print("Checking Required Files")
    print("=" * 60)
    
    files_status = {
        'firebase_auth.py': os.path.exists('firebase_auth.py'),
        'firebase_config.py.example': os.path.exists('firebase_config.py.example'),
        'firebase_config.py': os.path.exists('firebase_config.py'),
        'static/html/firebase_login.html': os.path.exists('static/html/firebase_login.html'),
        'FIREBASE_SETUP.md': os.path.exists('FIREBASE_SETUP.md'),
        'FIREBASE_README.md': os.path.exists('FIREBASE_README.md')
    }
    
    for filename, exists in files_status.items():
        if exists:
            print(f"✓ {filename}")
        else:
            if filename == 'firebase_config.py':
                print(f"⚠ {filename} (copy from .example file)")
            else:
                print(f"✗ {filename} MISSING")
    
    return all([v for k, v in files_status.items() if k != 'firebase_config.py'])

def main():
    """Run all tests"""
    print("\n" + "=" * 60)
    print("Firebase Authentication Integration Test")
    print("=" * 60)
    
    results = {
        'Dependencies': check_dependencies(),
        'Files': check_files(),
        'Firebase Module': test_firebase_module(),
        'App Integration': test_app_integration(),
        'API Endpoints': test_api_endpoints()
    }
    
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    
    for test_name, result in results.items():
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status:8} {test_name}")
    
    all_passed = all(results.values())
    
    print("\n" + "=" * 60)
    if all_passed:
        print("✓ All tests passed!")
        print("\nFirebase authentication is ready to use.")
        print("\nNext steps:")
        print("  1. Configure firebase_config.py with your credentials")
        print("  2. Update static/html/firebase_login.html with your config")
        print("  3. Access /firebase-login to test authentication")
    else:
        print("⚠ Some tests failed")
        print("\nPlease address the issues above before using Firebase authentication.")
    print("=" * 60)
    
    return 0 if all_passed else 1

if __name__ == '__main__':
    sys.exit(main())
