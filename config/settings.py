
"""
Configuration settings for WarangalEye Agent.
Loads API keys and project settings from the .env file.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Find the main project directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from the project's .env file
load_dotenv(BASE_DIR / ".env")

# API keys
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

# Gemini model
GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"

# Gmail settings
GMAIL_SENDER = os.getenv("GMAIL_SENDER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
GMAIL_RECEIVER = os.getenv("GMAIL_RECEIVER")

# Project settings
PROJECT_NAME = "WarangalEye Agent"
PROJECT_LOCATION = "Warangal, Telangana, India"
TIMEZONE = "Asia/Kolkata"
DAILY_RUN_TIME = "10:00"

# Database location
DATABASE_PATH = BASE_DIR / "database" / "warangaleye.db"
