"""The loop's clock and caps (the coffee loop's values)."""
TICK_S = 1.2                 # simulated seconds per tick
PRESENT_TICK_S = 0.8         # page playback: seconds per tick
POLL = 2                     # the assistant is asked every POLL ticks
WINDOW = 8                   # frames the assistant sees
LATENCY = 2                  # ticks before the assistant's reply is heard
CAP_TICKS = 400
SOFTWARE = "blender"
