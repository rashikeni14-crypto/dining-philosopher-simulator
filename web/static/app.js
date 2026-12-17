"use strict";

const SVG_NS = "http://www.w3.org/2000/svg";

const STATE_ICONS = {
  THINKING: "\u{1F4AD}",
  HUNGRY: "\u23F3",
  EATING: "\u{1F37D}",
  STARVED: "\u26A0",
};

const STATE_VAR = {
  THINKING: "var(--c-thinking)",
  HUNGRY: "var(--c-hungry)",
  EATING: "var(--c-eating)",
  STARVED: "var(--c-starved)",
};

let latestSnapshot = null;
let configDebounceTimer = null;
let ws = null;
let pollTimer = null;

// Interactive table state (preserved smoothly across 60ms WebSocket updates)
let renderedN = 0;
let selectedTarget = null; // { kind: "phil" | "fork", id: number } | null
let hoveredTarget = null;  // { kind: "phil" | "fork", id: number } | null

function el(tag, attrs = {}, text = null) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  if (text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function svgEl(tag, attrs = {}, text = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  if (text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function announce(message) {
  const region = document.getElementById("polite-announcer");
  if (region) {
    region.textContent = "";
    requestAnimationFrame(() => {
      region.textContent = message;
    });
  }
}

/* ------------------------------------------------------------------
 * Two-state theme toggle (follows system vs explicit opposite override)
 * ------------------------------------------------------------------ */
function initThemeToggle() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  const btn = document.getElementById("theme-toggle");
  const mq = window.matchMedia("(prefers-color-scheme: dark)");

  function getSystemScheme() {
    return mq.matches ? "dark" : "light";
  }

  function applyStoredScheme(value) {
    meta.content = value === "light" || value === "dark" ? value : "light dark";
  }

  btn.addEventListener("click", () => {
    const stored = (() => {
      try {
        return localStorage.getItem("color-scheme");
      } catch (_) {
        return null;
      }
    })();
    const system = getSystemScheme();
    const currentlyRendered = stored === "light" || stored === "dark" ? stored : system;
    const target = currentlyRendered === "dark" ? "light" : "dark";

    try {
      if (target === system) {
        localStorage.removeItem("color-scheme");
        applyStoredScheme("light dark");
      } else {
        localStorage.setItem("color-scheme", target);
        applyStoredScheme(target);
      }
    } catch (_) {
      applyStoredScheme(target);
    }
  });

  window.addEventListener("storage", (e) => {
    if (e.key === "color-scheme") {
      applyStoredScheme(e.newValue);
    }
  });
}

/* ------------------------------------------------------------------
 * API & WebSocket Communication
 * ------------------------------------------------------------------ */
async function postJson(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }
  const snap = await res.json();
  renderSnapshot(snap);
  return snap;
}

function setConnStatus(state, label) {
  const badge = document.getElementById("ws-status");
  const text = document.getElementById("ws-status-text");
  badge.className = `conn-badge conn-${state}`;
  text.textContent = label;
}

function startPollingFallback() {
  if (pollTimer) return;
  pollTimer = setInterval(async () => {
    try {
      const res = await fetch("/api/state");
      if (res.ok) {
        const snap = await res.json();
        renderSnapshot(snap);
      }
    } catch (_) {}
  }, 200);
}

function stopPollingFallback() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const url = `${proto}//${location.host}/ws`;
  setConnStatus("connecting", "Connecting...");

  ws = new WebSocket(url);
  ws.addEventListener("open", () => {
    setConnStatus("live", "Live Stream");
    stopPollingFallback();
  });

  ws.addEventListener("message", (event) => {
    try {
      const snap = JSON.parse(event.data);
      renderSnapshot(snap);
    } catch (_) {}
  });

  ws.addEventListener("close", () => {
    setConnStatus("error", "Reconnecting (Polling)");
    startPollingFallback();
    setTimeout(connectWebSocket, 1500);
  });

  ws.addEventListener("error", () => {
    setConnStatus("error", "Stream Error");
  });
}

/* ------------------------------------------------------------------
 * Geometry & Lock Order Helpers
 * ------------------------------------------------------------------ */
const TABLE_CX = 340;
const TABLE_CY = 275;

function computeGeometry(n) {
  const tableR = 152;
  const plateR = 128;
  const forkR = 104;
  const philR = n >= 8 ? 214 : 204;

  const philCoords = [];
  const plateCoords = [];
  const forkCoords = [];

  for (let i = 0; i < n; i++) {
    const pAngle = (-Math.PI / 2) + (i * 2 * Math.PI) / n;
    philCoords.push({
      x: TABLE_CX + philR * Math.cos(pAngle),
      y: TABLE_CY + philR * Math.sin(pAngle),
      angle: pAngle,
    });
    plateCoords.push({
      x: TABLE_CX + plateR * Math.cos(pAngle),
      y: TABLE_CY + plateR * Math.sin(pAngle),
      angle: pAngle,
    });

    const fAngle = (-Math.PI / 2) + ((i + 0.5) * 2 * Math.PI) / n;
    forkCoords.push({
      x: TABLE_CX + forkR * Math.cos(fAngle),
      y: TABLE_CY + forkR * Math.sin(fAngle),
      angle: fAngle,
    });
  }

  return { tableR, philR, plateR, forkR, philCoords, plateCoords, forkCoords };
}

function getLockOrderLabel(pid, n, mode) {
  const left = pid;
  const right = (pid + 1) % n;
  if (mode === "resource_hierarchy") {
    return pid % 2 === 1
      ? `Odd: F${left} (L) -> F${right} (R)`
      : `Even: F${right} (R) -> F${left} (L)`;
  }
  if (mode === "tanenbaum_monitor") {
    const first = Math.min(left, right);
    const second = Math.max(left, right);
    return `Monitor Guard -> F${first}, F${second}`;
  }
  if (mode === "waiter_semaphore") {
    return `Waiter Permit -> F${left} (L) -> F${right} (R)`;
  }
  return `Naive: F${left} (L) -> F${right} (R)`;
}

