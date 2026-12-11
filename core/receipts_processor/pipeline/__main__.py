import logging
import os

from google import genai

from db_connection.vault_loader import get_secrets_for_project
from receipts_processor.config import GEMINI_SECRET_PROJECT
from receipts_processor.pipeline.runner import run_receipts_pipeline

logging.basicConfig(level=logging.INFO, force=True)
secrets = get_secrets_for_project(GEMINI_SECRET_PROJECT)
api_key = (
    secrets.get("GEMINI_API_KEY")
    or secrets.get("GOOGLE_API_KEY")
    or os.getenv("GEMINI_API_KEY")
    or os.getenv("GOOGLE_API_KEY")
)
if not api_key:
    raise RuntimeError(f"GEMINI_API_KEY не найден в Vault ({GEMINI_SECRET_PROJECT}) или окружении.")

run_receipts_pipeline(client=genai.Client(api_key=api_key))
