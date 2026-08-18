from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import engine

app = FastAPI()

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],)
@app.get("/check")
def check(lat: float, lon: float, radius: float = 800):
    score, verdict = engine.check_water(lat, lon, radius)
    return {f"score":score, "verdict":verdict}


