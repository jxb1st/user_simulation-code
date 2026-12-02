"""The loop's numbers: the coffee loop's values where they apply (tick, poll, window, latency, caps, the two models' decoding)."""
from swsim.constants import PRESENT_TICK_S, TICK_S, POLL, WINDOW, LATENCY as LATENCY_TICKS    # noqa: F401

FBUF = 12                       # frames kept in the ring buffer
LATENCY_MAX_TICKS = 30
IDLE_TURNS = 40                 # consecutive user turns without an action → abort
IDLE_TAIL = 30                  # idle ticks after the queue ran out → timeout
TAKEOVER_GAP = 10               # ticks after a release before the next event may fire
WALL_BUDGET_S = 2100            # 35 min inside a 40 min job
HISTORY_CHARS = 2400
ALLOWANCE_TICKS = 20
FRAME_SIZE = (1280, 720)        # the window, downscaled for the assistant
JPEG_QUALITY = 85
USER_MODEL = "gemini-3.8-flash"
USER_TEMPERATURE = 0.2
USER_MAX_TOKENS = 1400
USER_THINKING_BUDGET = 512
ASSISTANT_MODEL = "gemini-3.8-flash"
ASSISTANT_MAX_TOKENS = 6000
ASSISTANT_THINKING_LEVEL = "low"
MOVES = ("ask_why", "question_correctness", "ask_for_more_guidance", "ask_for_less_interruption", "accept", "reject", "answer")
FLAGS = ("repeat_step", "forget_next_step", "omit_subgoal", "wrong_order", "mis_prep", "add_foreign", "serve_raw", "leave_unattended")