function getActiveInspectionTarget() {
  return hoveredTarget || selectedTarget;
}

function setSelection(target) {
  if (
    target &&
    selectedTarget &&
    selectedTarget.kind === target.kind &&
    selectedTarget.id === target.id
  ) {
    selectedTarget = null;
  } else {
    selectedTarget = target;
  }
  document.getElementById("btn-clear-selection").classList.toggle("hidden", !selectedTarget);
  if (latestSnapshot) {
    renderCircularTable(latestSnapshot);
  }
}

/* ------------------------------------------------------------------
 * Persistent SVG Table Scaffold (rebuilt only when N changes)
 * ------------------------------------------------------------------ */
function ensureTableScaffold(n) {
  if (renderedN === n) return;
  renderedN = n;

  if (selectedTarget && selectedTarget.id >= n) {
    selectedTarget = null;
    document.getElementById("btn-clear-selection").classList.add("hidden");
  }
  if (hoveredTarget && hoveredTarget.id >= n) {
    hoveredTarget = null;
  }

  const geom = computeGeometry(n);
  const gBg = document.getElementById("svg-table-bg");
  const gPlates = document.getElementById("svg-plates");
  const gForks = document.getElementById("svg-forks");
  const gPhils = document.getElementById("svg-philosophers");
  const gHub = document.getElementById("svg-center-hub");

  gBg.replaceChildren();
  gPlates.replaceChildren();
  gForks.replaceChildren();
  gPhils.replaceChildren();
  gHub.replaceChildren();

  // Outer rotating ambient sync orbit
  gBg.appendChild(
    svgEl("circle", {
      id: "svg-orbit-ring",
      class: "orbit-ring",
      cx: TABLE_CX,
      cy: TABLE_CY,
      r: geom.philR + 44,
      fill: "none",
      stroke: "var(--border)",
      "stroke-width": "1.5",
      "stroke-dasharray": "6 10",
      opacity: "0.75",
    })
  );

  // Outer chair/seat ring track
  gBg.appendChild(
    svgEl("circle", {
      cx: TABLE_CX,
      cy: TABLE_CY,
      r: geom.philR,
      fill: "none",
      stroke: "var(--border)",
      "stroke-width": "1",
      opacity: "0.45",
    })
  );

  // Main Table Surface
  gBg.appendChild(
    svgEl("circle", {
      id: "svg-main-table",
      cx: TABLE_CX,
      cy: TABLE_CY,
      r: geom.tableR,
      fill: "url(#table-surface-grad)",
      stroke: "var(--border)",
      "stroke-width": "3",
      filter: "url(#node-shadow)",
    })
  );

  // Inner decorative rim
  gBg.appendChild(
    svgEl("circle", {
      cx: TABLE_CX,
      cy: TABLE_CY,
      r: geom.tableR - 12,
      fill: "none",
      stroke: "var(--border)",
      "stroke-dasharray": "3 6",
      "stroke-width": "1",
      opacity: "0.7",
    })
  );

  // Dinner plates per philosopher
  for (let i = 0; i < n; i++) {
    const pt = geom.plateCoords[i];
    const plateG = svgEl("g", {
      id: `plate-node-${i}`,
      transform: `translate(${pt.x.toFixed(1)}, ${pt.y.toFixed(1)})`,
    });
    plateG.appendChild(
      svgEl("circle", {
        class: "plate-outer",
        cx: "0",
        cy: "0",
        r: n >= 8 ? "15" : "18",
        fill: "var(--bg-surface)",
        stroke: "var(--border)",
        "stroke-width": "1.5",
      })
    );
    plateG.appendChild(
      svgEl("circle", {
        class: "plate-inner",
        cx: "0",
        cy: "0",
        r: n >= 8 ? "9" : "11",
        fill: "none",
        stroke: "var(--border)",
        "stroke-width": "1",
        opacity: "0.7",
      })
    );
    plateG.appendChild(
      svgEl(
        "path",
        {
          class: "plate-steam steam-wave",
          d: "M -4 -3 Q -6 -8 -3 -12 M 3 -3 Q 1 -8 4 -12",
          fill: "none",
          stroke: "var(--c-eating)",
          "stroke-width": "1.6",
          "stroke-linecap": "round",
          opacity: "0",
        }
      )
    );
    gPlates.appendChild(plateG);
  }

  // Persistent interactive Fork nodes
  for (let k = 0; k < n; k++) {
    const fRest = geom.forkCoords[k];
    const rotDeg = (fRest.angle * 180) / Math.PI + 90;
    const forkG = svgEl("g", {
      id: `fork-node-${k}`,
      class: "fork-node",
      tabindex: "0",
      role: "button",
      "aria-label": `Fork F${k}`,
      "aria-pressed": "false",
      transform: `translate(${fRest.x.toFixed(1)}, ${fRest.y.toFixed(1)})`,
    });

    // Invisible hit target for easy hover/click
    forkG.appendChild(
      svgEl("circle", {
        cx: "0",
        cy: "0",
        r: "20",
        fill: "transparent",
      })
    );

    // Contention halo pulse
    forkG.appendChild(
      svgEl("circle", {
        class: "fork-pulse contention-pulse",
        cx: "0",
        cy: "0",
        r: "17",
        fill: "none",
        stroke: "var(--c-starved)",
        "stroke-width": "2.4",
        opacity: "0",
      })
    );

    const visual = svgEl("g", { class: "fork-visual" });
    visual.appendChild(
      svgEl("circle", {
        class: "fork-badge-bg",
        cx: "0",
        cy: "0",
        r: "12",
        fill: "var(--bg-surface)",
        stroke: "var(--border)",
        "stroke-width": "1.4",
      })
    );
    const rotWrap = svgEl("g", {
      class: "fork-rot",
      transform: `rotate(${rotDeg.toFixed(1)})`,
    });
    rotWrap.appendChild(
      svgEl("line", {
        class: "fork-stem",
        x1: "0",
        y1: "-3",
        x2: "0",
        y2: "7",
        stroke: "var(--text-muted)",
        "stroke-width": "2",
        "stroke-linecap": "round",
      })
    );
    rotWrap.appendChild(
      svgEl("path", {
        class: "fork-tines",
        d: "M -3.2 -8 L -3.2 -3.5 M 0 -9 L 0 -3.5 M 3.2 -8 L 3.2 -3.5 M -3.2 -3.5 Q 0 -2 3.2 -3.5",
        stroke: "var(--text-muted)",
        "stroke-width": "1.5",
        fill: "none",
        "stroke-linecap": "round",
      })
    );
    visual.appendChild(rotWrap);

    visual.appendChild(
      svgEl(
        "text",
        {
          class: "fork-label",
          x: "0",
          y: "21",
          "text-anchor": "middle",
          "font-size": "9.5",
          "font-weight": "700",
          fill: "var(--text-muted)",
        },
        `F${k}`
      )
    );
    forkG.appendChild(visual);

    forkG.addEventListener("mouseenter", () => {
      hoveredTarget = { kind: "fork", id: k };
      if (latestSnapshot) renderCircularTable(latestSnapshot);
    });
    forkG.addEventListener("mouseleave", () => {
      if (hoveredTarget && hoveredTarget.kind === "fork" && hoveredTarget.id === k) {
        hoveredTarget = null;
        if (latestSnapshot) renderCircularTable(latestSnapshot);
      }
    });
    forkG.addEventListener("click", () => setSelection({ kind: "fork", id: k }));
    forkG.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        setSelection({ kind: "fork", id: k });
      }
    });

    gForks.appendChild(forkG);
  }

  // Persistent interactive Philosopher nodes
  const nodeR = n >= 8 ? 27 : 31;
  const ringR = nodeR + 6;
  const circ = 2 * Math.PI * ringR;

  for (let i = 0; i < n; i++) {
    const pPos = geom.philCoords[i];
    const philG = svgEl("g", {
      id: `phil-node-${i}`,
      class: "phil-node",
      tabindex: "0",
      role: "button",
      "aria-label": `Philosopher P${i}`,
      "aria-pressed": "false",
      transform: `translate(${pPos.x.toFixed(1)}, ${pPos.y.toFixed(1)})`,
    });

    const inner = svgEl("g", { class: "phil-inner" });

    // Focus/selection outer halo
    inner.appendChild(
      svgEl("circle", {
        class: "phil-focus-ring",
        cx: "0",
        cy: "0",
        r: nodeR + 10,
        fill: "none",
        stroke: "var(--brand)",
        "stroke-width": "2.5",
        "stroke-dasharray": "4 3",
      })
    );

    // Track ring behind progress arc
    inner.appendChild(
      svgEl("circle", {
        class: "phil-wait-track",
        cx: "0",
        cy: "0",
        r: ringR,
        fill: "none",
        stroke: "var(--border)",
        "stroke-width": "2.5",
        opacity: "0.35",
      })
    );

    // Wait progress arc
    inner.appendChild(
      svgEl("circle", {
        class: "phil-wait-arc",
        cx: "0",
        cy: "0",
        r: ringR,
        fill: "none",
        stroke: "var(--c-hungry)",
        "stroke-width": "4",
        "stroke-linecap": "round",
        "stroke-dasharray": `0 ${circ.toFixed(1)}`,
        transform: "rotate(-90)",
        opacity: "0",
      })
    );

    // Main seat badge
    inner.appendChild(
      svgEl("circle", {
        class: "phil-body",
        cx: "0",
        cy: "0",
        r: nodeR,
        fill: "var(--bg-surface)",
        stroke: "var(--c-thinking)",
        "stroke-width": "3.5",
        filter: "url(#node-shadow)",
      })
    );

    inner.appendChild(
      svgEl(
        "text",
        {
          class: "phil-icon",
          x: "0",
          y: "-5",
          "text-anchor": "middle",
          "font-size": "15",
        },
        STATE_ICONS.THINKING
      )
    );

    inner.appendChild(
      svgEl(
        "text",
        {
          class: "phil-id-meals",
          x: "0",
          y: "13",
          "text-anchor": "middle",
          "font-size": "11",
          "font-weight": "700",
          fill: "var(--text-main)",
        },
        `P${i} (0)`
      )
    );

    inner.appendChild(
      svgEl(
        "text",
        {
          class: "phil-caption",
          x: "0",
          y: nodeR + 20,
          "text-anchor": "middle",
          "font-size": "11",
          "font-weight": "700",
          fill: "var(--text-muted)",
        },
        `P${i}`
      )
    );

    inner.appendChild(
      svgEl(
        "text",
        {
          class: "phil-order-tag",
          x: "0",
          y: -(nodeR + 13),
          "text-anchor": "middle",
          "font-size": "9.5",
          "font-weight": "700",
          fill: "var(--brand)",
          opacity: "0",
        },
        ""
      )
    );

    philG.appendChild(inner);

    philG.addEventListener("mouseenter", () => {
      hoveredTarget = { kind: "phil", id: i };
      if (latestSnapshot) renderCircularTable(latestSnapshot);
    });
    philG.addEventListener("mouseleave", () => {
      if (hoveredTarget && hoveredTarget.kind === "phil" && hoveredTarget.id === i) {
        hoveredTarget = null;
        if (latestSnapshot) renderCircularTable(latestSnapshot);
      }
    });
    philG.addEventListener("click", () => setSelection({ kind: "phil", id: i }));
    philG.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        setSelection({ kind: "phil", id: i });
      }
    });

    gPhils.appendChild(philG);
  }

  // Center Hub static container
  gHub.appendChild(
    svgEl("circle", {
      id: "hub-disc",
      cx: TABLE_CX,
      cy: TABLE_CY,
      r: "56",
      fill: "url(#hub-grad)",
      stroke: "var(--border)",
      "stroke-width": "2",
      filter: "url(#node-shadow)",
    })
  );
  gHub.appendChild(
    svgEl(
      "text",
      {
        id: "hub-mode",
        x: TABLE_CX,
        y: TABLE_CY - 14,
        "text-anchor": "middle",
        "font-size": "11",
        "font-weight": "800",
        fill: "var(--brand)",
      },
      "MONITOR"
    )
  );
  gHub.appendChild(
    svgEl(
      "text",
      {
        id: "hub-eating",
        x: TABLE_CX,
        y: TABLE_CY + 5,
        "text-anchor": "middle",
        "font-size": "11",
        "font-weight": "600",
        fill: "var(--text-main)",
      },
      "Eating: 0 / 5"
    )
  );
  gHub.appendChild(
    svgEl(
      "text",
      {
        id: "hub-meals",
        x: TABLE_CX,
        y: TABLE_CY + 22,
        "text-anchor": "middle",
        "font-size": "10.5",
        fill: "var(--text-muted)",
      },
      "Meals: 0"
    )
  );
  gHub.appendChild(svgEl("g", { id: "hub-permits" }));
}

