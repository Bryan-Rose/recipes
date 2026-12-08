# Loaded before tests/conftest.py imports the app: tests ignore backend/.env, where a developer's
# settings (RECIPES_ALLOWED_HOSTS, login-free mode, an API key) would change what the app does.
from app.config import Settings

Settings.model_config["env_file"] = None
