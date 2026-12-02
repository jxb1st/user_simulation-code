"""Build the experiment page of software_use_simulation — page/software_use_simulation/index.html and its assets — from the config
tables (families, procedures, programs, errors, clips), the pipeline figures, the demo records and clips under outputs/, and
page/content.yaml (the prose). Nothing on the page is typed into HTML by hand.

    PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
    PYTHONPATH=experiments/human_device_simulation:experiments/software_use_simulation $PY experiments/software_use_simulation/page/build_site.py
"""
import html
import json
import re
import shutil
import sys
from pathlib import Path

import yaml
from PIL import Image

EXP = Path(__file__).resolve().parents[1]
ROOT = EXP.parents[1]
OUT = ROOT / "page" / "software_use_simulation"
PAGE_DIR = EXP / "page"
FIGS = EXP / "figures"
OUTPUTS = ROOT / "outputs" / "software_use_simulation"
CLIPS, DEMOS = OUTPUTS / "clips", OUTPUTS / "demos"
TEMPLATE = ROOT / "page" / "interactive_model_panel" / "experiment-template"
for p in (str(EXP.parent / "human_device_simulation"), str(EXP), str(EXP / "blender")):
    if p not in sys.path:
        sys.path.insert(0, p)
from swsim import actions, errors as errors_mod, programs                      # noqa: E402
from swsim import clips as clips_mod                                             # noqa: E402
from swsim.constants import PRESENT_TICK_S, TICK_S                               # noqa: E402

TASK_NAMES = {"blender_donut_base": "Make a base donut mesh with icing", "blender_donut_materials": "Assign materials to the donut",
              "blender_donut_fall": "Add a falling animation to the donut", "blender_donut_sprinkles": "Add sprinkles to the icing"}


def esc(s):
    return html.escape(str(s), quote=False)


def rich(s):
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(s))


def mmss(ticks):
    s = int(round(ticks * TICK_S))
    return f"{s // 60}:{s % 60:02d}"


def load_demos():
    out = {}
    for pid in programs.list_programs():
        rec = DEMOS / pid / "record.json"
        out[pid] = json.loads(rec.read_text()) if rec.exists() else None
    return out


def load_clips():
    p = CLIPS / "clips.json"
    if not p.exists():
        return {}
    return {c["id"]: c for c in json.loads(p.read_text())}


# ---------------------------------------------------------------- media
def copy_media(clips, demos):
    assets = OUT / "assets"
    (assets / "actions").mkdir(parents=True, exist_ok=True)
    (assets / "demos").mkdir(parents=True, exist_ok=True)
    media = {"clips": {}, "demos": {}}
    for cid, c in clips.items():
        mp4 = CLIPS / cid / f"{cid}.mp4"
        poster = CLIPS / cid / "poster.png"
        if not (c.get("ok") and mp4.exists()):
            continue
        shutil.copy2(mp4, assets / "actions" / f"{cid}.mp4")
        jpg = None
        if poster.exists():
            im = Image.open(poster).convert("RGB")
            im.resize((640, 360), Image.LANCZOS).save(assets / "actions" / f"{cid}.jpg", quality=80, optimize=True)
            jpg = f"assets/actions/{cid}.jpg"
        media["clips"][cid] = (f"assets/actions/{cid}.mp4", jpg)
    for pid, rec in demos.items():
        mp4 = DEMOS / pid / "demo.mp4"
        if rec and mp4.exists():
            shutil.copy2(mp4, assets / "demos" / f"{pid}.mp4")
            last = DEMOS / pid / "frames" / f"frame_{rec['ticks']:05d}.png"
            jpg = None
            if last.exists():
                Image.open(last).convert("RGB").resize((960, 540), Image.LANCZOS).save(assets / "demos" / f"{pid}.jpg", quality=82, optimize=True)
                jpg = f"assets/demos/{pid}.jpg"
            media["demos"][pid] = (f"assets/demos/{pid}.mp4", jpg)
    for f in PAGE_DIR.glob("static/*.jpg"):
        shutil.copy2(f, assets / f.name)
    media["episodes"] = {}
    (assets / "episodes").mkdir(exist_ok=True)
    for r in load_episodes():
        mp4 = RESULTS / r["_dir"].name / "demo.mp4"                  # the captioned presentation cut (`python -m swsim present`)
        if not mp4.exists():
            raise FileNotFoundError(f"{mp4} missing: run `python -m swsim present` (the page shows the captioned cut, not the raw frames)")
        shutil.copy2(mp4, assets / "episodes" / f"{r['_dir'].name}.mp4")
        last = r["_dir"] / "frames" / f"frame_{r['ticks']:05d}.png"
        jpg = None
        if last.exists():
            Image.open(last).convert("RGB").resize((960, 540), Image.LANCZOS).save(assets / "episodes" / f"{r['_dir'].name}.jpg", quality=82, optimize=True)
            jpg = f"assets/episodes/{r['_dir'].name}.jpg"
        media["episodes"][r["_dir"].name] = (f"assets/episodes/{r['_dir'].name}.mp4", jpg)
    return media


