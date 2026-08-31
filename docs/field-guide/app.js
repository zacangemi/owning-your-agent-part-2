/* ==========================================================================
   When 27B Feels Bigger: A Local Qwen3.8 Agent Field Guide — app.js

   Reads the frozen campaign packet embedded verbatim in index.html
   (inlined from artifact/data.json at build-authoring time) and renders
   every chart as local SVG. No remote dependencies, no libraries.

   Values shown: measured campaign evidence from the frozen packet only.
   The interactive comparison's deltas are COMPUTED from the frozen
   near-empty / full-context rates and are labeled as computed.
   ========================================================================== */
(function () {
  "use strict";

  /* ---------------- Data ---------------- */

  function loadData() {
    var el = document.getElementById("campaign-data");
    if (!el) return null;
    try {
      return JSON.parse(el.textContent);
    } catch (err) {
      return null;
    }
  }

  var D = loadData();
  if (!D || !D.variants) return;

  var V = D.variants;
  var ORDER = ["parent", "mtp1", "mtp2", "mtp3"];
  var LABEL = { parent: "Parent", mtp1: "MTP-1", mtp2: "MTP-2", mtp3: "MTP-3" };
  var VARIANT_COLOR = { parent: "#17263f", mtp1: "#4a6285", mtp2: "#b3762a", mtp3: "#6d809b" };
  var EP = {
    near_empty: { label: "Near-empty", color: "#24395e" },
    full_context: { label: "Full context", color: "#b3762a" }
  };

  function fmt(v, d) {
    return v.toFixed(d);
  }

  /* ---------------- SVG helpers ---------------- */

  var NS = "http://www.w3.org/2000/svg";

  function svgEl(name, attrs, text) {
    var n = document.createElementNS(NS, name);
    for (var k in attrs) {
      if (Object.prototype.hasOwnProperty.call(attrs, k)) {
        n.setAttribute(k, attrs[k]);
      }
    }
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  function ticks(max, count) {
    var out = [];
    for (var i = 0; i <= count; i++) out.push((max * i) / count);
    return out;
  }

  /*
   * cfg: {
   *   groups: [{ label, bars: [{ value, color }] }],
   *   height, max, tickCount, valueFmt, tickFmt, unit,
   *   legend: [{ label, color }] | null,
   *   ariaLabel
   * }
   */
  function groupedBars(containerId, cfg) {
    var container = document.getElementById(containerId);
    if (!container) return;

    var W = 920;
    var H = cfg.height || 260;
    var m = { top: 30, right: 14, bottom: cfg.bottom || 34, left: 62 };
    var iw = W - m.left - m.right;
    var ih = H - m.top - m.bottom;

    if (cfg.ariaLabel) container.setAttribute("aria-label", cfg.ariaLabel);

    var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H, "aria-hidden": "true", focusable: "false" });

    var title = svgEl("title", {}, cfg.ariaLabel || "Chart");
    svg.appendChild(title);

    // unit tag
    if (cfg.unit) {
      svg.appendChild(svgEl("text", { x: 8, y: 16, "font-size": 11, fill: "#6e6555" }, cfg.unit));
    }

    // gridlines + y ticks
    var tk = ticks(cfg.max, cfg.tickCount == null ? 4 : cfg.tickCount);
    for (var t = 0; t < tk.length; t++) {
      var val = tk[t];
      var y = m.top + ih * (1 - val / cfg.max);
      svg.appendChild(svgEl("line", {
        x1: m.left, y1: y, x2: W - m.right, y2: y,
        stroke: t === 0 ? "#c9bda3" : "#e3d9c4",
        "stroke-width": t === 0 ? 1.5 : 1,
        "stroke-dasharray": t === 0 ? "none" : "3 4"
      }));
      svg.appendChild(svgEl("text", {
        x: m.left - 8, y: y + 4, "font-size": 12, fill: "#6e6555", "text-anchor": "end"
      }, cfg.tickFmt(val)));
    }

    // legend
    if (cfg.legend) {
      var lx = W - m.right - 240;
      for (var i = 0; i < cfg.legend.length; i++) {
        var item = cfg.legend[i];
        var ox = lx + i * 130;
        svg.appendChild(svgEl("rect", { x: ox, y: 8, width: 12, height: 12, rx: 2, fill: item.color }));
        svg.appendChild(svgEl("text", { x: ox + 18, y: 18, "font-size": 12, fill: "#5d5546" }, item.label));
      }
    }

    // bars
    var nGroups = cfg.groups.length;
    var groupW = iw / nGroups;
    for (var g = 0; g < nGroups; g++) {
      var grp = cfg.groups[g];
      var center = m.left + groupW * g + groupW / 2;
      var k = grp.bars.length;
      var barW = Math.min((groupW * 0.66) / k, 72);
      var gap = 6;
      var totalW = k * barW + (k - 1) * gap;
      var x0 = center - totalW / 2;

      for (var b = 0; b < k; b++) {
        var bar = grp.bars[b];
        var x = x0 + b * (barW + gap);
        var yv = m.top + ih * (1 - bar.value / cfg.max);
        var h = m.top + ih - yv;
        svg.appendChild(svgEl("rect", {
          x: x, y: yv, width: barW, height: Math.max(h, 1),
          fill: bar.color, rx: 2
        }));
        svg.appendChild(svgEl("text", {
          x: x + barW / 2, y: yv - 6, "font-size": 13, "font-weight": "600",
          fill: "#2a2620", "text-anchor": "middle", "font-family": "Consolas, monospace"
        }, cfg.valueFmt(bar.value)));
      }

      svg.appendChild(svgEl("text", {
        x: center, y: H - m.bottom + 22, "font-size": 14, "font-weight": "700",
        fill: "#17263f", "text-anchor": "middle"
      }, grp.label));
    }

    container.textContent = "";
    container.appendChild(svg);
  }

  /* ---------------- Static charts ---------------- */

  function buildDecode() {
    var groups = ORDER.map(function (key) {
      return {
        label: LABEL[key],
        bars: [
          { value: V[key].decode_tokens_per_second.near_empty, color: EP.near_empty.color },
          { value: V[key].decode_tokens_per_second.full_context, color: EP.full_context.color }
        ]
      };
    });
    groupedBars("chart-decode", {
      groups: groups,
      height: 280,
      max: 80,
      tickCount: 4,
      valueFmt: function (v) { return fmt(v, 2); },
      tickFmt: function (v) { return fmt(v, 0); },
      unit: "tokens/s",
      legend: [
        { label: EP.near_empty.label, color: EP.near_empty.color },
        { label: EP.full_context.label, color: EP.full_context.color }
      ],
      ariaLabel: "Grouped bar chart: decode tokens per second at near-empty and full context. " +
        "Parent 48.27 and 42.94. MTP-1 58.41 and 56.84. MTP-2 69.92 and 56.57. MTP-3 67.47 and 57.76."
    });
  }

  function buildAcceptance() {
    var groups = ["mtp1", "mtp2", "mtp3"].map(function (key) {
      return {
        label: LABEL[key],
        bars: [
          { value: V[key].draft_acceptance_rate.near_empty, color: EP.near_empty.color },
          { value: V[key].draft_acceptance_rate.full_context, color: EP.full_context.color }
        ]
      };
    });
    groupedBars("chart-acceptance", {
      groups: groups,
      height: 260,
      max: 0.8,
      tickCount: 4,
      valueFmt: function (v) { return fmt(v, 3); },
      tickFmt: function (v) { return fmt(v, 1); },
      unit: "acceptance rate",
      legend: [
        { label: EP.near_empty.label, color: EP.near_empty.color },
        { label: EP.full_context.label, color: EP.full_context.color }
      ],
      ariaLabel: "Grouped bar chart: MTP draft acceptance rate. " +
        "MTP-1 0.604 and 0.716. MTP-2 0.576 and 0.524. MTP-3 0.409 and 0.408."
    });
  }

  function buildThermal(id, key, cfg) {
    var groups = ORDER.map(function (k) {
      return { label: LABEL[k], bars: [{ value: V[k][key], color: VARIANT_COLOR[k] }] };
    });
    groupedBars(id, merge({ groups: groups }, cfg));
  }

  function merge(a, b) {
    for (var k in b) {
      if (Object.prototype.hasOwnProperty.call(b, k)) a[k] = b[k];
    }
    return a;
  }

  buildDecode();
  buildAcceptance();

  buildThermal("chart-vram", "peak_vram_mib", {
    height: 240,
    max: 24000,
    tickCount: 4,
    valueFmt: function (v) { return v.toLocaleString("en-US"); },
    tickFmt: function (v) { return v === 0 ? "0" : (v / 1000) + "k"; },
    unit: "MiB (peak VRAM)",
    ariaLabel: "Bar chart of peak VRAM in MiB: Parent 22,407; MTP-1 23,471; MTP-2 23,503; MTP-3 23,487."
  });

  buildThermal("chart-temp", "peak_temperature_c", {
    height: 240,
    max: 70,
    tickCount: 7,
    valueFmt: function (v) { return fmt(v, 0); },
    tickFmt: function (v) { return fmt(v, 0); },
    unit: "°C (peak temperature)",
    ariaLabel: "Bar chart of peak temperature in degrees Celsius: Parent 63; MTP-1 63; MTP-2 64; MTP-3 64."
  });

  buildThermal("chart-power", "peak_power_w", {
    height: 240,
    max: 400,
    tickCount: 4,
    valueFmt: function (v) { return fmt(v, 2); },
    tickFmt: function (v) { return fmt(v, 0); },
    unit: "W (peak power)",
    ariaLabel: "Bar chart of peak power in watts: Parent 349.56; MTP-1 349.22; MTP-2 349.01; MTP-3 349.32."
  });

  /* ---------------- Interactive comparison ---------------- */

  function niceMax(v) {
    var steps = [1, 2, 4, 5, 8, 10, 16, 20, 40, 50, 80, 100, 200, 400];
    for (var i = 0; i < steps.length; i++) {
      if (steps[i] >= v) return steps[i];
    }
    return Math.ceil(v / 100) * 100;
  }

  function renderCompare() {
    var form = document.getElementById("compare-form");
    var selA = document.getElementById("var-a");
    var selB = document.getElementById("var-b");
    var out = document.getElementById("compare-result");
    if (!form || !selA || !selB) return;

    var radios = form.querySelectorAll('input[name="endpoint"]');
    var ep = "near_empty";
    for (var i = 0; i < radios.length; i++) {
      if (radios[i].checked) { ep = radios[i].value; break; }
    }

    var a = selA.value;
    var b = selB.value;
    var va = V[a].decode_tokens_per_second[ep];
    var vb = V[b].decode_tokens_per_second[ep];
    var delta = vb - va;
    var pct = va === 0 ? null : (delta / va) * 100;

    groupedBars("chart-compare", {
      groups: [
        { label: LABEL[a], bars: [{ value: va, color: "#17263f" }] },
        { label: LABEL[b], bars: [{ value: vb, color: "#b3762a" }] }
      ],
      height: 250,
      max: niceMax(Math.max(va, vb) * 1.18),
      tickCount: 4,
      valueFmt: function (v) { return fmt(v, 2); },
      tickFmt: function (v) { return fmt(v, 0); },
      unit: "tokens/s · " + EP[ep].label.toLowerCase(),
      ariaLabel: "Bar chart comparing " + LABEL[a] + " (" + fmt(va, 2) + " t/s) with " +
        LABEL[b] + " (" + fmt(vb, 2) + " t/s) at " + EP[ep].label.toLowerCase() + "."
    });

    if (!out) return;
    var sign = delta >= 0 ? "+" : "";
    var epShort = EP[ep].label.toLowerCase();
    var epNoun = epShort.replace(/ context$/, "") + " context";
    var epLine = epNoun.charAt(0).toUpperCase() + epNoun.slice(1);
    var lines = [];
    lines.push("<strong>" + LABEL[b] + " vs " + LABEL[a] + "</strong> · " + epLine);
    lines.push(
      "<span class='num'>" + fmt(va, 2) + " → " + fmt(vb, 2) + " t/s</span> = " +
      "<span class='num'>" + sign + fmt(delta, 2) + " t/s</span>" +
      (pct !== null ? " <span class='num'>(" + (pct >= 0 ? "+" : "") + fmt(pct, 3) + "%, computed)</span>" : "")
    );

    var mtpKey = a === "parent" ? b : (b === "parent" ? a : null);
    if (mtpKey && ep === "full_context") {
      var frozen = V[mtpKey].endpoint_uplift_vs_parent_percent;
      if (frozen !== null && pct !== null && Math.abs(pct - frozen) < 1e-6) {
        lines.push(
          "Cross-check: computed uplift matches the frozen endpoint uplift over parent for " +
          LABEL[mtpKey] + " (<span class='num'>" + frozen + "%</span>)."
        );
      }
    }
    if (a === b) {
      lines.push("Same variant selected on both sides — delta is zero by definition.");
    }
    out.innerHTML = lines.join("<br>");
  }

  var form = document.getElementById("compare-form");
  if (form) {
    form.addEventListener("change", renderCompare);
    renderCompare();
  }
})();
