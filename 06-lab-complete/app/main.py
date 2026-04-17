"""
Production AI Agent — Kết hợp tất cả Day 12 concepts

Checklist:
  ✅ Config từ environment (12-factor)
  ✅ Structured JSON logging
  ✅ API Key authentication
  ✅ Rate limiting (Redis Stateless)
  ✅ Cost guard (Redis Stateless)
  ✅ Input validation (Pydantic)
  ✅ Health check + Readiness probe
  ✅ Graceful shutdown
  ✅ Security headers
  ✅ CORS
  ✅ Error handling
  ✅ Conversation History (Redis Stateless)
"""
import os
import time
import signal
import logging
import json
import re
from datetime import datetime, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Security, Depends, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security.api_key import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn
import redis

from app.config import settings

# OpenAI Agent Utility (with Redis Caching)
from utils.llm import ask as llm_ask

# ─────────────────────────────────────────────────────────
# Logging — JSON structured
# ─────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format='{"ts":"%(asctime)s","lvl":"%(levelname)s","msg":"%(message)s"}',
)
logger = logging.getLogger(__name__)

START_TIME = time.time()
_is_ready = False
_request_count = 0
_error_count = 0

# Initialize Redis Connection
_redis_error_logged = False
try:
    redis_client = redis.from_url(settings.redis_url, decode_responses=True) if settings.redis_url else None
    if redis_client:
        redis_client.ping()
except Exception as e:
    if not _redis_error_logged:
        logger.warning(f"Redis is unavailable at {settings.redis_url}. Running in stateless mode without cache/rate limit. Error: {e}")
        _redis_error_logged = True
    redis_client = None

# ─────────────────────────────────────────────────────────
# Redis-based Rate Limiter (Stateless)
# ─────────────────────────────────────────────────────────
def check_rate_limit(key: str):
    if not redis_client:
        return
    now = time.time()
    redis_key = f"rate_limit:{key}"
    
    try:
        pipeline = redis_client.pipeline()
        pipeline.zremrangebyscore(redis_key, 0, now - 60)
        pipeline.zadd(redis_key, {str(now): now})
        pipeline.zcard(redis_key)
        pipeline.expire(redis_key, 60)
        
        results = pipeline.execute()
        count = results[2]
        
        if count > settings.rate_limit_per_minute:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded: {settings.rate_limit_per_minute} req/min",
                headers={"Retry-After": "60"},
            )
    except redis.RedisError as e:
        logger.error(f"Redis error in rate limiter: {e}")

# ─────────────────────────────────────────────────────────
# Redis-based Cost Guard (Stateless)
# ─────────────────────────────────────────────────────────
def check_and_record_cost(input_tokens: int, output_tokens: int):
    if not redis_client:
        return 0.0
    
    today = time.strftime("%Y-%m-%d")
    cost = (input_tokens / 1000) * 0.00015 + (output_tokens / 1000) * 0.0006
    key = f"budget:{today}"
    
    try:
        current_cost = float(redis_client.get(key) or 0)
        
        if current_cost + cost > settings.daily_budget_usd:
            raise HTTPException(503, "Daily budget exhausted. Try tomorrow.")
            
        redis_client.incrbyfloat(key, cost)
        redis_client.expire(key, 86400 * 2) # keep for 2 days
        return current_cost + cost
    except redis.RedisError as e:
        logger.error(f"Redis error in cost guard: {e}")
        return 0.0

# ─────────────────────────────────────────────────────────
# Auth
# ─────────────────────────────────────────────────────────
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

def verify_api_key(api_key: str = Security(api_key_header)) -> str:
    if not api_key or api_key != settings.agent_api_key:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key. Include header: X-API-Key: <key>",
        )
    return api_key

# ─────────────────────────────────────────────────────────
# Lifespan
# ─────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _is_ready
    logger.info(json.dumps({"event": "startup", "model": settings.llm_model}))
    _is_ready = True
    yield
    _is_ready = False
    logger.info(json.dumps({"event": "shutdown", "uptime": time.time() - START_TIME}))

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
    docs_url="/docs" if settings.environment == "develop" else None,
    redoc_url=None,
)

# ─────────────────────────────────────────────────────────
# Middleware
# ─────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

@app.middleware("http")
async def process_metrics_and_headers(request: Request, call_next):
    global _request_count, _error_count
    _request_count += 1
    start = time.time()
    
    try:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"

        if "server" in response.headers:
            del response.headers["server"]

        duration = round((time.time() - start) * 1000, 1)
        logger.info(json.dumps({
            "event": "request",
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "ms": duration,
        }))
        return response
    except Exception as e:
        _error_count += 1
        raise

# ─────────────────────────────────────────────────────────
# Models
# ─────────────────────────────────────────────────────────
class AskRequest(BaseModel):
    user_id: str = Field("demo_user", min_length=1, max_length=50, description="User ID for history")
    question: str = Field(..., min_length=1, max_length=2000,
                          description="Your question for the agent")

class AskResponse(BaseModel):
    question: str
    answer: str
    model: str
    timestamp: str

# ─────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────

@app.get("/", tags=["Info"])
def root():
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
        "endpoints": {
            "chat": "GET /chat (Web UI)",
            "ask": "POST /ask (requires X-API-Key)",
            "health": "GET /health",
            "ready": "GET /ready",
        },
    }

