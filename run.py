"""
run.py — Application entry point (development only).
For production, use gunicorn:
    gunicorn -w 2 -b 0.0.0.0:5000 "run:app"
"""
import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    # debug MUST be False in production
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    if debug:
        import warnings
        warnings.warn("Running in DEBUG mode — never use this in production!", stacklevel=2)
    app.run(host="127.0.0.1", port=5000, debug=debug)
