from trustmoney_engine.api.app import create_app
from trustmoney_engine.config import get_settings

settings = get_settings()
app = create_app(
    settings.database_path,
    settings.engine_worker_token,
    price_feed_url=settings.price_feed_ws_url,
    price_staleness_seconds=settings.price_staleness_seconds,
    price_startup_timeout_seconds=settings.price_startup_timeout_seconds,
)