@app.get("/chat", response_class=HTMLResponse, tags=["UI"])
def chat_ui():
    """Returns the frontend chat interface."""
    path = os.path.join(os.path.dirname(__file__), "frontend", "index.html")
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    return html.replace("{{API_KEY}}", settings.agent_api_key)

@app.post("/ask", response_model=AskResponse, tags=["Agent"])
async def ask_agent(
    body: AskRequest,
    request: Request,
    _key: str = Depends(verify_api_key),
):
    """
    Send a question to the AI agent.
    """
    check_rate_limit(f"{_key[:8]}:{body.user_id}")

    input_tokens = len(body.question.split()) * 2
    check_and_record_cost(input_tokens, 0)

    # Retrieval History
    context = ""
    history_key = f"history:{body.user_id}"
    if redis_client:
        try:
            recent_history = redis_client.lrange(history_key, -30, -1)
            if recent_history:
                context = "Context: " + " | ".join(recent_history) + "\n"
        except redis.RedisError:
            pass

    logger.info(json.dumps({
        "event": "agent_call",
        "user_id": body.user_id,
        "q_len": len(body.question),
        "client": str(request.client.host) if request.client else "unknown",
    }))

    # ─────────────────────────────────────────────────────────
    # LLM Interaction
    # ─────────────────────────────────────────────────────────
    full_prompt = context + body.question
    q_lower = body.question.lower()

    # Note: Cost is recorded based on estimation. 
    # In a real app, you'd use exact tokens from OpenAI response.
    
    # Check if we should call LLM or if we have special local logic
    if "tôi là ai" in q_lower or "my name" in q_lower or "who am i" in q_lower:
        matches = re.findall(r'(?i)(?:tôi là|tên tôi là|tên là|my name is)\s+([^\s\.\,\?]+)', context)
        valid_names = [m for m in matches if m.lower() != "ai"]
        if valid_names:
            name = valid_names[-1].capitalize()
            answer = f"Bạn là {name}, tôi nhớ điều này từ bộ nhớ Redis của chúng ta!"
        else:
            answer = "Trí nhớ Redis của tôi chưa có thông tin tên của bạn. Hãy giới thiệu trước nhé (ví dụ: 'tôi là Dova')!"
    else:
        # Check cache manually here to avoid double charging the budget
        import hashlib
        prompt_hash = hashlib.md5(full_prompt.encode()).hexdigest()
        cache_key = f"cache:llm:{prompt_hash}"
        cached_answer = None
        if redis_client:
            try:
                cached_answer = redis_client.get(cache_key)
            except: pass
            
        if cached_answer:
            answer = cached_answer
            logger.info(f"Using cached answer for {body.user_id}")
        else:
            # Charge for input tokens only if not cached
            check_and_record_cost(input_tokens, 0)
            answer = llm_ask(full_prompt)
            # Charge for output tokens
            output_tokens = len(answer.split()) * 2
            check_and_record_cost(0, output_tokens)

    # Save to history
    if redis_client:
        try:
            redis_client.rpush(history_key, f"Q: {body.question} A: {answer}")
            redis_client.expire(history_key, 86400) # Expire in 1 day
        except redis.RedisError:
            pass

    return AskResponse(
        question=body.question,
        answer=answer,
        model=settings.llm_model,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )

@app.get("/health", tags=["Operations"])
def health():
    status = "ok"
    checks = {"llm": "mock" if not settings.openai_api_key else "openai"}
    return {
        "status": status,
        "version": settings.app_version,
        "environment": settings.environment,
        "uptime_seconds": round(time.time() - START_TIME, 1),
        "total_requests": _request_count,
        "checks": checks,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

@app.get("/ready", tags=["Operations"])
def ready():
    if not _is_ready:
        raise HTTPException(503, "Not ready")
    if redis_client:
        try:
            redis_client.ping()
        except Exception:
            raise HTTPException(503, "Redis not ready")
    return {"ready": True}

@app.get("/metrics", tags=["Operations"])
def metrics(_key: str = Depends(verify_api_key)):
    today = time.strftime("%Y-%m-%d")
    current_cost = 0.0
    if redis_client:
        try:
            current_cost = float(redis_client.get(f"budget:{today}") or 0)
        except redis.RedisError:
            pass

    return {
        "uptime_seconds": round(time.time() - START_TIME, 1),
        "total_requests": _request_count,
        "error_count": _error_count,
        "daily_cost_usd": round(current_cost, 4),
        "daily_budget_usd": settings.daily_budget_usd,
        "budget_used_pct": round((current_cost / settings.daily_budget_usd) * 100, 1),
    }

# ─────────────────────────────────────────────────────────
# Graceful Shutdown
# ─────────────────────────────────────────────────────────
def _handle_signal(signum, _frame):
    logger.info(json.dumps({"event": "signal", "signum": signum}))

signal.signal(signal.SIGTERM, _handle_signal)

if __name__ == "__main__":
    logger.info(f"Starting {settings.app_name} on {settings.host}:{settings.port}")
    logger.info(f"API Key: {settings.agent_api_key[:4]}****")
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        timeout_graceful_shutdown=30,
    )
