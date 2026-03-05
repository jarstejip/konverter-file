# api/index.py — Entry point untuk Vercel Serverless
# Vercel akan import 'app' dari sini sebagai WSGI handler
import sys
import os

# Tambahkan root project ke path agar bisa import app.py
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app

# Vercel membutuhkan nama variabel 'app' di module ini
# Ini adalah WSGI handler yang akan digunakan Vercel
