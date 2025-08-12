# Modulations API (FastAPI + music21)

This tiny web service generates MusicXML (and optional MIDI) examples of modulating from **C major → E♭ major** using 8 common methods.
You can call it from a no-code front-end (e.g., Base44).

## Endpoints
- `GET /health` → check if running
- `GET /methods` → list method keys
- `POST /modulate` → JSON body → returns ZIP with `modulation.musicxml` (+ `modulation.mid` if requested)
- `GET /modulate/all` → one MusicXML file containing all 8 examples as separate staves

## Quick deploy (Render, no Docker)
1. Push this folder to a GitHub repo.
2. On Render.com → New → Web Service → Connect repo.
3. Build Command: `pip install -r requirements.txt`
4. Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. After live, test: `https://<your-app>.onrender.com/health`