# ---------------------------------------------------------------- sections
def header(ct, n_done, status):
    label = {"completed": "Completed", "in-progress": "In progress"}[status]
    spans = "".join(f"\n      <span>{esc(s)}</span>" for s in ct["header_spans"])
    finding = ct["finding"].replace("{n_done}", str(n_done))
    return f"""  <header class="exp-header">
    <aside class="note">
      <span class="status {status}">{label}</span>
      <time datetime="{ct['date']}">{ct['date_words']}</time>{spans}
    </aside>
    <h1>{esc(ct['title'])}</h1>
    <p class="exp-summary">{esc(finding)}</p>
  </header>""", finding


def motivation(ct):
    out = ["  <section class=\"exp-section\">", "    <h2 id=\"motivation\">Motivation</h2>"]
    out += [f"    <p>{esc(p)}</p>" for p in ct["motivation"]]
    out.append(f"    <aside class=\"note\">{esc(ct['dataset_note'])}</aside>")
    out.append("  </section>")
    return "\n".join(out)


def pipeline(ct):
    figs = json.loads((FIGS / "figures.json").read_text())
    out = ["  <section class=\"exp-section\">", "    <h2 id=\"pipeline\">Pipeline</h2>",
           f"    <aside class=\"note\">{esc(ct['pipeline_note'])}</aside>"]
    for i, f in enumerate(figs["figures"], 1):
        svg = re.sub(r"^<\?xml[^>]*\?>\s*", "", (FIGS / f["file"]).read_text()).strip()
        out += [f"    <details class=\"figure\"{' open' if i == 1 else ''}>", f"      <summary>Figure {i}. {esc(f['title'])}</summary>",
                "      <figure class=\"fig\">", svg, "      </figure>"]
        out += [f"      <p>{esc(p)}</p>" for p in f["description"]]
        out.append("    </details>")
    out.append("  </section>")
    return "\n".join(out)


def settings(ct, fs, procs, progs):
    notes = "".join(f"    <aside class=\"note\">{esc(n)}</aside>\n" for n in ct.get("settings_notes", []))
    rows = []
    for item in ct["settings"]:
        m = re.match(r"\*\*(.+?)\*\*:\s*(.*)", item, re.S)
        rows.append((m.group(1), m.group(2)))
    body = "".join(f"      <dt>{esc(dt)}</dt><dd>{rich(dd)}</dd>\n" for dt, dd in rows)
    trs = []
    for p in progs:
        n_proc = sum(1 for v in p.provenance if v)
        trs.append(f"<tr><td>{esc(TASK_NAMES[p.id])}</td><td>{esc(p.task_source['task'])}</td><td class=\"num\">{esc(p.task_source['sessions'])}</td>"
                   f"<td class=\"num\">{len(p.sentences)}</td><td class=\"num\">{n_proc}</td><td class=\"num\">{len(p.subgoals_raw)}</td></tr>")
    table = ("    <div class=\"table-wrap\"><table class=\"results\"><thead><tr><th>Task</th><th>Dataset task</th><th class=\"num\">Coached sessions</th>"
             "<th class=\"num\">Sentences</th><th class=\"num\">of them from procedures</th><th class=\"num\">Sub-goals</th></tr></thead><tbody>" + "".join(trs) + "</tbody></table></div>")
    return f"  <section class=\"exp-section\">\n    <h2 id=\"settings\">Settings</h2>\n{notes}    <dl class=\"facts\">\n{body}    </dl>\n{table}\n  </section>"


