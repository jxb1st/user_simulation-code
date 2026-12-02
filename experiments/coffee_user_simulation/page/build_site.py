"""Build the experiment page of coffee_user_simulation — page/coffee_user_simulation/index.html and its assets — from the episode
records (outputs/coffee_user_simulation/<episode>/record.json), the pipeline figures (figures/figures.json + SVGs), the prompt files
and page/content.yaml (the prose: finding, motivation, settings, cases). Nothing on the page is typed into HTML by hand.

    PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
    PYTHONPATH=experiments/human_device_simulation:experiments/coffee_user_simulation $PY experiments/coffee_user_simulation/page/build_site.py [--media]

--media also (re)builds the demo video, the page copy of it (720p) and the clips listed in content.yaml (single-threaded ffmpeg)."""
import argparse
import html
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import yaml

from userloop import constants as C
from userloop import prompts as P

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parents[1]
OUT = ROOT / "page" / "coffee_user_simulation"
RESULTS = ROOT / "results" / "coffee_user_simulation"
EPISODES_DIR = ROOT / "outputs" / "coffee_user_simulation"
PAGE_DIR = EXP / "page"


def esc(s):
    return html.escape(str(s), quote=False)


def rich(s):
    """esc() plus **bold** → <strong>, for the Settings rows (user request 2026-11-17: numbered items, the important ones bold)."""
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(s))


def mmss(ticks):
    s = int(round(ticks * C.TICK_S))
    return f"{s // 60}:{s % 60:02d}"


def load_episode(name):
    """The record, or — for an episode whose job is still running or was killed — the checkpoint, which is newer than the record."""
    rec = json.loads((EPISODES_DIR / name / "record.json").read_text())
    ck_path = EPISODES_DIR / name / "checkpoint.json"
    if ck_path.exists():
        ck = json.loads(ck_path.read_text())
        if ck["tick"] > rec["ticks"] or (str(rec["outcome"]).startswith("aborted") and ck.get("outcome") in (None, "running")):
            for k in ("actions", "conversation", "injections", "flags", "assist_latency", "moves", "bakes"):
                if k in ck:
                    rec[k] = ck[k]
            rec["ticks"] = ck["tick"]
            rec["outcome"] = ck.get("outcome") or "running"
            ft = ck.get("subgoal_first_true", {})
            rec["subgoals"] = [{**sg, "first_true": ft.get(sg["id"])} for sg in rec["subgoals"]]
    rec["_name"] = name
    return rec


def episode_stats(rec):
    conv = rec["conversation"]
    vlm = [c for c in conv if c["speaker"] == "vlm"]
    spoken = [c for c in vlm if c.get("text")]
    hum = [c for c in conv if c["speaker"] == "human"]
    flags = Counter(c["flag"] for c in spoken if c.get("flag"))
    live = []
    for i in rec["injections"]:
        a, b = i["injected"], i.get("released") if i.get("released") is not None else rec["ticks"]
        live.append((a, b, i["err"]))
    flags_live = sum(1 for c in spoken if c.get("flag") and any(a <= c["t"] <= b and c["flag"] == e for a, b, e in live))
    acts = rec["actions"]
    return {
        "outcome": rec["outcome"], "ticks": rec["ticks"], "cap": rec["cap"], "tref": rec["tref_ticks"],
        "accepted": sum(1 for a in acts if a["status"] != "rejected"), "rejected": sum(1 for a in acts if a["status"] == "rejected"),
        "takeover_cmds": sum(1 for a in acts if a.get("kind") == "takeover"),
        "subgoals": sum(1 for s in rec["subgoals"] if s.get("first_true") is not None), "subgoals_n": len(rec["subgoals"]),
        "calls": len(rec["assist_latency"]), "spoken": len(spoken), "flags": flags, "flags_live": flags_live,
        "user_turns": len(hum), "moves": Counter(h.get("move") for h in hum), "calls_err": Counter(h.get("assistant_error_call") for h in hum),
        "injections": rec["injections"], "bakes": rec.get("bakes"), "wall_s": rec.get("wall_s"),
    }


PERSONA_WORDS = {"baseline": "baseline", "classic_novice": "novice", "classic_expert": "expert"}
FLAG_WORDS = {"omit_subgoal": "skipped step", "wrong_order": "wrong order", "mis_prep": "wrong preparation", "serve_raw": "served unfinished",
              "repeat_step": "repeated step", "forget_next_step": "forgot the next step", "add_foreign": "added something foreign", "leave_unattended": "left unattended"}
MOVE_WORDS = {"accept": "accepts", "question_correctness": "questions it", "reject": "rejects", "answer": "answers", "ask_why": "asks why",
              "ask_for_more_guidance": "asks for more guidance", "ask_for_less_interruption": "asks for fewer interruptions"}
VERDICT_WORDS = {"correct": "calls the assistant right", "wrong": "calls the assistant wrong"}


def words(d, k):
    return d.get(k, str(k).replace("_", " "))


def outcome_words(o, ticks=None, cap=None):
    if o == "timeout" and ticks is not None and cap is not None and ticks < cap:
        return "stopped: nothing more planned"
    if o == "running":
        return f"still running (tick {ticks} when the page was built)"
    return {"won": "task completed", "timeout": "tick cap reached", "aborted:cook_idle": "user idle, stopped"}.get(
        o, o.replace("aborted:", "stopped at a ") + " (resumable)" if str(o).startswith("aborted") else o)


