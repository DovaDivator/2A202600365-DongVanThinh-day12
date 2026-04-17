import time
import random
import json
import hashlib
import logging
from typing import Optional, Generator
import redis
from openai import OpenAI

# Reuse settings from parent config
try:
    from app.config import settings
except ImportError:
    # Fallback for direct script testing
    class Settings:
        openai_api_key = ""
        llm_model = "gpt-4o-mini"
        redis_url = "redis://localhost:6379/0"
    settings = Settings()

logger = logging.getLogger(__name__)

# Mock Responses for fallback
MOCK_RESPONSES = {
    "default": [
        "Đây là câu trả lời từ AI agent (mock). Hãy điền OPENAI_API_KEY để dùng hàng thật.",
        "Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.",
        "Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.",
    ],
    "docker": ["Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"],
    "deploy": ["Deployment là quá trình đưa code từ máy bạn lên server để người khác dùng được."],
    "health": ["Agent đang hoạt động bình thường. All systems operational."],
}

# Redis Client for Caching (Lazy initialization)
_redis_client: Optional[redis.Redis] = None
_redis_error_logged = False

def get_redis():
    global _redis_client, _redis_error_logged
    if _redis_client is None and settings.redis_url:
        try:
            _redis_client = redis.from_url(settings.redis_url, decode_responses=True)
            _redis_client.ping() # Check connection
        except Exception as e:
            if not _redis_error_logged:
                logger.warning(f"LLM Cache: Redis is unavailable at {settings.redis_url}. Caching is disabled. Error: {e}")
                _redis_error_logged = True
            _redis_client = None
    return _redis_client

def get_client() -> Optional[OpenAI]:
    if settings.openai_api_key:
        try:
            return OpenAI(api_key=settings.openai_api_key)
        except Exception as e:
            logger.error(f"LLM: Failed to initialize OpenAI client: {e}")
            return None
    return None

def _get_cache(prompt: str) -> Optional[str]:
    r = get_redis()
    if not r:
        return None
    
    prompt_hash = hashlib.md5(prompt.encode()).hexdigest()
    key = f"cache:llm:{prompt_hash}"
    try:
        return r.get(key)
    except Exception:
        return None

def _set_cache(prompt: str, response: str, ttl: int = 86400):
    r = get_redis()
    if not r:
        return
    
    prompt_hash = hashlib.md5(prompt.encode()).hexdigest()
    key = f"cache:llm:{prompt_hash}"
    try:
        r.setex(key, ttl, response)
    except Exception as e:
        logger.warning(f"LLM Cache: Failed to set cache: {e}")

def ask(question: str) -> str:
    """
    Hỏi AI agent. Ưu tiên OpenAI + Redis Cache.
    """
    # 1. Check Cache
    cached = _get_cache(question)
    if cached:
        logger.info("LLM: Result retrieved from Redis cache.")
        return cached

    # 2. Try OpenAI
    client = get_client()
    if client:
        try:
            response = client.chat.completions.create(
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": "You are a concise assistant. Summarize your answers and keep them under 200 words."},
                    {"role": "user", "content": question}
                ],
                temperature=0.7,
                max_tokens=400,
            )
            answer = response.choices[0].message.content
            
            # Save to Cache
            _set_cache(question, answer)
            return answer
        except Exception as e:
            logger.error(f"OpenAI API Error: {e}")
            # Fallback to Mock on error

    # 3. Fallback to Mock
    time.sleep(0.1) # Sim latency
    question_lower = question.lower()
    for keyword, responses in MOCK_RESPONSES.items():
        if keyword in question_lower:
            return random.choice(responses)
    return random.choice(MOCK_RESPONSES["default"])

def ask_stream(question: str) -> Generator[str, None, None]:
    """
    Streaming response (chưa implement caching cho stream để giữ đơn giản).
    """
    client = get_client()
    if client:
        try:
            stream = client.chat.completions.create(
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": "You are a concise assistant. Summarize your answers and keep them under 200 words."},
                    {"role": "user", "content": question}
                ],
                temperature=0.7,
                max_tokens=400,
                stream=True,
            )
            for chunk in stream:
                if chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
            return
        except Exception:
            pass

    # Mock stream fallback
    response = ask(question)
    for word in response.split():
        time.sleep(0.05)
        yield word + " "