/* ------------------------------------------------------------------
 * Per-Frame Dynamic Table Update (preserves DOM identity & CSS motion)
 * ------------------------------------------------------------------ */
function renderCircularTable(snap) {
  const philosophers = snap.philosophers;
  const forks = snap.forks;
  const n = philosophers.length;
  ensureTableScaffold(n);

  const geom = computeGeometry(n);
  const gLines = document.getElementById("svg-ownership-lines");
  const gContention = document.getElementById("svg-contention-lines");
  const gDeadlock = document.getElementById("svg-deadlock-ring");

  gLines.replaceChildren();
  gContention.replaceChildren();
  gDeadlock.replaceChildren();

  const showOrder = document.getElementById("chk-show-order").checked;
  const showWaitArcs = document.getElementById("chk-show-wait-arcs").checked;

  // Main table border & ambient orbit ring state color
  const mainTable = document.getElementById("svg-main-table");
  const orbitRing = document.getElementById("svg-orbit-ring");
  const anyStarved = philosophers.some((p) => p.state === "STARVED");
  const anyContention = forks.some((f) => f.waiting_philosophers.length > 0);

  if (snap.status.deadlock_detected) {
    mainTable.setAttribute("stroke", "var(--c-starved)");
    mainTable.setAttribute("filter", "url(#danger-glow)");
    orbitRing.setAttribute("stroke", "var(--c-starved)");
  } else if (anyStarved || anyContention) {
    mainTable.setAttribute("stroke", "var(--c-hungry)");
    mainTable.setAttribute("filter", "url(#node-shadow)");
    orbitRing.setAttribute("stroke", "var(--c-hungry)");
  } else {
    mainTable.setAttribute("stroke", "var(--border)");
    mainTable.setAttribute("filter", "url(#node-shadow)");
    orbitRing.setAttribute("stroke", "var(--brand)");
  }

  // Circular-Wait Deadlock Ring connecting all N philosophers
  if (snap.status.deadlock_detected) {
    const pts = geom.philCoords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    gDeadlock.appendChild(
      svgEl("polygon", {
        points: pts,
        fill: "none",
        stroke: "var(--c-starved)",
        "stroke-width": "2.5",
        "stroke-dasharray": "8 5",
        class: "wait-flow-line",
        opacity: "0.75",
      })
    );
  }

  // Update Forks & Ownership / Contention Connectors
  forks.forEach((fork, k) => {
    const rest = geom.forkCoords[k];
    let fx = rest.x;
    let fy = rest.y;
    let rotDeg = (rest.angle * 180) / Math.PI + 90;

    const isOwned = fork.owner !== null && fork.owner < n;
    const isContended = fork.waiting_philosophers.length > 0;

    if (isOwned) {
      const pPos = geom.philCoords[fork.owner];
      // Glide fork smoothly beside the owning philosopher's plate without drawing thick sticks
      fx = rest.x + (pPos.x - rest.x) * 0.52;
      fy = rest.y + (pPos.y - rest.y) * 0.52;
      rotDeg = (Math.atan2(pPos.y - fy, pPos.x - fx) * 180) / Math.PI + 90;

      const activeTarget = getActiveInspectionTarget();
      const showSubtleTether =
        activeTarget &&
        ((activeTarget.kind === "phil" && activeTarget.id === fork.owner) ||
          (activeTarget.kind === "fork" && activeTarget.id === k));

      if (showSubtleTether) {
        const ownerColor =
          philosophers[fork.owner].state === "EATING" ? "var(--c-eating)" : "var(--c-hungry)";
        gLines.appendChild(
          svgEl("line", {
            x1: fx.toFixed(1),
            y1: fy.toFixed(1),
            x2: pPos.x.toFixed(1),
            y2: pPos.y.toFixed(1),
            stroke: ownerColor,
            "stroke-width": "1.6",
            "stroke-dasharray": "3 4",
            opacity: "0.65",
          })
        );
      }
    }

    const forkG = document.getElementById(`fork-node-${k}`);
    forkG.setAttribute("transform", `translate(${fx.toFixed(1)}, ${fy.toFixed(1)})`);
    forkG.querySelector(".fork-rot").setAttribute("transform", `rotate(${rotDeg.toFixed(1)})`);

    const forkStroke = isOwned
      ? philosophers[fork.owner].state === "EATING"
        ? "var(--c-eating)"
        : "var(--c-hungry)"
      : isContended
        ? "var(--c-starved)"
        : "var(--text-muted)";

    forkG.querySelector(".fork-badge-bg").setAttribute("stroke", isOwned ? forkStroke : "var(--border)");
    forkG.querySelector(".fork-stem").setAttribute("stroke", forkStroke);
    forkG.querySelector(".fork-tines").setAttribute("stroke", forkStroke);
    forkG.querySelector(".fork-pulse").setAttribute("opacity", isContended ? "1" : "0");
    forkG.setAttribute(
      "aria-label",
      `Fork F${k}, ${isOwned ? `held by P${fork.owner}` : "free"}, ${fork.acquisitions} acquisitions, ${fork.contentions} contentions`
    );

    if (showWaitArcs) {
      fork.waiting_philosophers.forEach((pid) => {
        if (pid < n) {
          const pPos = geom.philCoords[pid];
          gContention.appendChild(
            svgEl("line", {
              class: "wait-flow-line",
              x1: pPos.x.toFixed(1),
              y1: pPos.y.toFixed(1),
              x2: fx.toFixed(1),
              y2: fy.toFixed(1),
              stroke: "var(--c-starved)",
              "stroke-width": "2.4",
              "stroke-dasharray": "6 6",
              "marker-end": "url(#wait-arrow)",
              style: "color: var(--c-starved);",
            })
          );
        }
      });
    }
  });

  // Update Philosophers & Plates
  const dieMs = Math.max(100, snap.config.time_to_die_ms);
  const speed = Math.max(0.1, snap.config.speed);
  const nodeR = n >= 8 ? 27 : 31;
  const ringR = nodeR + 6;
  const circ = 2 * Math.PI * ringR;

  philosophers.forEach((p, i) => {
    const color = STATE_VAR[p.state] || "var(--brand)";
    const philG = document.getElementById(`phil-node-${i}`);
    const body = philG.querySelector(".phil-body");
    const arc = philG.querySelector(".phil-wait-arc");

    body.setAttribute("stroke", color);
    body.setAttribute(
      "filter",
      p.state === "EATING"
        ? "url(#eating-glow)"
        : p.state === "STARVED"
          ? "url(#danger-glow)"
          : "url(#node-shadow)"
    );

    if (p.state === "HUNGRY" || p.state === "STARVED") {
      const simWait = p.current_wait_ms * speed;
      const frac = Math.min(1, simWait / dieMs);
      arc.setAttribute("stroke", color);
      arc.setAttribute("stroke-dasharray", `${(circ * frac).toFixed(1)} ${circ.toFixed(1)}`);
      arc.setAttribute("opacity", "1");
    } else {
      arc.setAttribute("opacity", "0");
    }

    philG.querySelector(".phil-icon").textContent = STATE_ICONS[p.state] || "";
    philG.querySelector(".phil-id-meals").textContent = `P${p.id} (${p.meals_eaten})`;
    philG.querySelector(".phil-caption").textContent = `${p.name} · ${p.state}`;

    const orderTag = philG.querySelector(".phil-order-tag");
    if (showOrder) {
      let shortOrder = `L:F${p.id} R:F${(p.id + 1) % n}`;
      if (snap.config.mode === "resource_hierarchy") {
        shortOrder = p.id % 2 === 1 ? `1:F${p.id} 2:F${(p.id + 1) % n}` : `1:F${(p.id + 1) % n} 2:F${p.id}`;
      } else if (snap.config.mode === "naive_mutex") {
        shortOrder = `1:F${p.id} 2:F${(p.id + 1) % n}`;
      }
      orderTag.textContent = shortOrder;
      orderTag.setAttribute("opacity", "0.95");
    } else {
      orderTag.setAttribute("opacity", "0");
    }

    philG.setAttribute(
      "aria-label",
      `Philosopher P${p.id} ${p.name}, state ${p.state}, ${p.meals_eaten} meals eaten, average wait ${p.avg_wait_ms.toFixed(0)} ms`
    );

    // Dinner Plate visual
    const plateG = document.getElementById(`plate-node-${i}`);
    const plateOuter = plateG.querySelector(".plate-outer");
    const plateInner = plateG.querySelector(".plate-inner");
    const steam = plateG.querySelector(".plate-steam");
    if (p.state === "EATING") {
      plateOuter.setAttribute("stroke", "var(--c-eating)");
      plateOuter.setAttribute("stroke-width", "2.4");
      plateInner.setAttribute("fill", "color-mix(in oklab, var(--c-eating) 35%, transparent)");
      steam.setAttribute("opacity", "0.9");
    } else if (p.state === "STARVED") {
      plateOuter.setAttribute("stroke", "var(--c-starved)");
      plateOuter.setAttribute("stroke-width", "2");
      plateInner.setAttribute("fill", "none");
      steam.setAttribute("opacity", "0");
    } else {
      plateOuter.setAttribute("stroke", "var(--border)");
      plateOuter.setAttribute("stroke-width", "1.5");
      plateInner.setAttribute("fill", "none");
      steam.setAttribute("opacity", "0");
    }
  });

  // Update Center Hub & Semaphore Permit Orbs
  const eatingCount = philosophers.filter((p) => p.state === "EATING").length;
  const modeMeta = snap.modes[snap.config.mode];
  const hubDisc = document.getElementById("hub-disc");
  const hubMode = document.getElementById("hub-mode");
  hubDisc.setAttribute("stroke", snap.status.deadlock_detected ? "var(--c-starved)" : "var(--border)");
  hubMode.setAttribute("fill", snap.status.deadlock_detected ? "var(--c-starved)" : "var(--brand)");
  hubMode.textContent = snap.status.deadlock_detected
    ? "DEADLOCKED"
    : modeMeta.short_label.toUpperCase();
  document.getElementById("hub-eating").textContent = `Eating: ${eatingCount} / ${n}`;
  document.getElementById("hub-meals").textContent = `Meals: ${snap.summary.total_meals}`;

  const permitsG = document.getElementById("hub-permits");
  permitsG.replaceChildren();
  if (snap.config.mode === "waiter_semaphore" && snap.sync_detail) {
    const maxP = snap.sync_detail.waiter_max_permits;
    const freeP = snap.sync_detail.waiter_permits_free;
    for (let idx = 0; idx < maxP; idx++) {
      const a = (-Math.PI / 2) + (idx * 2 * Math.PI) / maxP;
      const ox = TABLE_CX + 67 * Math.cos(a);
      const oy = TABLE_CY + 67 * Math.sin(a);
      const isFree = idx < freeP;
      permitsG.appendChild(
        svgEl("circle", {
          cx: ox.toFixed(1),
          cy: oy.toFixed(1),
          r: "4.5",
          fill: isFree ? "var(--c-eating)" : "var(--c-hungry)",
          stroke: "var(--bg-surface)",
          "stroke-width": "1.2",
        })
      );
    }
  }

  updateInteractiveVisuals(snap);
}

