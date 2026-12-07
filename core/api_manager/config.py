import json
import logging
from pathlib import Path
from rich.traceback import install

GLOBAL_RPM_LIMIT = None
GLOBAL_RPD_LIMIT = None
GLOBAL_TPM_LIMIT = None
DEFAULT_MAX_PROMPT_WEIGHT = None
DEFAULT_MAX_RETRIES = None
PACING_DELAY = None

ALLOWED_MODELS = []
MODEL_LIMITS = {}
TARGET_PROFILES = {}

BASE_DIR = Path(__file__).resolve().parent.parent


def reload_config():
    """Чтение лимитов из settings.txt без перезапуска приложения."""
    global GLOBAL_RPM_LIMIT, GLOBAL_RPD_LIMIT, GLOBAL_TPM_LIMIT, PACING_DELAY, \
           DEFAULT_MAX_PROMPT_WEIGHT, DEFAULT_MAX_RETRIES

    settings_path = BASE_DIR / "api_manager" / "settings.txt"
    if not settings_path.exists():
        logging.warning(f"Файл настроек {settings_path} не найден. Используются дефолтные значения.")
        return

    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            for line in f:
                if "=" in line:
                    key, val = line.strip().split("=", 1)
                    if key == "GLOBAL_RPM_LIMIT":
                        GLOBAL_RPM_LIMIT = int(val)
                    elif key == "GLOBAL_RPD_LIMIT":
                        GLOBAL_RPD_LIMIT = int(val)
                    elif key == "GLOBAL_TPM_LIMIT":
                        GLOBAL_TPM_LIMIT = int(val)
                    elif key == "PACING_DELAY":
                        PACING_DELAY = int(val)
                    elif key == "DEFAULT_MAX_PROMPT_WEIGHT":
                        DEFAULT_MAX_PROMPT_WEIGHT = int(val)
                    elif key == "DEFAULT_MAX_RETRIES":
                        DEFAULT_MAX_RETRIES = int(val)
        logging.info("Настройки успешно обновлены из settings.txt")
    except Exception as e:
        logging.error(f"Ошибка при обновлении конфигурации: {e}")


def setup_error_handling():
    """Настраивает лаконичное и красивое отображение ошибок."""
    install(
        show_locals=False,
        width=100,
        extra_lines=0,
        theme="monokai",
        word_wrap=True,
        locals_max_string=60,
        locals_max_length=3,
        suppress=[
            "click",
            "requests",
            "psycopg",
            "psycopg2",
        ],
        locals_hide_sunder=["DB_PASS", "password", "secret"],
    )


setup_error_handling()


def load_models_config():
    """Загрузка конфигурации моделей и профилей задач из models_config.json."""
    config_path = BASE_DIR / "api_manager" / "models_config.json"
    try:
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return (
                    data.get("ALLOWED_MODELS", []),
                    data.get("MODEL_LIMITS", {}),
                    data.get("TARGET_PROFILES", {}),
                )
    except Exception as e:
        logging.error(f"Ошибка загрузки моделей: {e}")
    return [], {}, {}


ALLOWED_MODELS, MODEL_LIMITS, TARGET_PROFILES = load_models_config()


def reload_models_config():
    global ALLOWED_MODELS, MODEL_LIMITS, TARGET_PROFILES
    ALLOWED_MODELS, MODEL_LIMITS, TARGET_PROFILES = load_models_config()


reload_config()
