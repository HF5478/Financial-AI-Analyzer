"""FastAPI backend application for Financial AI Analyzer.

Per Section 5.3 and Task 9 of Financial AI Analyzer Design Document.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from fin_analyzer.api.routes_agent import router as agent_router
from fin_analyzer.api.routes_chat import router as chat_router
from fin_analyzer.api.routes_companies import router as companies_router
from fin_analyzer.api.routes_models import router as models_router
from fin_analyzer.api.routes_prices import router as prices_router
from fin_analyzer.api.routes_report import router as report_router

app = FastAPI(
    title="Financial AI Analyzer API",
    description="Grounded and Verified LLM Financial Analysis REST API",
    version="0.1.0",
)

# CORS configuration allowing Vite dev server origin and local hosts
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "*",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(companies_router)
app.include_router(prices_router)
app.include_router(models_router)
app.include_router(report_router)
app.include_router(chat_router)
app.include_router(agent_router)
