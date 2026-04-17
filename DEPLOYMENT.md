# Deployment Information

## Public URL
https://gallant-energy-production-f939.up.railway.app

## Platform
Railway

## Test Commands

### Health Check 
```bash
curl https://agent-production.up.railway.app/health
# Expected: {"status": "ok", "version": "1.0.0", ...}
```

### API Test (with authentication)
https://gallant-energy-production-f939.up.railway.app/chat

## Environment Variables Set
- PORT: Tự động bơm bởi Railway Cloud
- REDIS_URL: `redis://[Railway-Redis-Internal-URL]:6379`
- AGENT_API_KEY: `dev-key-change-me-in-production`
- LOG_LEVEL: `INFO`

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)