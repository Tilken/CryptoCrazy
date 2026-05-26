"""YieldOracle API - FastAPI Backend"""

import sys
from pathlib import Path

# Add backend root to path so imports work
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routes.oracle import router as oracle_router
from routes.prices import router as prices_router
from routes.pools import router as pools_router
from routes.portfolio import router as portfolio_router

app = FastAPI(
    title="YieldOracle API",
    description="Uniswap V3 LP Position Oracle",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(oracle_router, prefix="/api/oracle", tags=["Oracle"])
app.include_router(prices_router, prefix="/api/prices", tags=["Prices"])
app.include_router(pools_router, prefix="/api/pools", tags=["Pools"])
app.include_router(portfolio_router, prefix="/api/portfolio", tags=["Portfolio"])


@app.get("/health")
async def health_check():
    return {"status": "healthy", "version": "0.1.0", "service": "YieldOracle API"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8001, reload=True)