def action_space(ct, fs, procs, media):
    groups = ct["action_groups"]
    listed = [f for g in groups.values() for f in g]
    if sorted(listed) != sorted(x.id for x in fs.families):
        raise ValueError(f"action_groups must list every family once; off by {sorted(set(listed) ^ {x.id for x in fs.families})}")
    specs = {c.id: c for c in clips_mod.clip_specs(fs=fs)}
    out = ["  <section class=\"exp-section\">", "    <h2 id=\"action-space\">Action space</h2>", "    <details class=\"expand\">",
           f"      <summary>The sentences the user can say <span class=\"n\">{len(fs.families)} actions</span></summary>", f"      <p>{rich(ct['action_space_intro'])}</p>"]
    n_clips = 0
    for gname, fams in groups.items():
        out.append(f"      <h4 class=\"group\">{esc(gname)}</h4>\n      <ul class=\"actions\">")
        for fid in fams:
            f = fs.by_id[fid]
            spec = specs.get(fid)
            forms = "".join(f"<li>{esc(t)}</li>" for t in f.templates)
            slots = "".join(f"<p class=\"slot\"><b>{esc(sl)}</b> {esc(fs.slot_text.get(sl, ''))}</p>" for sl in f.slots if sl in fs.slot_text)
            cap = f"“{esc(spec.sentence)}”" if spec else ""
            if spec and spec.before:
                cap += " after " + ", ".join(f"“{esc(b)}”" for b in spec.before) + "."
            mp4, jpg = media["clips"].get(fid, (None, None))
            if mp4:
                n_clips += 1
                fig = f"<figure class=\"fig\"><video controls preload=\"none\" playsinline src=\"{mp4}\"{' poster=' + chr(34) + jpg + chr(34) if jpg else ''}></video><figcaption>{cap}</figcaption></figure>"
            else:
                fig = f"<figure class=\"fig\"><div class=\"noclip\">clip pending</div><figcaption>{cap}</figcaption></figure>"
            out.append(f"        <li class=\"action\" id=\"action-{esc(fid)}\">{fig}<div class=\"action-text\"><h4>{esc(fid.replace('_', ' ').capitalize())}</h4>"
                       f"<ul class=\"forms\">{forms}</ul>{slots}<p class=\"means\">{esc(meaning_words(f.meaning))}</p></div></li>")
        out.append("      </ul>")
    arows = "".join(f"<tr><td>{'<br>'.join(esc(t) for t in a['templates'])}</td><td>{esc(a['meaning'])}</td></tr>" for a in [vars(x) for x in fs.aliases])
    prows = "".join(f"<tr><td>{esc(p.words)}</td><td>{'<br>'.join(esc(s) for s in p.steps)}</td></tr>" for p in procs.values())
    out += ["      <p>Other wordings the parser accepts, and what they stand for:</p>",
            "      <div class=\"table-wrap\"><table class=\"results\"><thead><tr><th>You can also say</th><th>What it does</th></tr></thead>" f"<tbody>{arows}</tbody></table></div>",
            "      <p>Procedures: named lists of primitive sentences a task program can call. They are expanded when the program is loaded; the user never says them.</p>",
            "      <div class=\"table-wrap\"><table class=\"results\"><thead><tr><th>Procedure</th><th>Its sentences</th></tr></thead>" f"<tbody>{prows}</tbody></table></div>",
            "    </details>", "  </section>"]
    return "\n".join(out), n_clips