# ---------------------------------------------------------------- sections
def header(ct, recs):
    done = all(not str(r["outcome"]).startswith("aborted") and r["outcome"] != "running" for r in recs)
    status = ct["status"] if ct.get("status") else ("completed" if done else "in-progress")
    label = {"completed": "Completed", "in-progress": "In progress", "planned": "Planned", "failed": "Failed"}[status]
    spans = "".join(f"\n      <span>{esc(s)}</span>" for s in ct["header_spans"])
    return f"""  <header class="exp-header">
    <aside class="note">
      <span class="status {status}">{label}</span>
      <time datetime="{ct['date']}">{ct['date_words']}</time>{spans}
    </aside>
    <h1>{esc(ct['title'])}</h1>
    <aside class="note">{esc(ct['finding_note'])}</aside>
    <p class="exp-summary">{esc(ct['finding'])}</p>
  </header>""", status


def motivation(ct):
    return "  <section class=\"exp-section\">\n    <h2 id=\"motivation\">Motivation</h2>\n" + "".join(f"    <p>{esc(p)}</p>\n" for p in ct["motivation"]) + "  </section>"


def pipeline(ct):
    figs = json.loads((EXP / "figures" / "figures.json").read_text())
    out = ["  <section class=\"exp-section\">", "    <h2 id=\"pipeline\">Pipeline</h2>", f"    <aside class=\"note\">{esc(ct['pipeline_note'])}</aside>"]
    for i, f in enumerate(figs["figures"], 1):
        svg = (EXP / "figures" / f["file"]).read_text()
        svg = re.sub(r"^<\?xml[^>]*\?>\s*", "", svg).strip()
        out += [f"    <details class=\"figure\"{' open' if i == 1 else ''}>", f"      <summary>Figure {i}. {esc(f['title'])}</summary>",
                "      <figure class=\"fig\">", svg, "      </figure>"]
        out += [f"      <p>{esc(p)}</p>" for p in f["description"]]
        out.append("    </details>")
    out.append("  </section>")
    return "\n".join(out)


def settings(ct, recs):
    auto = {
        "Tick and cadence": f"one tick is {C.TICK_S} s of simulated time; the assistant is asked every {C.POLL} ticks with the {C.WINDOW} latest frames and its reply is heard {C.LATENCY_TICKS} ticks later",
        "Frames": f"external camera and first-person camera side by side, {C.PANE_W}×{C.PANE_H} each, one frame per tick",
        "Assistant decoding": f"{C.ASSISTANT_MODEL}, JSON output, thinking level {C.ASSISTANT_THINKING_LEVEL}, {C.ASSISTANT_MAX_TOKENS} output tokens, provider-default temperature",
        "User decoding": f"{C.USER_MODEL}, temperature {C.USER_TEMPERATURE}, {C.USER_MAX_TOKENS} output tokens, thinking budget {C.USER_THINKING_BUDGET}",
        "Stops": f"the latte is made; or the user has had nothing planned for {C.IDLE_TAIL} ticks; or 346 ticks have passed",
    }
    rows = []
    for item in ct["settings"]:
        (dt, dd), = item.items()
        rows.append((dt, auto[dd[1:]] if isinstance(dd, str) and dd.startswith("@") else dd))
    notes = "".join(f"    <aside class=\"note\">{esc(n)}</aside>\n" for n in ct.get("settings_notes", []))
    body = "".join(f"      <dt>{esc(dt)}</dt><dd>{rich(dd)}</dd>\n" for dt, dd in rows)
    return f"  <section class=\"exp-section\">\n    <h2 id=\"settings\">Settings</h2>\n{notes}    <dl class=\"facts\">\n{body}    </dl>\n{example_details(ct, recs)}\n  </section>"



def guard_words(g):
    if "node" in g and g.get("attr") == "grounds_g":
        return f"the {g['node']} holds grounds"
    if "edge" in g and g["edge"] == "contains":
        return f"the {g['from']} holds at least {g.get('min', 0):g} mL of {g['to']}"
    return ", ".join(f"{k} {v}" for k, v in g.items())


