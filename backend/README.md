# Optional pandapower FastAPI backend

The UI runs a **validated in-app AC Newton–Raphson solver** by default. Use this service only if you want pandapower as the remote engine.

```bash
python -m venv .venv
source .venv/bin/activate   # or final/bin/activate from the parent project
pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Then in the frontend env:

```bash
VITE_POWERFLOW_URL=http://127.0.0.1:8000
```

Endpoints: `GET /health`, `GET /cases`, `POST /solve`.
