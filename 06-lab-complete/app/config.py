"""Production config — 12-Factor: tất cả từ environment variables."""
import os
import logging
from dataclasses import dataclass, field
from dotenv import load_dotenv

# Load .env files
load_dotenv()
load_dotenv(".env.local")


@dataclass
class Settings:
    # Server
    host: str = field(default_factory=lambda: os.getenv("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))
    debug: bool = field(default_factory=lambda: os.getenv("DEBUG", "false").lower() == "true")

    # App
    app_name: str = field(default_factory=lambda: os.getenv("APP_NAME", "Production AI Agent"))
    app_version: str = field(default_factory=lambda: os.getenv("APP_VERSION", "1.0.0"))

    # LLM
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o-mini"))

    # Security
    agent_api_key: str = field(default_factory=lambda: os.getenv("AGENT_API_KEY", "dev-key-change-me"))
    jwt_secret: str = field(default_factory=lambda: os.getenv("JWT_SECRET", "dev-jwt-secret"))
    allowed_origins: list = field(
        default_factory=lambda: os.getenv("ALLOWED_ORIGINS", "*").split(",")
    )

    # Rate limiting
    rate_limit_per_minute: int = field(
        default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MINUTE", "20"))
    )

    # Budget
    daily_budget_usd: float = field(
        default_factory=lambda: float(os.getenv("DAILY_BUDGET_USD", "5.0"))
    )

    # Storage
    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", ""))

    def __post_init__(self):
        # Ưu tiên Railway Managed Redis: Nếu phát hiện đang chạy trên Railway (có REDISHOST)
        # thì bỏ qua giá trị localhost trong file .env và tự lắp ghép URL mới.
        railway_host = os.getenv("REDISHOST")
        if railway_host and ("localhost" in self.redis_url or not self.redis_url):
            port = os.getenv("REDISPORT", "6379")
            password = os.getenv("REDISPASSWORD")
            user = os.getenv("REDISUSER", "default")
            
            if password:
                self.redis_url = f"redis://{user}:{password}@{railway_host}:{port}/0"
            else:
                self.redis_url = f"redis://{railway_host}:{port}/0"
            
            # Xóa flag lỗi cũ nếu có để log lại thông báo mới
            logger = logging.getLogger(__name__)
            logger.info(f"Railway detected! Forcing Redis connection to internal host: {railway_host}")

    def validate(self):
        logger = logging.getLogger(__name__)
        if self.environment == "production":
            if self.agent_api_key == "dev-key-change-me":
                raise ValueError("AGENT_API_KEY must be set in production!")
            if self.jwt_secret == "dev-jwt-secret":
                raise ValueError("JWT_SECRET must be set in production!")
        if not self.openai_api_key:
            logger.warning("OPENAI_API_KEY NOT FOUND in environment or .env files!")
            # Diagnostic: List available env keys
            env_keys = list(os.environ.keys())
            logger.info(f"Available ENV keys: {env_keys}")
        else:
            masked_key = f"{self.openai_api_key[:5]}...{self.openai_api_key[-3:]}" if len(self.openai_api_key) > 10 else "***"
            logger.info(f"OPENAI_API_KEY loaded: {masked_key}")
            
        return self


settings = Settings().validate()