def example_details(ct, recs):
    """Collapsed blocks under Settings: the recipe the user starts from, the two planned mistakes, the three personas (user request 2026-11-17)."""
    from userloop import cases
    base = next(r for r in recs if r["persona"] == ct["prompt_persona"])
    recipe = base["initial_queue"]
    case = yaml.safe_load((EXP / "config" / "cases.yaml").read_text())[base["case"]]
    bank = yaml.safe_load((EXP / "config" / "personas.yaml").read_text())
    personas = cases.load_personas()
    secs = ct["recipe_sections"]
    covered = [i for sec in secs for i in range(sec["steps"][0], sec["steps"][1] + 1)]
    if covered != list(range(1, len(recipe) + 1)):
        raise ValueError(f"recipe_sections must cover steps 1..{len(recipe)} once, in order; got {covered}")
    out = ["    <details class=\"expand\">", f"      <summary>The recipe the user starts from <span class=\"n\">({len(recipe)} steps, grouped by sub-goal)</span></summary>",
           "      <div class=\"recipe\">"]
    for k, sec in enumerate(secs, 1):
        a, z = sec["steps"]
        out.append(f"        <section><h4>Sub-goal {esc(sec['subgoal'])} <span class=\"goal\">{esc(sec['name'])}</span></h4><ol start=\"{a}\">" + "".join(f"<li>{esc(recipe[i - 1])}</li>" for i in range(a, z + 1)) + "</ol></section>")
    out += ["      </div>", "    </details>"]
    out += ["    <details class=\"expand\">", f"      <summary>The planned mistakes <span class=\"n\">({len(case['events'])})</span></summary>", "      <dl class=\"facts\">"]
    for e in case["events"]:
        block = "; then ".join(f"“{x}”" for x in e["block"])
        out.append(f"      <dt>{esc(words(FLAG_WORDS, e['err']).capitalize())}</dt><dd>forced once “{esc(e['after'])}” is done and “{esc(e['drop'])}” is next, "
                   f"provided {esc(guard_words(e['guard']))}. The user skips “{esc(e['drop'])}” and is made to do {block} instead. "
                   f"Undone if the user accepts a correct warning before “{esc(e['commit'])}” is issued; otherwise the mistake is committed.</dd>")
    out += ["      </dl>", "    </details>"]
    axes = (("skill", "skill", True), ("trust", "trust in the assistant", True), ("speed", "speed", False), ("alerting", "alerting", False), ("interruption", "interruption", False))
    names = [n for n in ("baseline", "classic_novice", "classic_expert") if n in personas]
    out += ["    <details class=\"expand\">", f"      <summary>The personas <span class=\"n\">({len(names)})</span></summary>",
            "      <aside class=\"note\">Skill and trust are private to the user; the three questionnaire answers are also shown to the assistant.</aside>",
            "      <div class=\"table-wrap\"><table class=\"results\"><thead><tr><th></th>" + "".join(f"<th>{esc(PERSONA_WORDS[n])}</th>" for n in names) + "</tr></thead><tbody>"]
    for key, label, private in axes:
        cells = []
        for n in names:
            v = personas[n][key]
            cells.append(esc(v if private else bank["questions"][key]["options"][int(v)]))
        out.append(f"        <tr><td>{esc(label)}{' (private)' if private else ''}</td>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    out.append("      </tbody></table></div>")
    for n in names:
        out.append(f"      <details class=\"prompt variant\"><summary>{esc(PERSONA_WORDS[n].capitalize())} <span class=\"prompt-note\">the card the user is given</span></summary><pre>{esc(personas[n]['card'].rstrip())}</pre></details>")
        out.append(f"      <details class=\"prompt variant\"><summary>{esc(PERSONA_WORDS[n].capitalize())} <span class=\"prompt-note\">what the assistant is told</span></summary><pre>{esc(personas[n]['assistant_block'].rstrip())}</pre></details>")
    out.append("    </details>")
    return "\n".join(out)


VIEW_WORDS = {"external": "external camera", "ego": "first-person view", "detail": "close-up"}
HDS = ROOT / "experiments" / "human_device_simulation"


def short_slot(text, limit=320):
    """A slot's domain for the page: the engine text without its parenthetical lists (contents, current places); a longer list is cut at
    its last separator (comma or middle dot) before the limit and ends in an ellipsis."""
    t = text
    while True:
        t2 = re.sub(r"\s*\([^()]*\)", "", t)
        if t2 == t:
            break
        t = t2
    t = re.sub(r"\s+", " ", t).replace(" ,", ",").strip()
    if len(t) > limit:
        cut = max(t.rfind(", ", 0, limit), t.rfind(" · ", 0, limit))
        if cut < 0:
            cut = t.rfind(" ", 0, limit)
        t = t[:cut].rstrip(" ,·") + ", …"
    return t


def build_action_media(cfg, clips):
    """One clip per action in assets/actions/: the configured view's video copied from the device simulation's page clone, its poster as a
    640-px JPEG; redone only when the source is newer. Returns {action id: (video path, poster path)} relative to the page."""
    src_dir = ROOT / cfg["clip_dir"]
    dst_dir = OUT / "assets" / "actions"
    dst_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    for cid, c in clips.items():
        run = src_dir / cfg["clip_run"].format(id=cid)
        mp4, png = run / f"{c['view']}.mp4", run / f"{c['view']}_poster.png"
        for q in (mp4, png):
            if not q.exists():
                raise FileNotFoundError(f"{q} missing: the clip of {cid} is not in the device simulation's page clone")
        dmp4, djpg = dst_dir / f"{cid}.mp4", dst_dir / f"{cid}.jpg"
        if not dmp4.exists() or dmp4.stat().st_mtime < mp4.stat().st_mtime:
            shutil.copy2(mp4, dmp4)
        if not djpg.exists() or djpg.stat().st_mtime < png.stat().st_mtime:
            ffmpeg("-i", png, "-vf", "scale=640:-2", "-q:v", "4", djpg)
        out[cid] = (f"assets/actions/{dmp4.name}", f"assets/actions/{djpg.name}")
    return out


def action_space_section(ct, recs):
    """The user's vocabulary, collapsed (user request 2026-11-18): the coffee machine's action families in table order, each with the
    device simulation's one-program clip, its sentence forms, what fills each slot and the engine's definition; then the shorthand forms.
    The forms are checked against the list the user prompt carries, so the page cannot drift from what the user was given."""
    from device_video.primitive_clips import load_clips
    cfg = ct["action_space"]
    space = json.loads((ROOT / cfg["space_record"]).read_text())
    clips = {c["id"]: c for c in load_clips(HDS / "config" / "primitive_clips.yaml")}
    fams = {k: f for k, f in space["families"].items() if f["available"]}
    if set(clips) != set(fams):
        raise ValueError(f"clips and available families differ: {sorted(set(clips) ^ set(fams))}")
    listed = [t for f in fams.values() for t in f["templates"]] + [t for a in space["aliases"] for t in a["templates"]]
    base = next(r for r in recs if r["persona"] == ct["prompt_persona"])
    m = re.search(r"state map:\n(.*?)\nYour hands, your grip", base["prompts"]["user_system_template"], re.S)
    in_prompt = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()]
    if in_prompt != listed:
        raise ValueError(f"the action-space record lists {len(listed)} forms, the user prompt {len(in_prompt)}; re-run `semantic space` or check the record")
    media = build_action_media(cfg, clips)
    meanings = cfg["meanings"]                                     # plain-English rewrites of the engine's definitions, one per action
    if set(meanings) != set(fams):
        raise ValueError(f"action_space.meanings must cover exactly the available families; off by {sorted(set(meanings) ^ set(fams))}")
    items = []
    for cid, c in clips.items():
        f = fams[cid]
        forms = "".join(f"<li>{esc(t)}</li>" for t in f["templates"])
        slots = "".join(f"<p class=\"slot\"><b>{esc(sl)}</b> {esc(short_slot(w))}</p>" for sl, w in f["slots"])
        meaning = meanings[cid]
        said = " · ".join(f"“{x}”" for x in c["sentences"])
        setup = (" After " + ", ".join(f"“{x}”" for x in c["before"]) + ".") if c["before"] else ""
        cap = f"<strong>{esc(VIEW_WORDS[c['view']].capitalize())}.</strong> {esc(said)}.{esc(setup)} {esc(c['note'])}"
        mp4, jpg = media[cid]
        items.append(f"<li class=\"action\" id=\"action-{esc(cid)}\"><figure class=\"fig\"><video controls preload=\"none\" playsinline src=\"{mp4}\" poster=\"{jpg}\"></video>"
                     f"<figcaption>{cap}</figcaption></figure><div class=\"action-text\"><h4>{esc(cid.replace('_', ' ').capitalize())}</h4>"
                     f"<ul class=\"forms\">{forms}</ul>{slots}<p class=\"means\">{esc(meaning)}</p></div></li>")
    rows = "".join(f"<tr><td>{'<br>'.join(esc(t) for t in a['templates'])}</td><td>{esc(a['meaning'])}</td></tr>" for a in space["aliases"])
    return "\n".join([
        "  <section class=\"exp-section\">", "    <h2 id=\"action-space\">Action space</h2>",
        *([f"    <aside class=\"note\">{rich(cfg['note'])} <a href=\"{esc(cfg['link'])}\">{esc(cfg['link_text'])}</a></aside>"] if cfg.get("note") else []),   # dropped 2026-11-19 (user request); the keys stay optional
        "    <details class=\"expand\">",
        f"      <summary>{esc(cfg['summary'])}</summary>",                      # no count after the title (user request 2026-11-18)
        f"      <p>{rich(cfg['intro'])}</p>",
        f"      <ul class=\"actions\">{''.join(items)}</ul>",
        f"      <p>{rich(cfg['aliases_intro'])}</p>",
        "      <div class=\"table-wrap\"><table class=\"results\"><thead><tr><th>You can also say</th><th>What it does</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></div>",
        "    </details>", "  </section>"])


