"""Writes Export/landmark_editor.html: a local page for correcting head boxes by hand.

  python -I landmark_editor.py

Open the page in a browser (it reads images from Export/Bodies next to it). Drag on an image to draw its head box,
use "no head" for directions where the head is hidden (directions with the animal's own helmet sprites are fixed), then "Save overrides" and put the downloaded
landmark_overrides.json in tools/. Re-run landmarks.py afterwards. Existing overrides are loaded into the page.
"""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with python -I
from select_donors import EXPORT, HERE, ROTS

PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8"><title>Head Box Editor</title>
<style>
 body { background:#2b2b2b; color:#ddd; font:13px sans-serif; margin:12px; }
 .bar { position:sticky; top:0; background:#2b2b2b; padding:6px 0; z-index:1; }
 .row { display:flex; gap:6px; align-items:flex-start; margin:6px 0; border-top:1px solid #444; padding-top:4px; }
 .name { width:190px; } .name b { color:#ff0; } .name small { color:#999; }
 .cell { text-align:center; } canvas { background:#555; cursor:crosshair; display:block; }
 button { margin:2px; } .edited b { color:#6cf; }
</style></head><body>
<div class="bar">
 Group: <select id="group"></select>
 <button id="save">Save overrides</button>
 <span id="count"></span>
 &nbsp; Drag to draw a head box. Orange = guess, green = from helmet sprites, blue = yours.
</div>
<div id="list"></div>
<script>
const DATA = __DATA__;
const ROTS = ["east", "north", "south"];
const C = 192;
const overrides = DATA.overrides;
const colors = { guess: "#f90", sprite: "#0f0", manual: "#4af" };

function current(name, rot) {
  if (DATA.landmarks[name][rot].source === "sprite") return DATA.landmarks[name][rot];
  if (overrides[name] && overrides[name][rot]) return { box: overrides[name][rot].box, source: "manual" };
  return DATA.landmarks[name][rot];
}

function draw(cv, img, name, rot, temp) {
  const g = cv.getContext("2d");
  g.clearRect(0, 0, C, C);
  g.drawImage(img, 0, 0, C, C);
  const e = temp ? { box: temp, source: "manual" } : current(name, rot);
  if (e.box) {
    g.strokeStyle = colors[e.source]; g.lineWidth = 2;
    g.strokeRect(e.box[0] * C, e.box[1] * C, (e.box[2] - e.box[0]) * C, (e.box[3] - e.box[1]) * C);
  } else {
    g.fillStyle = "#f66"; g.fillText("no head", 6, 14);
  }
}

function setOverride(name, rot, box) {
  (overrides[name] = overrides[name] || {})[rot] = { box: box };
  updateCount();
}

function updateCount() {
  let n = 0; for (const k in overrides) n += Object.keys(overrides[k]).length;
  document.getElementById("count").textContent = n + " boxes edited";
}

function render() {
  const group = document.getElementById("group").value;
  const list = document.getElementById("list");
  list.innerHTML = "";
  for (const a of DATA.animals.filter(a => a.group === group)) {
    const row = document.createElement("div");
    row.className = "row" + (overrides[a.name] ? " edited" : "");
    const label = document.createElement("div");
    label.className = "name";
    label.innerHTML = `<b>${a.name}</b><br><small>${a.mod}</small>`;
    row.appendChild(label);
    ROTS.forEach((rot, i) => {
      const cell = document.createElement("div"); cell.className = "cell";
      const cv = document.createElement("canvas"); cv.width = C; cv.height = C;
      const img = new Image(); img.src = "Bodies/" + a.name + "/" + a.files[i];
      img.onload = () => draw(cv, img, a.name, rot);
      let start = null;
      const pos = ev => { const r = cv.getBoundingClientRect(); return [(ev.clientX - r.left) / C, (ev.clientY - r.top) / C]; };
      const boxOf = (p, q) => [Math.min(p[0], q[0]), Math.min(p[1], q[1]), Math.max(p[0], q[0]), Math.max(p[1], q[1])].map(v => Math.round(Math.min(1, Math.max(0, v)) * 1e4) / 1e4);
      const locked = DATA.landmarks[a.name][rot].source === "sprite";  // from the animal's own helmets
      cv.onmousedown = ev => { if (!locked) start = pos(ev); };
      cv.onmousemove = ev => { if (start) draw(cv, img, a.name, rot, boxOf(start, pos(ev))); };
      window.addEventListener("mouseup", ev => {
        if (!start) return;
        const b = boxOf(start, pos(ev)); start = null;
        if (b[2] - b[0] > 0.01 && b[3] - b[1] > 0.01) { setOverride(a.name, rot, b); row.classList.add("edited"); }
        draw(cv, img, a.name, rot);
      });
      const none = document.createElement("button"); none.textContent = "no head";
      none.onclick = () => { setOverride(a.name, rot, null); row.classList.add("edited"); draw(cv, img, a.name, rot); };
      const reset = document.createElement("button"); reset.textContent = "reset";
      reset.onclick = () => { if (overrides[a.name]) { delete overrides[a.name][rot]; if (!Object.keys(overrides[a.name]).length) delete overrides[a.name]; } updateCount(); draw(cv, img, a.name, rot); };
      if (locked) cell.append(cv, document.createTextNode(rot + " (from helmet sprites)"));
      else cell.append(cv, document.createTextNode(rot + " "), none, reset);
      row.appendChild(cell);
    });
    list.appendChild(row);
  }
}

document.getElementById("save").onclick = () => {
  const blob = new Blob([JSON.stringify(overrides, null, 1)], { type: "application/json" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob); link.download = "landmark_overrides.json"; link.click();
};
const sel = document.getElementById("group");
for (const g of [...new Set(DATA.animals.map(a => a.group))]) sel.add(new Option(g, g));
sel.onchange = render;
updateCount(); render();
</script></body></html>
"""


def main():
    animals = {a["defName"]: a for a in json.load(open(os.path.join(EXPORT, "manifest.json")))["animals"] if a["graphics"]}
    donors_json = json.load(open(os.path.join(HERE, "donors.json")))
    landmarks = json.load(open(os.path.join(HERE, "landmarks.json")))
    op = os.path.join(HERE, "landmark_overrides.json")
    overrides = json.load(open(op)) if os.path.isfile(op) else {}
    rows = []
    for name in sorted(donors_json, key=lambda n: (donors_json[n]["group"], n)):
        files = animals[name]["graphics"][0]["files"]
        rows.append({"name": name, "group": donors_json[name]["group"], "mod": animals[name]["mod"],
                     "files": [next(f for f in files if f.endswith(f"_{rot}.png")) for rot in ROTS]})
    data = {"animals": rows, "landmarks": {n: landmarks[n] for n in donors_json}, "overrides": overrides}
    out = os.path.join(EXPORT, "landmark_editor.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(PAGE.replace("__DATA__", json.dumps(data)))
    print(os.path.abspath(out))


if __name__ == "__main__":
    main()