/* ------------------------------------------------------------------
 * Interactive Selection, Hover Highlighting, HUD & Inspector Strip
 * ------------------------------------------------------------------ */
function updateInteractiveVisuals(snap) {
  const n = snap.philosophers.length;
  const geom = computeGeometry(n);
  const gNeighbor = document.getElementById("svg-neighbor-links");
  gNeighbor.replaceChildren();

  const target = getActiveInspectionTarget();
  const relatedPhils = new Set();
  const relatedForks = new Set();

  if (target) {
    if (target.kind === "phil" && target.id < n) {
      const pid = target.id;
      const leftF = pid;
      const rightF = (pid + 1) % n;
      const leftNb = (pid - 1 + n) % n;
      const rightNb = (pid + 1) % n;

      relatedPhils.add(pid);
      relatedPhils.add(leftNb);
      relatedPhils.add(rightNb);
      relatedForks.add(leftF);
      relatedForks.add(rightF);

      const pPos = geom.philCoords[pid];
      [leftNb, rightNb].forEach((nb) => {
        const nbPos = geom.philCoords[nb];
        gNeighbor.appendChild(
          svgEl("line", {
            x1: pPos.x.toFixed(1),
            y1: pPos.y.toFixed(1),
            x2: nbPos.x.toFixed(1),
            y2: nbPos.y.toFixed(1),
            stroke: "var(--brand)",
            "stroke-width": "2",
            "stroke-dasharray": "4 4",
            opacity: "0.7",
          })
        );
      });
    } else if (target.kind === "fork" && target.id < n) {
      const fid = target.id;
      const pLeft = fid;
      const pRight = (fid + 1) % n;
      relatedForks.add(fid);
      relatedPhils.add(pLeft);
      relatedPhils.add(pRight);
    }
  }

  for (let i = 0; i < n; i++) {
    const philG = document.getElementById(`phil-node-${i}`);
    const forkG = document.getElementById(`fork-node-${i}`);
    if (!philG || !forkG) continue;

    const isSelP = selectedTarget && selectedTarget.kind === "phil" && selectedTarget.id === i;
    const isSelF = selectedTarget && selectedTarget.kind === "fork" && selectedTarget.id === i;

    philG.classList.toggle("is-selected", Boolean(isSelP));
    philG.setAttribute("aria-pressed", isSelP ? "true" : "false");
    philG.classList.toggle("is-dimmed", Boolean(target) && !relatedPhils.has(i));

    forkG.classList.toggle("is-selected", Boolean(isSelF));
    forkG.setAttribute("aria-pressed", isSelF ? "true" : "false");
    forkG.classList.toggle("is-dimmed", Boolean(target) && !relatedForks.has(i));
  }

  updateHudAndInspector(snap, target);
}

