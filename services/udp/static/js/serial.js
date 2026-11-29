(() => {
  const el = document.getElementById("serial");
  const filterEl = document.getElementById("filter");
  const autoEl = document.getElementById("autoscroll");
  const conn = document.getElementById("conn");
  let paused = false;
  let lines = 0;
  const MAX_LINES = 1500;

  function append(cls, text) {
    if (paused) return;
    const f = (filterEl.value || "").trim().toLowerCase();
    if (f && !text.toLowerCase().includes(f)) return;
    const span = document.createElement("div");
    span.className = cls;
    span.textContent = text;
    el.appendChild(span);
    lines += 1;
    while (lines > MAX_LINES && el.firstChild) {
      el.removeChild(el.firstChild);
      lines -= 1;
    }
    if (autoEl.checked) el.scrollTop = el.scrollHeight;
  }

  function fmt(ev) {
    if (ev.type === "rx") {
      return `[${ev.ts}] RX ${ev.client_ip}:${ev.client_port} [${ev.prefix}] ${ev.cleaned}`;
    }
    if (ev.type === "tx") {
      return `[${ev.ts}] TX [${ev.prefix}] ${ev.status} — ${ev.detail || ""}`;
    }
    if (ev.type === "drop") {
      return `[${ev.ts}] DROP ${ev.client || ""} ${ev.message || ""}`;
    }
    if (ev.type === "system" || ev.type === "hello") {
      return `[${ev.ts || ""}] SYS ${ev.message || ""}`;
    }
    return null;
  }

  function clsFor(ev) {
    if (ev.type === "rx") return "line-rx";
    if (ev.type === "tx") return ev.status === "error" || ev.status === "unclassified" ? "line-err" : "line-tx";
    if (ev.type === "drop") return "line-err";
    return "line-sys";
  }

  // historial inicial
  fetch("/api/frames?limit=80")
    .then((r) => r.json())
    .then((rows) => {
      rows.forEach((row) => {
        const text = `[${row.ts}] ${row.status} [${row.prefix || ""}] ${row.cleaned || row.raw || ""} ${row.detail || ""}`;
        append(row.status === "error" ? "line-err" : "line-sys", text);
      });
    })
    .catch(() => {});

  function connectSSE() {
    const es = new EventSource("/api/serial/stream");
    es.onopen = () => {
      conn.textContent = "EN VIVO";
      conn.className = "badge on";
    };
    es.onerror = () => {
      conn.textContent = "RECONECTANDO";
      conn.className = "badge off";
    };
    es.onmessage = (msg) => {
      try {
        const ev = JSON.parse(msg.data);
        if (ev.type === "ping") return;
        const text = fmt(ev);
        if (text) append(clsFor(ev), text);
      } catch (_) {}
    };
  }
  connectSSE();

  async function refreshStats() {
    try {
      const r = await fetch("/api/status");
      const s = await r.json();
      document.getElementById("st-running").textContent = s.running ? "UP" : "DOWN";
      document.getElementById("st-bind").textContent = s.udp_bind;
      document.getElementById("st-queue").textContent = `${s.queued}/${s.queue_max} (${s.queue_pct}%)`;
      document.getElementById("st-rx").textContent = s.received;
      document.getElementById("st-ok").textContent = s.sent_ok;
      document.getElementById("st-fail").textContent = s.sent_fail;
      document.getElementById("st-drop").textContent = s.dropped;
    } catch (_) {}
  }
  refreshStats();
  setInterval(refreshStats, 2000);

  document.getElementById("btn-pause").onclick = () => {
    paused = !paused;
    document.getElementById("btn-pause").textContent = paused ? "Reanudar" : "Pausar";
  };
  document.getElementById("btn-clear").onclick = () => {
    el.innerHTML = "";
    lines = 0;
  };
  document.getElementById("btn-clear-db").onclick = async () => {
    if (!confirm("¿Borrar historial en base de datos?")) return;
    await fetch("/api/frames/clear", { method: "POST" });
    el.innerHTML = "";
    lines = 0;
  };
  document.getElementById("btn-restart").onclick = async () => {
    const full = confirm(
      "¿Reiniciar el CONTENEDOR UDP (Docker)?\nAceptar = contenedor completo.\nCancelar = solo motor UDP in-process."
    );
    if (full) {
      const token = prompt("X-Restart-Token (o vacío si ya iniciaste sesión)", "Proyecto2026!");
      if (token === null) return;
      const r = await fetch("/api/container/restart", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Restart-Token": token || "",
        },
        body: JSON.stringify({ token: token || "" }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok || !j.ok) alert(j.error || "Error reinicio contenedor");
      else alert("Contenedor reiniciando…");
      return;
    }
    if (!confirm("¿Reiniciar solo el motor UDP ahora?")) return;
    const r = await fetch("/api/service/restart", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "manual UI" }),
    });
    const j = await r.json();
    if (!j.ok) alert(j.error || "Error");
    refreshStats();
  };
})();
