"""The closed loop on the Blender engine (step 2): the coffee loop's protocol — a simulated user and an assistant on Gemini, a
scheduler of execution errors with the takeover / release rules — on SoftwareEngine. The Gemini clients and the JSON parser are the
coffee loop's (experiments/coffee_user_simulation/userloop/gemini.py), imported from there."""
import sys
from pathlib import Path

_COFFEE = Path(__file__).resolve().parents[3] / "coffee_user_simulation"
if _COFFEE.exists() and str(_COFFEE) not in sys.path:
    sys.path.insert(0, str(_COFFEE))
