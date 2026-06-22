import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).parent
UPLOAD_DIR = BASE_DIR / "static" / "uploads"

class Config:
    # Flask
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "suitecontent-dev-secret-2025")
    DEBUG = os.getenv("FLASK_DEBUG", "True").lower() == "true"
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", 52428800))  # 50MB

    # Database
    DATABASE_PATH = str(BASE_DIR / "database" / "suitecontent.db")
    CHROMA_PATH = str(BASE_DIR / "database" / "chroma")

    # API Keys
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    FIRECRAWL_API_KEY = os.getenv("FIRECRAWL_API_KEY", "")
    TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
    DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY", "")
    FAL_KEY = os.getenv("FAL_KEY", "")
    REPLICATE_API_TOKEN = os.getenv("REPLICATE_API_TOKEN", "")
    HF_TOKEN = os.getenv("HF_TOKEN", "")

    # OnlyOffice Document Editor
    ONLYOFFICE_DOCS_URL = os.getenv("ONLYOFFICE_DOCS_URL", "")    # e.g. http://localhost:8080
    ONLYOFFICE_JWT_SECRET = os.getenv("ONLYOFFICE_JWT_SECRET", "") # JWT secret from OnlyOffice config
    ONLYOFFICE_APP_URL = os.getenv("ONLYOFFICE_APP_URL", "")       # Public URL of this Flask app

    # Models
    GEMINI_MODEL = "gemini-2.5-flash"
    IMAGEN_MODEL = "imagen-3.0-generate-002"

    # Upload paths
    UPLOAD_DIR = UPLOAD_DIR
    LOGO_DIR = UPLOAD_DIR / "logos"
    DOC_DIR = UPLOAD_DIR / "documents"
    IMAGE_DIR = UPLOAD_DIR / "images"
    CAROUSEL_DIR = UPLOAD_DIR / "carousels"
    VIDEO_DIR = UPLOAD_DIR / "videos"
    EXPORT_DIR = UPLOAD_DIR / "exports"
    TEMP_DIR = UPLOAD_DIR / "temp"

    # Allowed file types
    ALLOWED_DOC_EXTENSIONS = {"pdf", "docx", "doc", "txt", "pptx", "xlsx"}
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp", "svg"}

config = Config()

# Ensure all upload directories exist
for d in [config.LOGO_DIR, config.DOC_DIR, config.IMAGE_DIR,
          config.CAROUSEL_DIR, config.VIDEO_DIR, config.EXPORT_DIR, config.TEMP_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# Ensure database directory exists
Path(config.DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
Path(config.CHROMA_PATH).mkdir(parents=True, exist_ok=True)