function updateHudAndInspector(snap, target) {
  const hudTitle = document.getElementById("hud-title");
  const hudDetail = document.getElementById("hud-detail");
  const emptyBox = document.getElementById("inspector-empty");
  const gridBox = document.getElementById("inspector-grid");
  const n = snap.philosophers.length;

  if (!target) {
    hudTitle.textContent = "Hover or click any Philosopher or Fork";
    hudDetail.textContent =
      snap.config.mode === "waiter_semaphore" && snap.sync_detail
        ? `Waiter Semaphore permits free: ${snap.sync_detail.waiter_permits_free} / ${snap.sync_detail.waiter_max_permits}`
        : "Click a node to pin its neighbors, lock acquisition order, and wait timings.";
    emptyBox.classList.remove("hidden");
    gridBox.classList.add("hidden");
    gridBox.replaceChildren();
    return;
  }

  emptyBox.classList.add("hidden");
  gridBox.classList.remove("hidden");
  gridBox.replaceChildren();

  function addInspCell(label, value) {
    const cell = el("div", { class: "insp-cell" });
    cell.appendChild(el("span", { class: "insp-label" }, label));
    cell.appendChild(el("span", { class: "insp-val" }, value));
    gridBox.appendChild(cell);
  }

  if (target.kind === "phil") {
    const p = snap.philosophers[target.id];
    const leftNb = (p.id - 1 + n) % n;
    const rightNb = (p.id + 1) % n;
    const leftFork = p.id;
    const rightFork = (p.id + 1) % n;

    hudTitle.textContent = `P${p.id} · ${p.name} (${p.state})`;
    hudDetail.textContent = `${getLockOrderLabel(p.id, n, snap.config.mode)} | Meals: ${p.meals_eaten}`;

    addInspCell("Selected Thread", `P${p.id} · ${p.name}`);
    addInspCell("State", `${STATE_ICONS[p.state] || ""} ${p.state}`);
    addInspCell("Meals Eaten", String(p.meals_eaten));
    addInspCell("Held Forks", p.held_forks.length ? p.held_forks.map((f) => `F${f}`).join(", ") : "None");
    addInspCell("Waiting On", p.waiting_fork !== null ? `Fork F${p.waiting_fork}` : "Not blocked");
    addInspCell("Avg / Max Wait", `${p.avg_wait_ms.toFixed(1)} / ${p.max_wait_ms.toFixed(1)} ms`);
    addInspCell("Neighbors", `P${leftNb} (L) & P${rightNb} (R)`);
    addInspCell("Adjacent Forks", `F${leftFork} (L) & F${rightFork} (R)`);
  } else {
    const f = snap.forks[target.id];
    const pLeft = f.id;
    const pRight = (f.id + 1) % n;
    const ownerText = f.owner !== null ? `P${f.owner} (${snap.philosophers[f.owner].name})` : "Free";

    hudTitle.textContent = `Fork F${f.id} · ${f.owner !== null ? `Held by P${f.owner}` : "Available"}`;
    hudDetail.textContent = `Shared between P${pLeft} and P${pRight} | Acquisitions: ${f.acquisitions} | Contentions: ${f.contentions}`;

    addInspCell("Selected Resource", `Fork F${f.id} (threading.Lock)`);
    addInspCell("Current Owner", ownerText);
    addInspCell("Adjacent Threads", `P${pLeft} & P${pRight}`);
    addInspCell("Waiting Queue", f.waiting_philosophers.length ? f.waiting_philosophers.map((id) => `P${id}`).join(", ") : "Empty");
    addInspCell("Acquisitions", String(f.acquisitions));
    addInspCell("Lock Contentions", String(f.contentions));
  }
}

