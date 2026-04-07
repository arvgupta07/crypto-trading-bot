import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("MARKET_SCOPE", "crypto_only")
os.environ.setdefault("ALLOWED_CRYPTO_ASSETS", "BTC,ETH,SOL")
os.environ.setdefault("ASSETS", "BTC,ETH")
