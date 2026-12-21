"""Compatibility entry point: cd backend; python -m uvicorn main:app."""
if __package__:
    from .app.main import app
else:
    from app.main import app

__all__ = ["app"]