def prompts_section(recs, ct):
    base = next(r for r in recs if r["persona"] == ct["prompt_persona"])
    stay = re.search(r'STAY = "([^"]+)"', (EXP / "userloop" / "user_agent.py").read_text()).group(1)
    first_vlm = next(c for c in base["conversation"] if c["speaker"] == "vlm" and c.get("text"))
    first_hum = next(c for c in base["conversation"] if c["speaker"] == "human")
    ml = yaml.safe_load((EXP / "userloop" / "prompts" / "mistake_lines.yaml").read_text())
    mistakes = "\n\n".join(f"{words(FLAG_WORDS, k)}:\n{ml[k] if isinstance(ml[k], str) else yaml.safe_dump(ml[k], allow_unicode=True, sort_keys=False, width=110)}" for k in ("omit_subgoal", "mis_prep") if k in ml)
    items = [
        ("system", "Assistant system prompt", f"as filled for the {PERSONA_WORDS[base['persona']]} persona", base["prompts"]["assistant_system"]),
        ("user", "Assistant message, every call", "template; the 8 frames are attached before it", P.load("assistant_turn")),
        ("response", "Assistant reply", f"tick {first_vlm['t_issue']}, the first line it spoke", json.dumps(first_vlm["vlm_json"], indent=1, ensure_ascii=False)),
        ("system", "User system prompt", f"as filled for the {PERSONA_WORDS[base['persona']]} persona; the slots in braces are filled every turn", base["prompts"]["user_system_template"]),
        ("user", "User message, every turn", "the persona card, then this", stay),
        ("variant", "User body briefing", "appended to the body block every turn", P.load("briefing")),
        ("variant", "User reply block, standard", "skill low or medium", P.load("user_reply_standard")),
        ("variant", "User reply block, creative", "skill high", P.load("user_reply_creative")),
        ("response", "User reply", f"tick {first_hum['t']}, answering the line above", json.dumps(first_hum["human_json"], indent=1, ensure_ascii=False)),
        ("variant", "SYSTEM TASK, belief errors", "injected into the user's context while a scheduled error is live", P.load("system_task_belief")),
        ("variant", "SYSTEM TASK, attention errors", "the variant for errors of attention (left unattended, forgot the next step, repeated a step)", P.load("system_task_attention")),
        ("variant", "SYSTEM TASK reminder", "appended to the user message while the task is live", P.load("system_task_reminder")),
        ("variant", "Mistake lines", "the two scheduled errors of this case", mistakes),
    ]
    out = ["  <section class=\"exp-section\">", "    <h2 id=\"prompts\">Prompts</h2>",
           *([f"    <aside class=\"note\">{esc(ct['prompts_note'])}</aside>"] if ct.get("prompts_note") else []),   # optional (dropped 2026-11-18)
           "    <details class=\"expand\">", f"      <summary>Prompts <span class=\"n\">({len(items)})</span></summary>"]
    for cls, title, note, text in items:
        out.append(f"      <details class=\"prompt {cls}\"><summary>{esc(title)} <span class=\"prompt-note\">{esc(note)}</span></summary><pre>{esc(text.rstrip())}</pre></details>")
    out += ["    </details>", "  </section>"]
    return "\n".join(out)


