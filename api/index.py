"""Vercel serverless entry point for the Tutova FastAPI application."""

from app.main import app

# Vercel's Python runtime detects the ASGI application exported as `app`.
