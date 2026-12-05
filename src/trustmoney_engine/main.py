from trustmoney_engine.api.app import create_app
from trustmoney_engine.config import get_settings

settings = get_settings()
app = create_app(settings.database_path, settings.engine_worker_token)
