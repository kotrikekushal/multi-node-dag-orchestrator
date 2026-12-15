
from orchestrator.core.config import get_settings


def test_get_settings():
    settings = get_settings()

    assert settings.app_name == "Multi-Node DAG Orchestrator"
    assert settings.environment == "development"
    assert settings.log_level == "INFO"
    assert settings.kafka_bootstrap_servers == "localhost:9092"
    assert settings.database_url.get_secret_value() != ""