def subgoal_rows(rec):
    rows = []
    for sg in rec["subgoals"]["subgoals"]:
        ft = sg.get("first_true")
        lt = sg.get("last_true")
        first = f"tick {ft['command']} ({mmss(ft['command'])})" if ft else "never"
        held = "yes" if sg["true_at_end"] else ("no" if lt is None else f"no, last at tick {lt['command']}")
        cls = "ok" if sg["satisfied"] else "bad"
        rows.append(f"<tr class=\"{cls}\"><td>{esc(sg['words'])}</td><td>{first}</td><td>{held}</td></tr>")
    return "".join(rows)


def tasks(ct, progs, demos, procs, media):
    out = ["  <section class=\"exp-section\">", "    <h2 id=\"examples\">Tasks</h2>", f"    <p>{rich(ct['tasks_intro'])}</p>",
           f"    <aside class=\"note\">A tick is {TICK_S} s of simulated time; the videos play at {PRESENT_TICK_S} s per tick. The stand-in user says the next sentence as soon as the previous one has finished; a refused sentence costs no tick.</aside>"]
    n_done = 0
    for p in progs:
        rec = demos.get(p.id)
        out.append(f"    <section class=\"task\" id=\"task-{esc(p.id)}\">")
        out.append(f"      <h3>{esc(TASK_NAMES[p.id])}</h3>")
        out.append(f"      <p class=\"goal\">{esc(p.goal)}</p>")
        mp4, jpg = media["demos"].get(p.id, (None, None))
        if rec and mp4:
            n_ok = sum(1 for a in rec["actions"] if a["status"] == "finished")
            n_fail = sum(1 for a in rec["actions"] if a["status"] in ("failed", "rejected"))
            sg = rec["subgoals"]
            if rec["outcome"] == "done" and sg["success"]:
                n_done += 1
            out.append(f"      <figure class=\"fig wide\"><video controls preload=\"metadata\" src=\"{mp4}\"{' poster=' + chr(34) + jpg + chr(34) if jpg else ''}></video>"
                       f"<figcaption>The whole task, {rec['ticks']} ticks ({mmss(rec['ticks'])} of simulated time): {n_ok} sentences carried out"
                       + (f", {n_fail} refused or failed" if n_fail else "") + f"; {sg['n_satisfied']} of {sg['n_subgoals']} sub-goals hold at the end.</figcaption></figure>")
        else:
            out.append("      <aside class=\"note\">The demo run of this task is pending.</aside>")
        steps = []
        status = {}
        if rec:
            for a in rec["actions"]:
                status.setdefault(a["cmd"], []).append(a)
        for k, (s, prov) in enumerate(zip(p.sentences, p.provenance), 1):
            tag = f" <span class=\"prov\">({esc(procs[prov['proc']].words.format(**prov['args']))}, step {prov['k']} of {prov['n']})</span>" if prov else ""
            st = ""
            if rec and status.get(s):
                a = status[s].pop(0)
                if a["status"] == "finished":
                    st = f" <span class=\"when\">ticks {a['t_issue']}–{a['t_done']}</span>"
                else:
                    st = f" <span class=\"when bad\">{esc(a['status'])}: {esc(a['feedback']['message'])}</span>"
            steps.append(f"<li>{esc(s)}{tag}{st}</li>")
        out.append("      <div class=\"cols\"><div><h4>What the user says, in order</h4><ol class=\"steps\">" + "".join(steps) + "</ol></div>")
        if rec:
            out.append("      <div><h4>Sub-goals</h4><div class=\"table-wrap\"><table class=\"results\"><thead><tr><th>Sub-goal</th><th>First held</th><th>Holds at the end</th></tr></thead>"
                       f"<tbody>{subgoal_rows(rec)}</tbody></table></div></div></div>")
        else:
            out.append("      <div><h4>Sub-goals</h4><ul>" + "".join(f"<li>{esc(sg['words'])}</li>" for sg in p.subgoals_raw) + "</ul></div></div>")
        out.append("    </section>")
    out.append("  </section>")
    return "\n".join(out), n_done