/* ------------------------------------------------------------------
 * Telemetry, Charts, Table, Alerts & Log Rendering (XSS-safe textContent)
 * ------------------------------------------------------------------ */
function renderMealsChart(philosophers) {
  const container = document.getElementById("meals-chart");
  container.replaceChildren();
  const maxMeals = Math.max(1, ...philosophers.map((p) => p.meals_eaten));

  philosophers.forEach((p) => {
    const row = el("div", { class: "bar-row" });
    row.appendChild(el("span", { class: "bar-label" }, `P${p.id} ${p.name}`));

    const track = el("div", { class: "bar-track" });
    const pct = Math.round((p.meals_eaten / maxMeals) * 100);
    const fill = el("div", {
      class: "bar-fill",
      style: `width: ${pct}%; background: ${STATE_VAR[p.state] || "var(--brand)"};`,
    });
    track.appendChild(fill);
    row.appendChild(track);

    row.appendChild(el("span", { class: "bar-value" }, String(p.meals_eaten)));
    container.appendChild(row);
  });
}

function renderPhilosopherTable(philosophers) {
  const tbody = document.getElementById("philosopher-tbody");
  tbody.replaceChildren();

  philosophers.forEach((p) => {
    const tr = el("tr");
    tr.appendChild(el("th", { scope: "row" }, `P${p.id} · ${p.name}`));

    const stateCell = el("td");
    const badge = el(
      "span",
      { class: `state-badge state-${p.state}` },
      `${STATE_ICONS[p.state] || ""} ${p.state}`
    );
    stateCell.appendChild(badge);
    tr.appendChild(stateCell);

    tr.appendChild(el("td", {}, String(p.meals_eaten)));
    tr.appendChild(
      el("td", {}, p.held_forks.length ? p.held_forks.map((f) => `F${f}`).join(", ") : "None")
    );
    tr.appendChild(el("td", {}, p.waiting_fork !== null ? `F${p.waiting_fork}` : "-"));
    tr.appendChild(el("td", {}, `${p.current_wait_ms.toFixed(0)} ms`));
    tr.appendChild(el("td", {}, `${p.avg_wait_ms.toFixed(1)} ms`));
    tr.appendChild(el("td", {}, `${p.max_wait_ms.toFixed(1)} ms`));
    tr.appendChild(el("td", {}, String(p.lock_acquisitions)));
    tr.appendChild(el("td", {}, String(p.starvation_count)));
    tbody.appendChild(tr);
  });
}

