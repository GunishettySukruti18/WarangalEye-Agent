
from config.settings import (
    GEMINI_API_KEY,
    TAVILY_API_KEY,
    GEMINI_MODEL,
    PROJECT_NAME,
    TIMEZONE,
    DATABASE_PATH
)

print("Project:", PROJECT_NAME)
print("Gemini API:", "Configured" if GEMINI_API_KEY else "Missing")
print("Tavily API:", "Configured" if TAVILY_API_KEY else "Missing")
print("Gemini Model:", GEMINI_MODEL)
print("Timezone:", TIMEZONE)
print("Database:", DATABASE_PATH)