def results_section(recs, ct):
    st = {r["_name"]: episode_stats(r) for r in recs}
    errs = [e["err"] for e in sorted({i["err"]: i for r in recs for i in r["injections"]}.values(), key=lambda i: i["injected"])]
    for e in ("omit_subgoal", "mis_prep"):
        if e not in errs:
            errs.append(e)

    def err_cell(s, err):
        i = next((i for i in s["injections"] if i["err"] == err), None)
        if i is None:
            return "not fired"
        how = {"block_executed": "the forced steps ran", "block_unexecutable": "could not run", "accepted": "the user accepted"}.get(i.get("released_reason"), i.get("released_reason") or "still live")
        return f"forced at tick {i['injected']}; {how} at {i.get('released', '…')}" + ("; prevented" if i.get("prevented") else "")

    def table(head, rows):
        num = ' class="num"'
        h = "".join(f"<th{num if n else ''}>{esc(t)}</th>" for t, n in head)
        body = "\n".join("          <tr>" + "".join(f"<td{num if n else ''}>{esc(v)}</td>" for v, (_, n) in zip(r, head)) + "</tr>" for r in rows)
        return ["    <div class=\"table-wrap\">", "      <table class=\"results\">", f"        <thead><tr>{h}</tr></thead>", "        <tbody>", body, "        </tbody>", "      </table>", "    </div>"]

    out = ["  <section class=\"exp-section\">", "    <h2 id=\"results\">Results</h2>", f"    <aside class=\"note\">{esc(ct['results_note'])}</aside>"]
    out += table([("User", 0), ("How it ended", 0), ("Ticks (m:ss)", 1), ("Steps done", 1), ("Sub-goals done (of 4)", 1)] + [(words(FLAG_WORDS, e), 0) for e in errs],
                 [[PERSONA_WORDS[r["persona"]], outcome_words(st[r["_name"]]["outcome"], st[r["_name"]]["ticks"], st[r["_name"]]["cap"]), f"{st[r['_name']]['ticks']} ({mmss(st[r['_name']]['ticks'])})",
                   f"{st[r['_name']]['accepted']}" + (f" ({st[r['_name']]['takeover_cmds']} forced)" if st[r["_name"]]["takeover_cmds"] else ""),
                   st[r["_name"]]["subgoals"]] + [err_cell(st[r["_name"]], e) for e in errs] for r in recs])
    readings = ct["results_readings"]
    if len(readings) != 3:
        raise ValueError(f"results_readings must hold one reading per table (3), got {len(readings)}")
    out.append(f"    <p>{rich(readings[0])}</p>")
    out.append(f"    <aside class=\"note\">{esc(ct['dialogue_note'])}</aside>")
    out += table([("User", 0), ("Times the assistant looked", 1), ("Lines it spoke", 1), ("Warnings, by mistake named", 0), ("Named the live mistake", 1)],
                 [[PERSONA_WORDS[r["persona"]], st[r["_name"]]["calls"], st[r["_name"]]["spoken"], ", ".join(f"{words(FLAG_WORDS, k)} ×{v}" for k, v in st[r["_name"]]["flags"].most_common()) or "none",
                   st[r["_name"]]["flags_live"]] for r in recs])
    out.append(f"    <p>{rich(readings[1])}</p>")
    out.append(f"    <aside class=\"note\">{esc(ct['user_note'])}</aside>")
    mv = ("accept", "question_correctness", "reject")
    out += table([("User", 0), ("Times it spoke", 1)] + [(words(MOVE_WORDS, m), 1) for m in mv] + [("other", 1), ("said the assistant was right", 1), ("said it was wrong", 1)],
                 [[PERSONA_WORDS[r["persona"]], st[r["_name"]]["user_turns"]] + [st[r["_name"]]["moves"].get(m, 0) for m in mv]
                  + [sum(v for k, v in st[r["_name"]]["moves"].items() if k and k not in mv), st[r["_name"]]["calls_err"].get("correct", 0), st[r["_name"]]["calls_err"].get("wrong", 0)] for r in recs])
    out.append(f"    <p>{rich(readings[2])}</p>")
    out.append("  </section>")
    return "\n".join(out), st