function syncControlsFromSnapshot(snap) {
  const cfg = snap.config;
  const radio = document.getElementById(`mode-${cfg.mode}`);
  if (radio && !radio.checked) {
    radio.checked = true;
  }

  const modeMeta = snap.modes[cfg.mode];
  document.getElementById("mode-theory-note").textContent =
    `${modeMeta.primitive} — ${modeMeta.summary}`;

  const activeId = document.activeElement ? document.activeElement.id : "";
  if (activeId !== "input-n") {
    document.getElementById("input-n").value = cfg.num_philosophers;
    document.getElementById("val-n").textContent = cfg.num_philosophers;
  }
  if (activeId !== "input-think") {
    document.getElementById("input-think").value = cfg.think_time_ms;
    document.getElementById("val-think").textContent = `${cfg.think_time_ms} ms`;
  }
  if (activeId !== "input-eat") {
    document.getElementById("input-eat").value = cfg.eat_time_ms;
    document.getElementById("val-eat").textContent = `${cfg.eat_time_ms} ms`;
  }
  if (activeId !== "input-die") {
    document.getElementById("input-die").value = cfg.time_to_die_ms;
    document.getElementById("val-die").textContent = `${cfg.time_to_die_ms} ms`;
  }
  if (activeId !== "input-speed") {
    document.getElementById("input-speed").value = cfg.speed;
    document.getElementById("val-speed").textContent = `${Number(cfg.speed).toFixed(2)}x`;
  }

  const pauseBtn = document.getElementById("btn-pause-resume");
  pauseBtn.textContent = snap.status.paused ? "Resume" : "Pause";
}

