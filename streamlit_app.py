"""Root entry point for ParcelPilot Streamlit Application."""

import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
from app.ui.chat import main

if __name__ == "__main__":
    main()
else:
    main()
