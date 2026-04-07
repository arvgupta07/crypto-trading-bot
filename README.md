<div align="center">

# 🤖 CryptoPaperBot

**A real-time crypto paper trading platform with a live dashboard, multi-account support, and a customizable indicator strategy engine.**

[![Python](https://img.shields.io/badge/Python-3.11+-blue?style=flat-square&logo=python)](https://python.org)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react)](https://react.dev)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?style=flat-square&logo=fastapi)](https://fastapi.tiangolo.com)
[![Binance](https://img.shields.io/badge/Data-Binance-F0B90B?style=flat-square&logo=binance)](https://binance.com)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)

![Dashboard Preview](docs/preview.png)

</div>

---

## What is this?

CryptoPaperBot is a **fully self-contained paper trading system** for crypto. It connects to Binance for real-time price data, runs a configurable indicator-based strategy engine, and lets you test multiple strategies in parallel — each in its own isolated virtual account — without risking real money.

Everything runs **locally on your machine**. No cloud, no exchange account required, no real money at risk.

---

## ✨ Features

| Feature | Details |
|---|---|
| 📊 **Live Chart** | Real-time candlestick chart (5m candles) with indicator overlays |
| 🧠 **Indicator Engine** | EMA, VWAP, RSI, Bollinger Bands, MACD, SMC — mix and match |
| 🗳️ **Voting Modes** | All Must Agree / Majority / Any Agrees — controls how aggressive the bot is |
| 💼 **Multi-Account** | Create multiple paper accounts, each with its own strategy config |
| 🔄 **Always Trading** | All accounts trade simultaneously in the background — the UI is just a viewport |
| 📈 **SMC Mode** | Smart Money Concepts — Order Blocks, Fair Value Gaps, BOS/CHoCH |
| 📋 **Trade History** | Full log of every executed trade with P&L per account |
| ⚙️ **Strategy Config** | Point-and-click strategy editor — no code needed |
| 🔃 **Reset Anytime** | Reset any account back to starting balance with one click |

---

## 🚀 Quick Start

### Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- Git

---

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/crypto-trading-bot.git
cd crypto-trading-bot
```

### 2. Set up the Python environment

```bash
# Create and activate virtual environment
python -m venv venv

# Windows
venv\Scripts\activate

# macOS / Linux
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Configure environment

```bash
# Copy the example config
cp .env.example .env
```

Open `.env` and optionally add your OpenAI API key (the bot works fine without it — it will use the built-in rule-based engine instead):

```
OPENAI_API_KEY=sk-...   # optional
```

> **No Binance API key required.** The bot reads public Binance market data without any authentication.

### 4. Install dashboard dependencies

```bash
cd dashboard
npm install
cd ..
```

### 5. Run the bot

**Windows (recommended):**
```powershell
.\start.ps1
```

**Manual (two terminals):**

Terminal 1 — Python backend + trading bot:
```bash
venv\Scripts\python src\main.py     # Windows
# OR
python src/main.py                  # macOS/Linux
```

Terminal 2 — React dashboard:
```bash
cd dashboard
npm run dev
```

### 6. Open the dashboard

```
http://localhost:5173
```

---

## 🛑 Stopping the Bot

**Windows:**
```powershell
# Stop everything at once
taskkill /IM python.exe /F
# Press Ctrl+C in the npm terminal
```

**macOS/Linux:**
```bash
# In each terminal, press:
Ctrl + C
```

---

## 📁 Project Structure

```
crypto-trading-bot/
├── src/
│   ├── main.py                    # Main trading loop (multi-account)
│   ├── config.py                  # Settings loaded from .env
│   ├── api/
│   │   └── server.py              # FastAPI endpoints (port 3001)
│   ├── data/
│   │   └── market_data.py         # Binance OHLCV + live price fetcher
│   ├── execution/
│   │   ├── paper_broker.py        # Virtual broker (buy/sell/TP/SL)
│   │   ├── account_manager.py     # Multi-account state management
│   │   └── reconciliation.py      # Equity + exposure calculation
│   ├── indicators/
│   │   └── indicators.py          # EMA, RSI, MACD, BB, VWAP, ADX, OBV
│   ├── strategy/
│   │   ├── indicator_strategy.py  # Indicator voting engine
│   │   ├── entry_score.py         # 0-100 confidence score
│   │   ├── regime.py              # Market regime classifier
│   │   ├── smc.py                 # Smart Money Concepts engine
│   │   └── router.py              # Route regime to strategy
│   ├── risk/
│   │   └── risk_manager.py        # Position sizing + risk guards
│   └── logging/
│       └── journal.py             # Trade + decision logging
│
├── dashboard/                     # React frontend (Vite)
│   └── src/
│       ├── App.jsx                # Main dashboard component
│       └── App.css                # Dark theme styles
│
├── state/                         # Runtime account state (gitignored)
│   └── accounts/
│       └── {account_name}.json
│
├── logs/                          # Decision + trade logs (gitignored)
├── .env                           # Your config (gitignored)
├── .env.example                   # Config template (edit and copy to .env)
├── start.ps1                      # Windows one-click launcher
└── requirements.txt               # Python dependencies
```

---

## 📊 How the Strategy Engine Works

The bot evaluates each asset every **15 seconds** using a configurable set of technical indicators:

| Indicator | Signal Logic |
|---|---|
| **EMA Cross** | EMA20 > EMA50 → bullish; EMA20 < EMA50 → bearish |
| **VWAP** | Price above VWAP → bullish; below → bearish |
| **RSI (14)** | RSI > 55 → bullish; RSI < 45 → bearish; extreme values filtered |
| **Bollinger Bands** | Price at/below lower band → oversold (bull signal) |
| **MACD** | Histogram positive and rising → bullish |
| **SMC** | Price enters Order Block or Fair Value Gap → structural signal |

**Voting Modes** control how many indicators must agree before a trade fires:

- 🔒 **All Must Agree** — every enabled indicator must be bullish/bearish. Most selective.
- ⚖️ **Majority Wins** — more than half must agree. Balanced.
- ⚡ **Any Agrees** — a single indicator can trigger. Most aggressive.

**Entry Score** (0–100) must also be above your configured threshold (default 70) before a trade executes.

---

## 💼 Multi-Account Trading

Create separate accounts to test strategies in parallel:

1. Go to the **💼 Accounts** tab in the dashboard
2. Click **+ New**
3. Set a name, display label, and starting balance
4. Switch to the **⚙ Strategy** tab to configure which indicators the new account uses
5. The bot automatically picks up the new account on the next 15-second cycle

All accounts trade **simultaneously in the background** — you can browse one account while the others are actively trading.

---

## ⚙️ Configuration Reference

Key settings in `.env`:

| Variable | Default | Description |
|---|---|---|
| `STARTING_BALANCE` | `10000` | Starting paper balance per account (USD) |
| `ENTRY_SCORE_THRESHOLD` | `70` | Min confidence score to enter a trade (0–100) |
| `RISK_PCT_PER_TRADE` | `0.01` | % of equity to risk per trade |
| `MAX_CONCURRENT_POSITIONS` | `5` | Max open positions at once |
| `MAX_TOTAL_EXPOSURE_PCT` | `50` | Max % of equity deployed |
| `DAILY_LOSS_CIRCUIT_BREAKER_PCT` | `5` | Stop trading if daily loss exceeds this % |
| `FEE_TAKER_BPS` | `5` | Taker fee in basis points (5 = 0.05%) |

---

## 🏗️ Tech Stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.11, FastAPI, uvicorn |
| **Market Data** | Binance REST API (public, no auth) |
| **Frontend** | React 18, Vite, lightweight-charts |
| **Charts** | TradingView lightweight-charts v4 |
| **Styling** | Vanilla CSS (dark theme, glassmorphism) |

---

## 🗺️ Roadmap

- [ ] Multi-Timeframe Analysis (5m/1h/4h confluence)
- [ ] Signal Alerts (browser desktop notifications)
- [ ] Kill Switch (pause all trading instantly)
- [ ] Volume Profile overlay on chart
- [ ] Backtesting Engine (test strategies on historical data)
- [ ] Performance Analytics (equity curve, Sharpe ratio, drawdown chart)
- [ ] Live Exchange Trading (Binance/Coinbase API)

---

## ⚠️ Disclaimer

This is a **paper trading simulator for educational purposes only**. It does not execute real trades and does not manage real money. Past simulated performance is not indicative of future real-world results. Crypto markets are extremely volatile — always do your own research.

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.

---

<div align="center">
Built with ⚡ by the community. Star ⭐ if you find it useful!
</div>