function renderSnapshot(snap) {
  latestSnapshot = snap;

  document.getElementById("header-student-name").textContent = snap.student.name;
  document.getElementById("header-student-srn").textContent = snap.student.srn;
  document.getElementById("footer-student-name").textContent = snap.student.name;
  document.getElementById("footer-student-srn").textContent = snap.student.srn;
  document.getElementById("footer-course").textContent = snap.student.course;

  const pill = document.getElementById("sim-state-pill");
  if (snap.status.deadlock_detected) {
    pill.textContent = "DEADLOCK DETECTED";
    pill.className = "state-pill state-deadlocked";
  } else if (snap.status.paused) {
    pill.textContent = "PAUSED";
    pill.className = "state-pill state-paused";
  } else {
    pill.textContent = "RUNNING";
    pill.className = "state-pill state-running";
  }
  document.getElementById("sim-elapsed").textContent = `${snap.status.elapsed_s.toFixed(1)}s`;

  const banner = document.getElementById("diagnostic-banner");
  const recoverBtn = document.getElementById("btn-quick-recover");
  if (snap.status.deadlock_detected) {
    banner.classList.remove("hidden");
    document.getElementById("diag-title").textContent = "Circular-Wait Deadlock Detected!";
    const dlAlert = snap.alerts.find((a) => a.kind === "DEADLOCK");
    document.getElementById("diag-message").textContent = dlAlert
      ? dlAlert.message
      : "All philosophers hold 1 fork and are waiting indefinitely.";
    recoverBtn.classList.remove("hidden");
  } else if (snap.alerts.length > 0) {
    const latestAlert = snap.alerts[0];
    banner.classList.remove("hidden");
    document.getElementById("diag-title").textContent = `${latestAlert.kind} Alert`;
    document.getElementById("diag-message").textContent = latestAlert.message;
    recoverBtn.classList.toggle("hidden", snap.config.mode === "tanenbaum_monitor");
  } else {
    banner.classList.add("hidden");
  }

  const sum = snap.summary;
  document.getElementById("kpi-total-meals").textContent = String(sum.total_meals);
  document.getElementById("kpi-throughput").textContent = `${sum.throughput_meals_per_s.toFixed(2)} meals/s`;
  document.getElementById("kpi-avg-wait").textContent = `${sum.avg_wait_ms.toFixed(1)} ms`;
  document.getElementById("kpi-max-wait").textContent = `${sum.max_wait_ms.toFixed(1)} ms`;
  document.getElementById("kpi-locks").textContent = String(sum.lock_acquisitions);
  document.getElementById("kpi-contentions").textContent = `${sum.contentions} contentions`;
  document.getElementById("kpi-fairness").textContent = sum.fairness_index.toFixed(3);
  document.getElementById("kpi-spread").textContent = `Spread: ${sum.min_meals} - ${sum.max_meals} meals`;
  document.getElementById("kpi-safety").textContent = `${snap.status.overlap_violations} Violations`;
  document.getElementById("kpi-incidents").textContent =
    `${snap.status.deadlock_episodes} deadlocks · ${snap.status.starvation_events} starvations`;

  syncControlsFromSnapshot(snap);
  renderCircularTable(snap);
  renderMealsChart(snap.philosophers);
  renderPhilosopherTable(snap.philosophers);
}

/* ------------------------------------------------------------------
 * Event Wiring
 * ------------------------------------------------------------------ */
function wireControls() {
  document.querySelectorAll('input[name="sync-mode"]').forEach((radio) => {
    radio.addEventListener("change", async (e) => {
      const mode = e.target.value;
      await postJson("/api/control", { action: "switch_mode", mode });
      announce(`Switched synchronization mode to ${mode}`);
    });
  });

  document.getElementById("btn-pause-resume").addEventListener("click", async () => {
    const isPaused = latestSnapshot && latestSnapshot.status.paused;
    await postJson("/api/control", { action: isPaused ? "resume" : "pause" });
    announce(isPaused ? "Simulation resumed" : "Simulation paused");
  });

  document.getElementById("btn-step").addEventListener("click", async () => {
    await postJson("/api/control", { action: "step" });
    announce("Stepped simulation by 1 phase");
  });

  document.getElementById("btn-reset").addEventListener("click", async () => {
    await postJson("/api/control", { action: "reset" });
    announce("Simulation reset");
  });

  document.getElementById("btn-force-deadlock").addEventListener("click", async () => {
    await postJson("/api/control", { action: "force_deadlock" });
    announce("Force deadlock triggered in Naive Mutex mode");
  });

  document.getElementById("btn-quick-recover").addEventListener("click", async () => {
    await postJson("/api/control", { action: "switch_mode", mode: "tanenbaum_monitor" });
    announce("Switched to Tanenbaum Monitor to recover from deadlock");
  });

  document.getElementById("chk-show-order").addEventListener("change", () => {
    if (latestSnapshot) renderCircularTable(latestSnapshot);
  });

  document.getElementById("chk-show-wait-arcs").addEventListener("change", () => {
    if (latestSnapshot) renderCircularTable(latestSnapshot);
  });

  document.getElementById("btn-clear-selection").addEventListener("click", () => {
    selectedTarget = null;
    document.getElementById("btn-clear-selection").classList.add("hidden");
    if (latestSnapshot) renderCircularTable(latestSnapshot);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && selectedTarget) {
      selectedTarget = null;
      document.getElementById("btn-clear-selection").classList.add("hidden");
      if (latestSnapshot) renderCircularTable(latestSnapshot);
    }
  });

  function bindSlider(inputId, outputId, formatter, field, transform = Number) {
    const input = document.getElementById(inputId);
    const output = document.getElementById(outputId);

    input.addEventListener("input", () => {
      output.textContent = formatter(input.value);
      clearTimeout(configDebounceTimer);
      configDebounceTimer = setTimeout(() => {
        postJson("/api/config", { [field]: transform(input.value) }).catch(() => {});
      }, 120);
    });
  }

  bindSlider("input-n", "val-n", (v) => v, "num_philosophers", (v) => parseInt(v, 10));
  bindSlider("input-think", "val-think", (v) => `${v} ms`, "think_time_ms", (v) => parseInt(v, 10));
  bindSlider("input-eat", "val-eat", (v) => `${v} ms`, "eat_time_ms", (v) => parseInt(v, 10));
  bindSlider("input-die", "val-die", (v) => `${v} ms`, "time_to_die_ms", (v) => parseInt(v, 10));
  bindSlider("input-speed", "val-speed", (v) => `${Number(v).toFixed(2)}x`, "speed", parseFloat);
}

document.addEventListener("DOMContentLoaded", () => {
  initThemeToggle();
  wireControls();
  fetch("/api/state")
    .then((r) => r.json())
    .then(renderSnapshot)
    .catch(() => {});
  connectWebSocket();
});
