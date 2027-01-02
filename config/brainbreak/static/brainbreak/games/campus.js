// 01. Light Up the Campus: the same rules as brainbreak/catalogue/campus.py, and a board you can tap or use by keyboard.
// Power leaves the solar panel and passes only where two tile edges meet. The server replays every move to judge a win.
(() => {
  const N = 1, E = 2, S = 4, W = 8;
  const STEPS = [[N, 0, -1], [E, 1, 0], [S, 0, 1], [W, -1, 0]];
  const OPP = { 1: S, 2: W, 4: N, 8: E };
  const BASE = { E: N, I: N | S, L: N | E, T: N | E | S, X: 15, O: 0 };
  const SIDE = { 1: "top", 2: "right", 4: "bottom", 8: "left" };
  const NAMES = { E: "end", I: "straight cable", L: "corner cable", T: "T-junction", X: "crossing", O: "empty square" };

  const turn = (mask, times) => { let m = mask; for (let i = 0; i < ((times % 4) + 4) % 4; i++) m = ((m << 1) | (m >> 3)) & 15; return m; };
  const opens = (cell, r) => turn(BASE[cell.t], r);

  function lit(defn, rot) {
    const { w, h, cells } = defn.board;
    const source = cells.findIndex((c) => c.role === "source");
    const seen = new Set([source]); const queue = [source]; const order = [source];
    while (queue.length) {
      const here = queue.shift(); const x = here % w, y = Math.floor(here / w);
      const mask = opens(cells[here], rot[here]);
      for (const [bit, dx, dy] of STEPS) {
        const nx = x + dx, ny = y + dy;
        if (!(mask & bit) || nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
        const there = ny * w + nx;
        if (seen.has(there) || !(opens(cells[there], rot[there]) & OPP[bit])) continue;
        seen.add(there); order.push(there);
        if (cells[there].role !== "building") queue.push(there);
      }
    }
    return order;
  }
  const buildings = (defn) => defn.board.cells.map((c, i) => (c.role === "building" ? i : -1)).filter((i) => i >= 0);

  const game = {
    start: (defn) => defn.board.cells.map((c) => c.r || 0),
    apply(defn, state, move) {
      const cell = defn.board.cells[move];
      if (!cell) throw new Error("That isn't a tile on this board.");
      if (cell.t === "O") throw new Error("That square is empty, so there's nothing to turn.");
      if (cell.f) throw new Error(cell.role === "source" ? "The solar panel is fixed. Turn the tiles around it." : "That tile has a lock, so it can't turn.");
      const next = state.slice(); next[move] = (next[move] + 1) % 4; return next;
    },
    won(defn, state) { const reached = new Set(lit(defn, state)); return buildings(defn).every((i) => reached.has(i)); },
    progress(defn, state) {
      const reached = new Set(lit(defn, state)); const places = buildings(defn);
      const done = places.filter((i) => reached.has(i)).length;
      return { done, of: places.length, text: `${done} of ${places.length} building${places.length === 1 ? "" : "s"} lit` };
    },
    lit,
  };

  // ---- Drawing ---------------------------------------------------------------------------------------------------------
  const svg = (tag, attrs) => { const el = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in attrs) el.setAttribute(k, attrs[k]); return el; };
  const ARM = { 1: [50, 50, 50, 0], 2: [50, 50, 100, 50], 4: [50, 50, 50, 100], 8: [50, 50, 0, 50] };

  function describe(defn, state, i, powered) {
    const cell = defn.board.cells[i]; const w = defn.board.w;
    const where = `Row ${Math.floor(i / w) + 1}, column ${(i % w) + 1}`;
    const sides = [N, E, S, W].filter((b) => opens(cell, state[i]) & b).map((b) => SIDE[b]);
    if (cell.role === "source") return `${where}: solar panel, fixed, cable leaves on the ${sides.join(" and ")}.`;
    if (cell.role === "building") return `${where}: ${cell.name}, ${powered ? "lit" : "not lit yet"}, socket on the ${sides[0]}${cell.f ? ", fixed" : ". Tap to turn"}.`;
    if (cell.t === "O") return `${where}: empty square.`;
    return `${where}: ${NAMES[cell.t]} joining ${sides.join(", ")}${powered ? ", powered" : ""}${cell.f ? ", locked" : ". Tap to turn"}.`;
  }

  function tileArt(cell, rotation, powered) {
    const root = svg("svg", { viewBox: "0 0 100 100", "aria-hidden": "true", class: "bb-tile-art" });
    const spin = svg("g", { class: "bb-spin", style: `transform: rotate(${rotation * 90}deg)` });
    if (cell.t !== "O") {
      for (const bit of [N, E, S, W]) {
        if (!(BASE[cell.t] & bit)) continue;
        const [x1, y1, x2, y2] = ARM[bit];
        spin.appendChild(svg("line", { x1, y1, x2, y2, class: powered ? "bb-wire on" : "bb-wire" }));
      }
      if (!cell.role) spin.appendChild(svg("circle", { cx: 50, cy: 50, r: powered ? 11 : 8, class: powered ? "bb-node on" : "bb-node" }));
    }
    root.appendChild(spin);
    if (cell.role === "source") {
      const panel = svg("g", { class: "bb-panel" });
      panel.appendChild(svg("rect", { x: 24, y: 28, width: 52, height: 40, rx: 5 }));
      for (let c = 0; c < 3; c++) for (let r = 0; r < 2; r++) panel.appendChild(svg("rect", { x: 29 + c * 15.5, y: 33 + r * 16.5, width: 12, height: 13, rx: 2, class: "cellp" }));
      panel.appendChild(svg("rect", { x: 46, y: 68, width: 8, height: 10, class: "bb-post" }));
      root.appendChild(panel);
    } else if (cell.role === "building") {
      const house = svg("g", { class: powered ? "bb-house lit" : "bb-house" });
      house.appendChild(svg("path", { d: "M24 50 L50 28 L76 50 Z", class: "roof" }));
      house.appendChild(svg("rect", { x: 30, y: 49, width: 40, height: 28, rx: 3, class: "wall" }));
      house.appendChild(svg("rect", { x: 36, y: 55, width: 10, height: 9, rx: 1.5, class: "win" }));
      house.appendChild(svg("rect", { x: 54, y: 55, width: 10, height: 9, rx: 1.5, class: "win" }));
      if (powered) for (const [x1, y1, x2, y2] of [[50, 20, 50, 12], [30, 26, 24, 20], [70, 26, 76, 20]]) house.appendChild(svg("line", { x1, y1, x2, y2, class: "ray" }));
      root.appendChild(house);
    }
    if (cell.f && cell.role !== "source") {
      const lock = svg("g", { class: "bb-lock" });
      lock.appendChild(svg("rect", { x: 70, y: 74, width: 20, height: 16, rx: 3 }));
      lock.appendChild(svg("path", { d: "M74 74 v-5 a6 6 0 0 1 12 0 v5", fill: "none" }));
      root.appendChild(lock);
    }
    return root;
  }

  game.render = function render(host, defn, state, opts) {
    const { w, h, cells } = defn.board;
    const reached = new Set(lit(defn, state));
    let grid = host.querySelector(".bb-grid");
    if (!grid) {
      grid = document.createElement("div");
      grid.className = "bb-grid"; grid.setAttribute("role", "grid"); grid.setAttribute("aria-label", "Campus board");
      grid.style.gridTemplateColumns = `repeat(${w}, minmax(0, 1fr))`;
      host.appendChild(grid);
      grid.addEventListener("keydown", (event) => {
        const at = Number(document.activeElement && document.activeElement.dataset.cell);
        if (Number.isNaN(at)) return;
        const moves = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -w, ArrowDown: w };
        if (!(event.key in moves)) return;
        const to = at + moves[event.key];
        if (to < 0 || to >= cells.length || (event.key === "ArrowLeft" && at % w === 0) || (event.key === "ArrowRight" && at % w === w - 1)) return;
        event.preventDefault(); grid.querySelector(`[data-cell="${to}"]`).focus();
      });
    }
    const focused = document.activeElement && grid.contains(document.activeElement) ? document.activeElement.dataset.cell : null;
    grid.textContent = "";
    for (let y = 0; y < h; y++) {
      const row = document.createElement("div"); row.setAttribute("role", "row"); row.className = "bb-row";
      for (let x = 0; x < w; x++) {
        const i = y * w + x; const cell = cells[i]; const powered = reached.has(i);
        const button = document.createElement("button");
        button.type = "button"; button.dataset.cell = String(i); button.setAttribute("role", "gridcell");
        button.className = `bb-tile${powered ? " on" : ""}${cell.f ? " fixed" : ""}${cell.t === "O" ? " empty" : ""}${cell.role ? " " + cell.role : ""}${opts.hint && opts.hint.includes(i) ? " hinted" : ""}${opts.teach === i ? " teach" : ""}`;
        button.tabIndex = (focused === null ? i === (opts.teach ?? cells.findIndex((c) => !c.f && c.t !== "O")) : String(i) === focused) ? 0 : -1;
        button.setAttribute("aria-label", describe(defn, state, i, powered));
        if (cell.t === "O" || cell.f) button.setAttribute("aria-disabled", "true");
        button.appendChild(tileArt(cell, state[i], powered));
        if (cell.role === "building") { const tag = document.createElement("span"); tag.className = "bb-tag"; tag.textContent = (powered ? "✓ " : "") + cell.name; button.appendChild(tag); }
        button.addEventListener("click", () => opts.move(i));
        row.appendChild(button);
      }
      grid.appendChild(row);
    }
    if (focused !== null) { const again = grid.querySelector(`[data-cell="${focused}"]`); if (again) again.focus(); }
  };

  if (typeof window !== "undefined") { window.BrainBreakGames = window.BrainBreakGames || {}; window.BrainBreakGames.campus = game; }
  if (typeof module !== "undefined") module.exports = game;
})();