def mistakes(ct, errs):
    rows = []
    for e in errs:
        inj = f"drops “{esc(e.match)}”" if e.kind == "drop" else f"says “{esc(e.replacement)}” instead of “{esc(e.match)}”"
        rows.append(f"<tr><td>{esc(TASK_NAMES[e.program])}</td><td>{esc(e.symptom)}</td><td>“{esc(e.words)}”</td><td>{esc(', '.join(e.sessions))}</td><td>{inj}</td></tr>")
    return "\n".join(["  <section class=\"exp-section\">", "    <h2 id=\"mistakes\">What a novice gets wrong</h2>", f"    <p>{rich(ct['mistakes_intro'])}</p>",
                      "    <div class=\"table-wrap\"><table class=\"results mistakes\"><thead><tr><th>Task</th><th>What goes wrong</th><th>The coach's words</th><th>Sessions</th><th>How it is injected</th></tr></thead>"
                      f"<tbody>{''.join(rows)}</tbody></table></div>", "  </section>"])


EPISODES = OUTPUTS / "episodes"
RESULTS = ROOT / "results" / "software_use_simulation" / "episodes"
PERSONA_WORDS = {"baseline": "baseline", "classic_novice": "novice", "classic_expert": "expert"}
ERR_WORDS = {"mis_prep": "did it the wrong way", "omit_subgoal": "skipped a step", "wrong_order": "wrong order", "repeat_step": "repeated a step",
             "forget_next_step": "lost the plan", "add_foreign": "added something extra", "serve_raw": "used it before it was ready", "leave_unattended": "left it running"}


def load_episodes():
    out = []
    if not EPISODES.exists():
        return out
    for d in sorted(EPISODES.iterdir()):
        rec = d / "record.json"
        if rec.exists():
            r = json.loads(rec.read_text())
            r["_dir"] = d
            out.append(r)
    return out


def episode_stats(rec):
    conv = rec["conversation"]
    spoken = [c for c in conv if c["speaker"] == "vlm" and c.get("text")]
    said = [c for c in conv if c["speaker"] == "human" and c.get("text")]
    live = [(i["injected"], i["released"] if i.get("released") is not None else rec["ticks"], i["err"]) for i in rec["injections"]]
    flags_live = sum(1 for c in spoken if c.get("flag") and any(a <= c["t"] <= b and c["flag"] == e for a, b, e in live))
    flags_after = sum(1 for c in spoken if c.get("flag") and any(c["t"] > b and c["flag"] == e for a, b, e in live))
    return {"spoken": len(spoken), "said": len(said), "flags": sum(1 for c in spoken if c.get("flag")), "flags_live": flags_live, "flags_after": flags_after,
            "prevented": sum(1 for i in rec["injections"] if i.get("prevented")), "fired": len(rec["injections"]),
            "rejected": sum(1 for a in rec["actions"] if a["status"] in ("rejected", "failed")),
            "accepted": sum(1 for a in rec["actions"] if a["status"] == "finished")}


