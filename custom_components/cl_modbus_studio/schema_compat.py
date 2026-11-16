"""Use the validation library shipped with the installed Home Assistant."""
try:
    import probatio as vol
except ImportError:
    import voluptuous as vol  # Older HA versions; no package is installed here.

__all__ = ["vol"]