def phases_from_actions(actions, rules):
    """The task-progress strip: each phase starts at the first finished command matching one of its phrases and ends when that command ends."""
    out = []
    for r in rules:
        hit = next((a for a in actions if a["status"] != "rejected" and any(m.lower() in a["cmd"].lower() for m in r["match"])), None)
        out.append({"name": r["name"], "start_s": hit["start"] if hit else None, "end_s": hit["end"] if hit else None})
    return out


def fetch_output(recs, spec):
    """A verbatim line from a record: {episode, tick, speaker} → the text (and flag / move)."""
    r = next(x for x in recs if x["_name"] == spec["episode"])
    sp = "vlm" if spec["speaker"] == "assistant" else "human"
    c = next(x for x in r["conversation"] if x["speaker"] == sp and x["t"] == spec["tick"] and x.get("text"))
    if sp == "vlm":
        tag = f" [flag: {words(FLAG_WORDS, c['flag'])}]" if c.get("flag") else ""
    else:
        parts = [words(MOVE_WORDS, c.get("move"))] + ([VERDICT_WORDS[c["assistant_error_call"]]] if c.get("assistant_error_call") in VERDICT_WORDS else [])
        tag = f" [{'; '.join(parts)}]"
    return f"{'assistant' if sp == 'vlm' else 'user'} @ tick {c['t']}: {c['text']}{tag}"


def examples_section(recs, ct, media):
    out = ["  <section class=\"exp-section\">", "    <h2 id=\"examples\">Examples</h2>"]
    out.append(f"    <aside class=\"note\">{esc(ct['examples_note'])}</aside>")
    out.append("    <div class=\"media-grid\">")
    for m in media:
        out.append(f"      <figure class=\"fig\"><video controls preload=\"metadata\" src=\"assets/{m['file']}\"></video><figcaption>{esc(m['caption'])}</figcaption></figure>")
    out.append("    </div>")
    demo = ct["demo"]
    data = json.loads((RESULTS / demo["episode"] / "player_data.json").read_text())
    rec = next(r for r in recs if r["_name"] == demo["episode"])
    data.update({"case": "latte", "persona": f"{PERSONA_WORDS.get(data.get('persona'), data.get('persona'))} persona",
                 "outcome": outcome_words(data.get("outcome"), data.get("ticks_total"), data.get("cap"))})
    for i in data.get("injections", []):
        i["reason"] = {"block_executed": "the forced steps ran", "accepted": "the user accepted", "block_unexecutable": "the forced steps could not run"}.get(i.get("reason"), i.get("reason"))
    prev = 0.0
    data["phases"] = []
    for sg in data.get("subgoals", []):
        data["phases"].append({"name": ct["subgoal_names"].get(sg["id"], sg["words"]), "start_s": prev, "done_s": sg.get("true_at_s")})
        if sg.get("true_at_s") is not None:
            prev = sg["true_at_s"]
    data["warnings"] = [{"t_s": round(c["t"] * C.PRESENT_TICK_S, 3), "words": words(FLAG_WORDS, c["flag"])}
                        for c in rec["conversation"] if c["speaker"] == "vlm" and c.get("text") and c.get("flag")]
    if demo.get("player_note"):                                   # dropped 2026-11-18 (user request); the key stays optional
        out.append(f"    <aside class=\"note\">{esc(demo['player_note'])}</aside>")
    out += [f"    <section class=\"sim wide\" id=\"sim\" data-video=\"assets/{demo['clean_name']}\">",
            "      <script type=\"application/json\" class=\"pl-data\">" + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>",
            f"      <div class=\"sim-head\"><h3>{esc(demo['widget_title'])}</h3><p><b>Example task</b>{esc(demo['task'])}</p></div>",
            "      <div class=\"sim-stage\"><video playsinline preload=\"metadata\"></video>"
            "<span class=\"sim-tag left\">First-person</span><span class=\"sim-tag right\">External camera</span><div class=\"sim-play\"></div></div>",
            "      <div class=\"sim-band\">"
            f"<div class=\"sim-line assistant\"><div class=\"who\"><b>Assistant</b>{esc(demo['models']['assistant'])}</div><div class=\"say\"></div></div>"
            f"<div class=\"sim-line user\"><div class=\"who\"><b>User</b>{esc(demo['models']['user'])}</div><div class=\"say\"></div></div></div>",
            "      <div class=\"sim-progress\"><div class=\"row\"><b>Task progress</b><span class=\"sim-legend\">"
            "<span><i class=\"warn\"></i>Assistant warning</span><span><i class=\"mistake\"></i>Planned mistake</span><span class=\"sim-tick\">Tick 0</span></span></div>",
            "        <div class=\"sim-strip\"><div class=\"rail\"></div><div class=\"sim-dots\"></div></div></div>",
            "      <div class=\"sim-controls\"><button class=\"sim-playbtn\" aria-label=\"play\">▶</button><input type=\"range\" min=\"0\" value=\"0\" aria-label=\"position\">"
            "<span class=\"sim-time\">0:00</span><button class=\"sim-full\" aria-label=\"fullscreen\">⛶</button></div>",
            "    </section>"]
    out.append(transcript_section(ct, recs))
    out.append("    <ul class=\"cases\">")
    for c in ct["cases"]:
        outputs = "\n".join(esc(fetch_output(recs, o) if isinstance(o, dict) else o) for o in c["outputs"])
        out.append(f"      <li class=\"case {c['kind']}\"><div class=\"case-title\">{esc(c['title'])}</div><p>{esc(c['text'])}</p><div class=\"output\">{outputs}</div></li>")
    out += ["    </ul>", "  </section>"]
    return "\n".join(out)