def loop_section(ct, episodes, media):
    if not episodes:
        return ""
    out = ["  <section class=\"exp-section\">", "    <h2 id=\"loop\">The loop</h2>", f"    <p>{rich(ct['loop_intro'])}</p>"]
    out += [f"    <aside class=\"note\">{esc(n)}</aside>" for n in ct.get("loop_notes", [])]
    rows = []
    for r in episodes:
        st = episode_stats(r)
        sg = r["progress"]
        rows.append(f"<tr><td>{esc(TASK_NAMES.get(r['program_id'], r['program_id']))}</td><td>{esc(PERSONA_WORDS.get(r['persona'], r['persona']))}</td>"
                    f"<td>{esc(r['outcome'])}</td><td class=\"num\">{r['ticks']}</td><td class=\"num\">{sg['n_satisfied']}/{sg['n_subgoals']}</td>"
                    f"<td class=\"num\">{st['fired']}</td><td class=\"num\">{st['prevented']}</td><td class=\"num\">{st['spoken']}</td><td class=\"num\">{st['flags']}</td>"
                    f"<td class=\"num\">{st['flags_live']}</td><td class=\"num\">{st['flags_after']}</td><td class=\"num\">{st['said']}</td><td class=\"num\">{st['rejected']}</td></tr>")
    out.append("    <div class=\"table-wrap\"><table class=\"results\"><thead><tr><th>Task</th><th>User</th><th>Outcome</th><th class=\"num\">Ticks</th>"
               "<th class=\"num\">Sub-goals</th><th class=\"num\">Mistakes forced</th><th class=\"num\">Prevented</th><th class=\"num\">Assistant lines</th>"
               "<th class=\"num\">Warnings</th><th class=\"num\">Named the mistake before it ran</th><th class=\"num\">Named it afterwards</th><th class=\"num\">User lines</th><th class=\"num\">Sentences refused or failed</th></tr></thead>"
               f"<tbody>{''.join(rows)}</tbody></table></div>")
    out.append(f"    <aside class=\"note\">{esc(ct['loop_dialogue_note'])}</aside>")
    for r in episodes:
        name = f"{TASK_NAMES.get(r['program_id'], r['program_id'])} · {PERSONA_WORDS.get(r['persona'], r['persona'])} user"
        live = [(i["injected"], i["released"] if i.get("released") is not None else r["ticks"], i["err"], i.get("catalogue")) for i in r["injections"]]
        lines = []
        for i in r["injections"]:
            lines.append((i["injected"], 0, f"<li class=\"event\"><span class=\"t\">{i['injected']}</span> <span class=\"who\">Mistake forced</span> {esc(ERR_WORDS.get(i['err'], i['err']))}: {esc((i.get('catalogue') or '').replace('_', ' '))}</li>"))
            if i.get("released") is not None:
                why = {"accepted": "the user accepted the warning", "block_executed": "the forced steps ran", "block_unexecutable": "the forced steps could not run"}.get(i["released_reason"], i["released_reason"])
                tail = "; prevented" if i.get("prevented") else ("; the mistake stands" if i.get("committed_at") is not None else "")
                lines.append((i["released"], 3, f"<li class=\"event\"><span class=\"t\">{i['released']}</span> <span class=\"who\">Released</span> {esc(why)}{esc(tail)}</li>"))
        for c in r["conversation"]:
            if not c.get("text"):
                continue
            if c["speaker"] == "vlm":
                tag = ""
                if c.get("flag"):
                    names_live = any(a <= c["t"] <= b and c["flag"] == e for a, b, e, _ in live)
                    tag = f" <span class=\"tag{' flag' if names_live else ''}\">warns: {esc(ERR_WORDS.get(c['flag'], c['flag']))}{' — the live mistake' if names_live else ''}</span>"
                lines.append((c["t"], 1, f"<li class=\"assistant\"><span class=\"t\">{c['t']}</span> <span class=\"who\">Assistant</span> {esc(c['text'])}{tag}</li>"))
            else:
                verdict = {"correct": "says the assistant is right", "wrong": "says the assistant is wrong"}.get(c.get("assistant_error_call"), "")
                tag = f" <span class=\"tag\">{esc(verdict)}</span>" if verdict else ""
                lines.append((c["t"], 2, f"<li class=\"user\"><span class=\"t\">{c['t']}</span> <span class=\"who\">User</span> {esc(c['text'])}{tag}</li>"))
        lines.sort(key=lambda x: (x[0], x[1]))
        mp4, jpg = media["episodes"].get(r["_dir"].name, (None, None))
        video = (f"<figure class=\"fig wide\"><video controls preload=\"metadata\" src=\"{mp4}\"{' poster=' + chr(34) + jpg + chr(34) if jpg else ''}></video>"
                 f"<figcaption>{esc(name)}: {esc(r['outcome'])} in {r['ticks']} ticks ({mmss(r['ticks'])}); the video plays at {PRESENT_TICK_S} s per tick.</figcaption></figure>") if mp4 else ""
        n_assist = sum(1 for l in lines if l[1] == 1)
        items = "".join(l[2] for l in lines)
        out.append(f"    <details class=\"expand\"><summary>{esc(name)} <span class=\"n\">{esc(r['outcome'])}, {r['ticks']} ticks, {n_assist} assistant lines</span></summary>"
                   f"{video}<ul class=\"dialogue\">{items}</ul></details>")
    out.append("  </section>")
    return "\n".join(out)


