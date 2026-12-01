#!/usr/bin/env python3

import os
from app import app

if __name__ == "__main__":
    # Debug mode reloads on code changes and shows an interactive debugger on errors.
    # Only turn it on locally: FLASK_DEBUG=1 python runApp.py
    app.run(host='127.0.0.1', port=5000, debug=os.environ.get('FLASK_DEBUG') == '1')