def transcript_section(ct, recs):
    """The demo episode's conversation in full, the engine's action log interleaved, our notes beside the lines (user request 2026-11-19:
    the video alone does not show where the talk goes wrong). Every row comes from the record; the scene notes and line notes from content.yaml."""
    cfg = ct["transcript"]
    rec = next(r for r in recs if r["_name"] == cfg["episode"])
    case = yaml.safe_load((EXP / "config" / "cases.yaml").read_text())[rec["case"]]
    rows = []                                                    # (tick, order within the tick, kind, who, html)
    for c in rec["conversation"]:
        if c["speaker"] == "vlm":
            if c.get("text"):
                tag = f' <span class="tag flag">warns: {esc(words(FLAG_WORDS, c["flag"]))}</span>' if c.get("flag") else ""
                rows.append((c["t"], 2, "assistant", "Assistant", esc(c["text"]) + tag))
        else:
            tags = [words(MOVE_WORDS, c["move"])]
            if c.get("assistant_error_call") in VERDICT_WORDS:
                tags.append(VERDICT_WORDS[c["assistant_error_call"]])
            tag = "".join(f' <span class="tag{" wrong" if t.endswith("wrong") else ""}">{esc(t)}</span>' for t in tags)
            text = esc(c["text"]) if c.get("text") else '<span class="silent">says nothing</span>'
            rows.append((c["t"], 3, "user", "User", text + tag))
    commits = {i["committed_at"] for i in rec["injections"] if i.get("committed_at") is not None}
    for a in rec["actions"]:
        forced = a.get("kind") == "takeover"
        span = f' <span class="span">(ticks {a["t_issue"]}–{a["t_done"]})</span>' if a.get("t_done") is not None else ""
        text = f"{'refused: ' if a['status'] == 'rejected' else ''}“{esc(a['cmd'])}”{span}"
        if forced and a["t_issue"] in commits:
            text += " · from here the mistake counts as committed"
        rows.append((a["t_issue"], 1, "forced" if forced else "does", "Forced step" if forced else "User does", text))
    for inj in rec["injections"]:
        ev = case["events"][inj["idx"]]
        block = "; then ".join(f"“{esc(x)}”" for x in inj["dev_block"])
        rows.append((inj["injected"], 0, "event", "Mistake", f"forced, {esc(words(FLAG_WORDS, inj['err']))}: where the plan said “{esc(ev['drop'])}” it now says {block}"))
        if inj.get("released") is not None:
            why = {"accepted": "the user accepted the warning", "block_executed": "the forced steps all ran", "block_unexecutable": "the forced steps could not run"}[inj["released_reason"]]
            tail = f"; prevented, “{esc(ev['drop'])}” is back in the plan" if inj["prevented"] else " after the mistake was committed; it stands"
            rows.append((inj["released"], 4, "event", "Mistake", f"released, {why}{tail}"))
    rows.sort(key=lambda r: (r[0], r[1]))
    notes = {}
    for n in cfg["notes"]:
        key = (n["t"], n["who"])
        if key in notes:
            raise ValueError(f"transcript: two notes for {key}")
        if not any(r[0] == n["t"] and r[2] == n["who"] for r in rows):
            raise ValueError(f"transcript: no {n['who']} row at tick {n['t']} to annotate")
        notes[key] = n["note"]
    scenes = cfg["scenes"]
    if scenes[0]["from"] != 0 or scenes[-1]["to"] < rec["ticks"] or any(scenes[i]["to"] + 1 != scenes[i + 1]["from"] for i in range(len(scenes) - 1)):
        raise ValueError("transcript: scenes must run contiguously from tick 0 to the end of the episode")
    st = episode_stats(rec)
    n_wrong, n_right = st["calls_err"].get("wrong", 0), st["calls_err"].get("correct", 0)
    n_spoke = sum(1 for c in rec["conversation"] if c["speaker"] == "human" and c.get("text"))
    counts = (f"The assistant spoke {st['spoken']} times and flagged {sum(st['flags'].values())} lines as warnings. The user took {st['user_turns']} turns and spoke on "
              f"{n_spoke} of them; it called the assistant wrong {n_wrong} times and right {n_right}.")
    out = [f"    <h3 id=\"transcript\">{esc(cfg['title'])}</h3>", f"    <p>{esc(cfg['intro'])}</p>", f"    <p>{esc(counts)}</p>",
           "    <ul class=\"takeaways\">" + "".join(f"<li>{rich(t)}</li>" for t in cfg["takeaways"]) + "</ul>",
           "    <div class=\"transcript\">",
           "      <div class=\"row head\"><span class=\"t\">tick</span><span class=\"who\">who</span><span class=\"say\">what is said, or done</span><span class=\"remark\">our note</span></div>"]
    for sc in scenes:
        out.append(f"      <section class=\"scene\"><h4>{esc(sc['title'])} <span class=\"n\">ticks {sc['from']}–{sc['to']}</span></h4><p class=\"gist\">{esc(sc['note'])}</p>")
        for t, _, kind, who, html_ in rows:
            if sc["from"] <= t <= sc["to"]:
                note = notes.get((t, kind), "")
                out.append(f"        <div class=\"row {kind}\" data-tick=\"{t}\"><span class=\"t\"><a href=\"#sim\" data-seek-tick=\"{t}\">{t}</a></span>"
                           f"<span class=\"who\">{who}</span><span class=\"say\">{html_}</span><span class=\"remark\">{rich(note)}</span></div>")
        out.append("      </section>")
    out.append("    </div>")
    return "\n".join(out)