def interfaces(ct):
    return "\n".join(["  <section class=\"exp-section\">", "    <h2 id=\"interfaces\">Interfaces and the record</h2>", *[f"    <p>{rich(p)}</p>" for p in ct["interfaces"]], "  </section>"])


def fill(ct, counts):
    """{n_actions} and friends in the prose come from the config tables, never typed."""
    def sub(v):
        if isinstance(v, str):
            for k, n in counts.items():
                v = v.replace("{" + k + "}", str(n))
            return v
        if isinstance(v, list):
            return [sub(x) for x in v]
        if isinstance(v, dict):
            return {k: sub(x) for k, x in v.items()}
        return v
    return sub(ct)


def meaning_words(m):
    """The table's `precondition → effect` line as a sentence: a leading em dash (no precondition) is dropped."""
    m = str(m).strip()
    if m.startswith("— → "):
        m = m[4:]
    return m[0].upper() + m[1:] if m else m


def main():
    ct = yaml.safe_load((PAGE_DIR / "content.yaml").read_text())
    fs = actions.load_set()
    procs = actions.load_procedures(fs)
    progs = [programs.load_program(pid, fs) for pid in programs.list_programs()]
    errs = errors_mod.load_errors()
    eps = load_episodes()
    stats = {r["_dir"].name: episode_stats(r) for r in eps}
    flagged_after = [r for r in eps if stats[r["_dir"].name]["flags_after"] > 0]
    ct = fill(ct, {"n_actions": len(fs.families), "n_aliases": len(fs.aliases), "n_procs": len(procs), "n_errors": len(errs), "n_episodes": len(eps),
                   "n_won": sum(1 for r in eps if r["outcome"] == "won"), "n_prevented": sum(1 for r in eps if any(i.get("prevented") for i in r["injections"])),
                   "n_flagged_live": sum(1 for r in eps if stats[r["_dir"].name]["flags_live"] > 0), "n_flagged_after": len(flagged_after),
                   "n_recovered": sum(1 for r in flagged_after if r["outcome"] == "won")})
    demos, clips = load_demos(), load_clips()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "assets").mkdir(exist_ok=True)
    media = copy_media(clips, demos)
    shutil.copy2(TEMPLATE / "style.css", OUT / "style.css")
    shutil.copy2(PAGE_DIR / "wide.css", OUT / "assets" / "wide.css")
    tasks_html, n_done = tasks(ct, progs, demos, procs, media)
    status = "completed" if n_done == len(progs) else "in-progress"
    head, finding = header(ct, n_done, status)
    space_html, n_clips = action_space(ct, fs, procs, media)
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
</head>
<body>
<main class="page">
  <nav class="crumb"><a href="https://jxb1st.github.io/interactive_model_panel/">Interactive Model Experiments</a></nav>

{head}

{motivation(ct)}

{pipeline(ct)}

{settings(ct, fs, procs, progs)}

{space_html}

{tasks_html}

{mistakes(ct, errs)}

{loop_section(ct, load_episodes(), media)}

{interfaces(ct)}

  <footer class="page-footer">
    <a href="https://jxb1st.github.io/interactive_model_panel/">Interactive Model Experiments</a>
    <a href="https://jxb1st.github.io/">Home</a>
  </footer>
</main>
</body>
</html>
"""
    (OUT / "index.html").write_text(page)
    manifest = {"slug": ct["slug"], "title": ct["title"], "date": ct["date"], "status": status, "summary": finding, "stats": ct["stats"], "tags": ct["tags"]}
    (PAGE_DIR / "manifest_entry.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    words = len(re.sub(r"<[^>]+>", " ", re.sub(r"<(pre|script|svg)[\s\S]*?</\1>", " ", page)).split())
    print(json.dumps({"page": str(OUT / "index.html"), "status": status, "demos_done": n_done, "clips_on_page": n_clips, "episodes": len(load_episodes()), "words": words}))


if __name__ == "__main__":
    main()
