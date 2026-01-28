# Security Guide

This document outlines security features, configuration requirements, and best practices for deploying this application securely.

---

## Table of Contents

1. [Sensitive Files](#sensitive-files)
2. [Environment Configuration](#environment-configuration)
3. [Flask Security](#flask-security)
4. [Firebase Authentication](#firebase-authentication)
5. [Database Security](#database-security)
6. [Network Security](#network-security)
7. [Production Checklist](#production-checklist)

---

## Sensitive Files

### Files That Must NEVER Be Committed

These files contain secrets and are listed in `.gitignore`:

| File | Contains | Location |
|------|----------|----------|
| `firebase_config.py` | Firebase API keys & service account credentials | `viewer/` |
| `privatekey.json` | Firebase Admin SDK private key | `viewer/` |
| `*.db` | SQLite databases with user data | `viewer/instance/` |
| `.env` | Environment variables | Project root |

### Safe Template Files

These `.example` files ARE safe to commit and serve as configuration templates:

- `viewer/firebase_config.py.example`
- `viewer/misc/firebase_config.py.example`

---

## Environment Configuration

### Required Environment Variables

Set these in production (via systemd, Docker, or shell):

```bash
# Flask secret key for session signing (CRITICAL)
# Generate with: python -c "import secrets; print(secrets.token_hex(32))"
export FLASK_SECRET_KEY="your-64-character-hex-string-here"
```

### Optional Environment Variables

```bash
# Database URI (defaults to SQLite)
export DATABASE_URL="sqlite:///instance/tissue_images.db"

# Debug mode (NEVER enable in production)
export FLASK_DEBUG="false"
```

---

## Flask Security

### SECRET_KEY

The `SECRET_KEY` is critical for:

- **Session cookie signing** - Prevents session forgery
- **CSRF token generation** - Protects against cross-site request forgery
- **Flash message signing** - Ensures message integrity

**If compromised**: Attackers can forge admin sessions and gain full system access.

**Configuration** (in `app.py`):
```python
# Development (insecure, for local testing only)
app.config['SECRET_KEY'] = 'dev-only-insecure-key-change-in-production'

# Production (secure)
app.config['SECRET_KEY'] = os.environ.get('FLASK_SECRET_KEY')
```

### Session Configuration

Current secure settings in `app.py`:

```python
app.config['SESSION_COOKIE_SECURE'] = True      # HTTPS only
app.config['SESSION_COOKIE_HTTPONLY'] = True    # No JavaScript access
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'   # CSRF protection
app.config['PERMANENT_SESSION_LIFETIME'] = 3600 # 1 hour timeout
```

**Note**: `SESSION_COOKIE_SECURE = True` requires HTTPS. For local HTTP development, temporarily set to `False`.

---

## Firebase Authentication

### Architecture

Firebase authentication uses a two-part configuration:

1. **Admin SDK** (`FIREBASE_ADMIN_CONFIG`) - Server-side token verification
   - Contains private key - NEVER expose
   - Used only on backend

2. **Client SDK** (`FIREBASE_CONFIG`) - Browser authentication
   - Contains public API key - Safe to expose (but we serve it dynamically)
   - Security enforced by Firebase Security Rules, not the API key

### Configuration Setup

1. Copy template to create config file:
   ```bash
   cp viewer/firebase_config.py.example viewer/firebase_config.py
   ```

2. Fill in credentials from Firebase Console:
   - **Admin SDK**: Project Settings → Service Accounts → Generate New Private Key
   - **Client SDK**: Project Settings → General → Your Apps → Web App

### Client Config Endpoint

The `/api/firebase/client-config` endpoint serves Firebase client configuration dynamically, avoiding hardcoded credentials in HTML/JavaScript files.

---

## Database Security

### SQLite (Default)

- Database stored in `viewer/instance/tissue_images.db`
- Directory is gitignored
- Set appropriate file permissions:
  ```bash
  chmod 600 viewer/instance/tissue_images.db
  ```

### User Roles

| Role | Access Level |
|------|--------------|
| `guest` | View images only |
| `admin` | Full database access, user management |

### Audit Logging

All database modifications are logged in the `AuditLog` table:
- CREATE, UPDATE, DELETE operations
- User ID and timestamp
- Old and new values (for rollback capability)

---

## Network Security

### Nginx Configuration

Recommended settings (see `Server.md`):

```nginx
# Force HTTPS
server {
    listen 80;
    return 301 https://$host$request_uri;
}

# SSL Configuration
ssl_certificate /etc/letsencrypt/live/domain/fullchain.pem;
ssl_certificate_key /etc/letsencrypt/live/domain/privkey.pem;
ssl_protocols TLSv1.2 TLSv1.3;
ssl_prefer_server_ciphers on;
```

### Firewall (UFW)

```bash
sudo ufw enable
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 'Nginx Full'  # HTTP/HTTPS
sudo ufw deny 5000       # Block direct Flask access
```

### Socket Security

The application uses Unix sockets for Gunicorn ↔ Nginx communication:

```bash
# Set socket permissions
chmod 660 /home/labuser/SocketInference/viewer/viewer.sock
```

---

## Production Checklist

### Before Deployment

- [ ] Generate and set `FLASK_SECRET_KEY` environment variable
- [ ] Create `firebase_config.py` from template with real credentials
- [ ] Ensure `.gitignore` includes all sensitive files
- [ ] Set `SESSION_COOKIE_SECURE = True` (requires HTTPS)
- [ ] Configure SSL certificates (Let's Encrypt recommended)
- [ ] Set up firewall rules

### After Deployment

- [ ] Verify HTTPS is enforced (HTTP redirects to HTTPS)
- [ ] Test login flow works correctly
- [ ] Check that `/api/firebase/client-config` returns config (not error)
- [ ] Verify database permissions are restrictive
- [ ] Review Nginx access logs for anomalies

### Periodic Maintenance

- [ ] Rotate `FLASK_SECRET_KEY` annually (invalidates all sessions)
- [ ] Renew SSL certificates (auto-renew with Certbot)
- [ ] Review and remove inactive admin users
- [ ] Check audit logs for suspicious activity
- [ ] Update dependencies for security patches

---

## Reporting Security Issues

If you discover a security vulnerability, please report it privately rather than opening a public issue. Contact the repository maintainers directly.

---

## Additional Resources

- [Flask Security Best Practices](https://flask.palletsprojects.com/en/latest/security/)
- [Firebase Security Rules](https://firebase.google.com/docs/rules)
- [OWASP Web Security Testing Guide](https://owasp.org/www-project-web-security-testing-guide/)