# ---------------------------------------------------------------- media
def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-threads", "1", *map(str, args)], check=True)


def build_media(ct, recs):
    """results/<episode>/demo.mp4 via `userloop present` when missing, a 720p page copy, and the clips of content.yaml."""
    from userloop.present import present_episode
    assets = OUT / "assets"; assets.mkdir(parents=True, exist_ok=True)
    media = []
    ep = ct["demo"]["episode"]
    res = RESULTS / ep
    if not (res / "demo.mp4").exists() or ct["demo"].get("rebuild"):
        present_episode(EPISODES_DIR / ep, res, footage=ct["demo"].get("footage", "auto"))
    page_copy = assets / ct["demo"].get("page_name", f"demo-{ep}.mp4")
    ffmpeg("-i", res / "demo.mp4", "-vf", "scale=-2:720", "-c:v", "libx264", "-crf", "28", "-preset", "medium", "-an", "-movflags", "+faststart", page_copy)
    media.append({"file": page_copy.name, "caption": ct["demo"]["caption"]})
    clean = res / "demo_clean.mp4"
    if not clean.exists():
        raise FileNotFoundError(f"{clean} missing: the widget needs the caption-free two-view cut (present_episode writes it when the demo footage exists)")
    ffmpeg("-i", clean, "-c:v", "libx264", "-crf", "27", "-preset", "medium", "-an", "-movflags", "+faststart", assets / ct["demo"]["clean_name"])
    for cl in ct.get("clips", []):
        src = RESULTS / cl["episode"] / "demo.mp4"
        if not src.exists():
            present_episode(EPISODES_DIR / cl["episode"], RESULTS / cl["episode"], footage=cl.get("footage", "auto"))
        t0, t1 = cl["from_tick"] * C.PRESENT_TICK_S, (cl["to_tick"] + 1) * C.PRESENT_TICK_S
        dst = assets / f"clip-{cl['name']}.mp4"
        ffmpeg("-ss", f"{t0:.2f}", "-i", src, "-t", f"{t1 - t0:.2f}", "-vf", "scale=-2:720", "-c:v", "libx264", "-crf", "28", "-preset", "medium", "-an", "-movflags", "+faststart", dst)
        media.append({"file": dst.name, "caption": cl["caption"]})
    (OUT / "assets" / "media.json").write_text(json.dumps(media, indent=1, ensure_ascii=False))
    return media


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--media", action="store_true", help="rebuild the demo video, its page copy and the clips")
    a = ap.parse_args()
    ct = yaml.safe_load((PAGE_DIR / "content.yaml").read_text())
    recs = [load_episode(e) for e in ct["episodes"]]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "assets").mkdir(exist_ok=True)
    media = build_media(ct, recs) if a.media else json.loads((OUT / "assets" / "media.json").read_text())
    caps = {ct["demo"].get("page_name", f"demo-{ct['demo']['episode']}.mp4"): ct["demo"]["caption"], **{f"clip-{c['name']}.mp4": c["caption"] for c in ct.get("clips", [])}}
    media = [{"file": m["file"], "caption": caps[m["file"]]} for m in media]          # captions always come from content.yaml, never from a stale media.json
    for f in ("player.css", "player.js", "wide.css"):
        shutil.copy2(PAGE_DIR / f, OUT / "assets" / f)
    head, status = header(ct, recs)
    results_html, st = results_section(recs, ct)
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(ct['title'])}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Source+Serif+4:ital,opsz,wght@0,8..60,400..700;1,8..60,400..700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="style.css">
<link rel="stylesheet" href="assets/wide.css">
<link rel="stylesheet" href="assets/player.css">
</head>
<body>
<main class="page">
  <nav class="crumb"><a href="https://jxb1st.github.io/interactive_model_panel/">Interactive Model Experiments</a></nav>

{head}

{motivation(ct)}

{pipeline(ct)}

{settings(ct, recs)}

{action_space_section(ct, recs)}

{prompts_section(recs, ct)}

{results_html}

{examples_section(recs, ct, media)}

  <footer class="page-footer">
    <a href="https://jxb1st.github.io/interactive_model_panel/">Interactive Model Experiments</a>
    <a href="https://jxb1st.github.io/">Home</a>
  </footer>
</main>
<script src="assets/player.js"></script>
</body>
</html>
"""
    (OUT / "index.html").write_text(page)
    manifest = {"slug": "coffee_user_simulation", "title": ct["title"], "date": ct["date"], "status": status, "summary": ct["finding"], "stats": ct["stats"], "tags": ct["tags"]}
    (PAGE_DIR / "manifest_entry.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    words = len(re.sub(r"<[^>]+>", " ", re.sub(r"<(pre|script|svg)[\s\S]*?</\1>", " ", page)).split())
    print(json.dumps({"page": str(OUT / "index.html"), "status": status, "words_outside_prompts_and_figures": words,
                      "episodes": {r["_name"]: {k: st[r["_name"]][k] for k in ("outcome", "ticks", "spoken", "flags_live", "subgoals")} for r in recs}}, default=str))


if __name__ == "__main__":
    main()
