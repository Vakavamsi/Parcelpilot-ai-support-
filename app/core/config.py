"""Centralized configuration for the ParcelPilot AI Support Agent."""

import os
from datetime import datetime, timezone, timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ── Paths ───────────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data"
EXCEL_PATH = DATA_DIR / "ParcelPilot_Assessment_Data.xlsx"

# ── Reference time ──────────────────────────────────────────────────────────────
# From the workbook README: "2026-08-16 11:00 Asia/Kolkata"
# Asia/Kolkata is UTC+05:30
IST = timezone(timedelta(hours=5, minutes=30))
REFERENCE_TIME = datetime(2026, 8, 16, 11, 0, 0, tzinfo=IST)

# ── Currency ────────────────────────────────────────────────────────────────────
CURRENCY = "INR"

# ── Business hours ──────────────────────────────────────────────────────────────
# Business hours: 9:00–18:00 IST, Monday–Friday (assumed; not specified in docs)
BUSINESS_HOUR_START = 9
BUSINESS_HOUR_END = 18
BUSINESS_DAYS = [0, 1, 2, 3, 4]  # Monday=0 through Friday=4


def _get_config_value(key: str, default: str = "") -> str:
    """Retrieve configuration from os.environ or streamlit.secrets."""
    val = os.getenv(key)
    if val:
        return val
    try:
        import streamlit as st
        if hasattr(st, "secrets") and key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return default


# ── LLM configuration ──────────────────────────────────────────────────────────
LLM_PROVIDER = _get_config_value("LLM_PROVIDER", "groq").lower()

GROQ_API_KEY = _get_config_value("GROQ_API_KEY", "")
GROQ_MODEL = _get_config_value("GROQ_MODEL", "openai/gpt-oss-120b")

GOOGLE_API_KEY = _get_config_value("GOOGLE_API_KEY", "")
GOOGLE_MODEL = _get_config_value("GOOGLE_MODEL", "gemini-2.0-flash")

OPENAI_API_KEY = _get_config_value("OPENAI_API_KEY", "")
OPENAI_MODEL = _get_config_value("OPENAI_MODEL", "gpt-4o")

# ── Logging ─────────────────────────────────────────────────────────────────────
LOG_LEVEL = _get_config_value("LOG_LEVEL", "INFO")


def get_reference_time() -> datetime:
    """Return the dataset snapshot reference time.

    All time-based calculations (SLA, delays, etc.) must use this,
    NOT the system clock, when answering dataset-related questions.
    """
    return REFERENCE_TIME
