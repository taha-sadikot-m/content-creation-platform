"""
SuiteContent Platform — Startup Script

First-time setup:
  pip install -r requirements.txt
  playwright install chromium

Then run:
  python run.py
"""
import sys
import os

# Check for .env file
if not os.path.exists(".env"):
    print("⚠️  No .env file found. Copy .env.example → .env and add your API keys.")
    print("   At minimum, set GEMINI_API_KEY (get one at https://aistudio.google.com/apikey)\n")

from app import app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║          SuiteContent — AI Content Platform                  ║
║          http://localhost:{port}                               ║
╚══════════════════════════════════════════════════════════════╝

  📌 Open: http://localhost:{port}
  🔑 API key check: http://localhost:{port}/api/health
  🛑 Stop: Ctrl+C

    """)
    # use_reloader=False prevents ERR_CONNECTION_RESET crashes on Windows
    # where the stat-based reloader kills the process mid-request
    app.run(
        debug=True,
        host="0.0.0.0",
        port=port,
        use_reloader=False,   # ← Critical fix: reloader causes connection resets
        threaded=True,        # Handle multiple requests without blocking
    )
