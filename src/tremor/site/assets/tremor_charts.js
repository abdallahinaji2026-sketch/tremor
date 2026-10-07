/**
 * TremorCharts — framework-free SVG chart renderer and page controllers for
 * the static chart pages (GP, COMP, G, GPO). Depends on `tremor_math.js`
 * (window.TremorMath) and the embedded price payload (window.TREMOR_PRICES).
 *
 * Rendering is pure DOM/SVG: every user-visible label is built with
 * `textContent`, never innerHTML, so formulas and tickers cannot inject markup.
 * No framework, no backend, no external requests: the payload is embedded at
 * build time and everything recomputes client-side from it.
 */
(function (root) {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var W = 960;
  var DAY = 24 * 60 * 60 * 1000;

  var COLORS = ["#5E6AD2", "#F5B84C", "#4FB3A8", "#E5484D", "#9D7BDF", "#5EB3E5", "#B6C2D9"];
  var UP = "#4FB3A8";
  var DOWN = "#E5484D";
  var GRID = "rgba(255,255,255,.06)";
  var AXIS = "#8A8F98";
  var MONO = "ui-monospace, SFMono-Regular, Menlo, monospace";

  var $ = function (id) { return root.document.getElementById(id); };

  // ------------------------------------------------------------- formatting

  function fmtPrice(v) {
    if (v === null || v === undefined) return "\u2014";
    var r = Math.abs(v) >= 100 ? v.toFixed(1) : v.toFixed(2);
    return r.replace(/\.0+$/, "").replace(/(\.\d)0$/, "$1");
  }

  function fmtVol(v) {
    if (v === null || v === undefined) return "\u2014";
    if (v >= 1e9) return (v / 1e9).toFixed(2) + "B";
    if (v >= 1e6) return (v / 1e6).toFixed(2) + "M";
    if (v >= 1e3) return (v / 1e3).toFixed(1) + "K";
    return String(Math.round(v));
  }

  function fmtPct(v) {
    if (v === null || v === undefined) return "\u2014";
    var s = v >= 0 ? "+" : "";
    return s + v.toFixed(1) + "%";
  }

  function xDateLabel(dates, i, spanDays) {
    var d = dates[i];
    if (!d) return "";
    if (spanDays > 400) return d.slice(0, 7);
    return d.slice(0, 10);
  }

  // ------------------------------------------------------------ svg helpers

  function el(name, attrs) {
    var node = root.document.createElementNS(SVG_NS, name);
    for (var k in attrs) if (Object.prototype.hasOwnProperty.call(attrs, k)) {
      node.setAttribute(k, attrs[k]);
    }
    return node;
  }

  function niceStep(span) {
    if (!isFinite(span) || span <= 0) return 1;
    var raw = span / 5;
    var mag = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10));
    var norm = raw / mag;
    var step;
    if (norm < 1.5) step = 1;
    else if (norm < 3.5) step = 2;
    else if (norm < 7.5) step = 5;
    else step = 10;
    return step * mag;
  }

  function sliceArr(arr, i0, i1) {
    var out = [];
    for (var i = i0; i <= i1; i++) out.push(arr[i]);
    return out;
  }

  function firstNonNull(values) {
    for (var i = 0; i < values.length; i++) if (values[i] !== null && values[i] !== undefined) return i;
    return -1;
  }

  function indexForDate(dates, target, fallback) {
    if (!target) return fallback;
    var lo = 0, hi = dates.length - 1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (dates[mid] < target) lo = mid + 1;
      else hi = mid - 1;
    }
    if (lo < 0) lo = 0;
    if (lo >= dates.length) lo = dates.length - 1;
    if (dates[lo] > target && lo > 0) lo -= 1;
    return lo;
  }

  // -------------------------------------------------------------- rendering

  /**
   * renderChart(host, spec, readout, readoutDates)
   * spec: { dates:[iso], i0, i1, panes:[
   *   { key, height, yFmt, series:[
   *     { kind:'line', label, color, values }
   *     |{kind:'band', label, color, upper, lower}
   *     |{kind:'candles', label, open, high, low, close, up, down}
   *     |{kind:'bars', label, color, values} ], baseline:true|false }
   * ], spanDays }
   */
  function renderChart(host, spec, readout, readoutDates) {
    // Remove only the previous SVG: the legend container is also a child of
    // `host` and must survive redraws.
    var prevSvg = host ? host.querySelector("svg") : null;
    if (prevSvg) host.removeChild(prevSvg);
    var dates = spec.dates;
    var i0 = spec.i0, i1 = spec.i1;
    var n = i1 - i0 + 1;

    var margin = { l: 58, r: 14, t: 14, b: 26 };
    var gap = 12;
    var heights = [], total = margin.t + margin.b;
    for (var p = 0; p < spec.panes.length; p++) {
      heights.push(spec.panes[p].height);
      total += heights[p] + (p < spec.panes.length - 1 ? gap : 0);
    }
    var plotW = W - margin.l - margin.r;
    var axisH = {};

    var svg = el("svg", { width: W, height: total, viewBox: "0 0 " + W + " " + total, "aria-label": "chart of " + (spec.title || "series") });
    host.appendChild(svg);

    var xFor = new Array(n);
    for (var i = 0; i < n; i++) xFor[i] = margin.l + (plotW * i) / (n - 1 || 1);

    // per-pane y ranges
    var ranges = [];
    for (p = 0; p < spec.panes.length; p++) ranges.push(computeRange(spec.panes[p], i0, i1));

    var yTop = margin.t;
    for (p = 0; p < spec.panes.length; p++) {
      var pane = spec.panes[p];
      var range = ranges[p];
      var paneH = heights[p];
      var yFor = function (v) { return yTop + paneH - ((v - range.min) / (range.span || 1)) * (paneH - 14) - 7; };
      axisH[pane.key] = yFor;
      drawPane(svg, pane, xFor, yFor, yTop, paneH, margin, range);
      yTop += paneH + gap;
    }

    // x axis labels (bottom)
    var tickIdx = xTicks(i0, i1, 6);
    for (var t = 0; t < tickIdx.length; t++) {
      var ti = tickIdx[t];
      var label = xDateLabel(dates, ti, spec.spanDays);
      if (!label) continue;
      var tx = margin.l + (plotW * (ti - i0)) / (n - 1 || 1);
      svg.appendChild(el("text", { x: tx, y: total - 8, "text-anchor": "middle", fill: AXIS, "font-size": 10, "font-family": MONO })).textContent = label;
    }

    // crosshair
    var cross = el("g", { style: "display:none", "pointer-events": "none" });
    cross.appendChild(el("line", { y1: margin.t, y2: total - 20, stroke: "rgba(255,255,255,.25)", "stroke-width": 1 }));
    svg.appendChild(cross);
    var overlay = el("rect", { x: margin.l, y: margin.t, width: plotW, height: total - margin.t - margin.b, fill: "transparent" });
    overlay.style.cursor = "crosshair";
    svg.appendChild(overlay);
    var valuesAt = function (idx) {
      var out = [];
      for (var k = 0; k < spec.panes.length; k++) out.push(paneReadout(spec.panes[k], idx, i0));
      return out;
    };
    overlay.addEventListener("mousemove", function (ev) {
      var rect = host.getBoundingClientRect();
      var scale = W / rect.width;
      var px = (ev.clientX - rect.left) * scale;
      var idx = Math.round(((px - margin.l) / plotW) * (n - 1));
      if (idx < 0 || idx > n - 1) return;
      var cx = xFor[idx];
      cross.setAttribute("style", "display:block");
      cross.firstChild.setAttribute("x1", cx);
      cross.firstChild.setAttribute("x2", cx);
      if (readout) readout.valueActor(idx, valuesAt(idx), dates[i0 + idx]);
    });
    overlay.addEventListener("mouseleave", function () {
      cross.setAttribute("style", "display:none");
      if (readout) readout.clearActor();
    });
    return { axisH: axisH, xFor: xFor, i0: i0, i1: i1 };
  }

  function computeRange(pane, i0, i1) {
    var lo = Infinity, hi = -Infinity;
    for (var s = 0; s < pane.series.length; s++) {
      var ser = pane.series[s];
      var it;
      if (ser.kind === "candles") {
        for (var i = i0; i <= i1; i++) {
          if (ser.high[i] !== null) { hi = Math.max(hi, ser.high[i]); }
          if (ser.low[i] !== null) { lo = Math.min(lo, ser.low[i]); }
        }
        continue;
      }
      if (ser.kind === "band") {
        for (it = i0; it <= i1; it++) {
          if (ser.upper[it] !== null) hi = Math.max(hi, ser.upper[it]);
          if (ser.lower[it] !== null) lo = Math.min(lo, ser.lower[it]);
        }
        continue;
      }
      for (it = i0; it <= i1; it++) {
        var v = ser.values[it];
        if (v === null || v === undefined) continue;
        hi = Math.max(hi, v);
        lo = Math.min(lo, v);
      }
    }
    if (pane.baseline) lo = Math.min(lo, 0);
    if (!isFinite(lo) || !isFinite(hi)) { lo = 0; hi = 1; }
    if (lo === hi) { lo -= 1; hi += 1; }
    var pad = (hi - lo) * 0.06;
    return { min: lo - pad, max: hi + pad, span: hi - lo + 2 * pad };
  }

  function drawPane(svg, pane, xFor, yFor, yTop, paneH, margin, range) {
    // grid + y labels
    var step = niceStep(range.span);
    var start = Math.floor(range.min / step) * step;
    var ticks = [], v;
    for (v = start; v <= range.max + step * 0.0001; v += step) {
      if (Math.abs(v) < step * 1e-9) v = 0;
      ticks.push(v);
    }
    for (var t = 0; t < ticks.length; t++) {
      var y = yFor(ticks[t]);
      if (y < yTop - 6 || y > yTop + paneH - 4) continue;
      svg.appendChild(el("line", { x1: margin.l, y1: y, x2: W - margin.r, y2: y, stroke: GRID, "stroke-width": 1 }));
      var label = pane.yFmt ? pane.yFmt(ticks[t]) : fmtPrice(ticks[t]);
      svg.appendChild(el("text", { x: margin.l - 6, y: y + 3, "text-anchor": "end", fill: AXIS, "font-size": 9.5, "font-family": MONO })).textContent = label;
    }
    for (var s = 0; s < pane.series.length; s++) {
      drawSeries(svg, pane.series[s], xFor, yFor);
    }
  }

  function polyPoints(values, xFor, yFor) {
    var parts = [];
    var seg = [];
    for (var i = 0; i < values.length; i++) {
      if (values[i] === null || values[i] === undefined) {
        if (seg.length > 1) parts.push(seg);
        seg = [];
        continue;
      }
      seg.push(xFor[i].toFixed(2) + "," + yFor(values[i]).toFixed(2));
    }
    if (seg.length > 1) parts.push(seg);
    return parts;
  }

  function drawSeries(svg, ser, xFor, yFor) {
    if (ser.kind === "line") {
      var segs = polyPoints(ser.values, xFor, yFor);
      for (var s = 0; s < segs.length; s++) {
        if (segs[s].length < 2) continue;
        svg.appendChild(el("polyline", { points: segs[s].join(" "), fill: "none", stroke: ser.color, "stroke-width": ser.width || 1.6, "stroke-linejoin": "round" }));
      }
      return;
    }
    if (ser.kind === "band") {
      var upPts = [], loPts = [];
      var fill = [];
      for (var i = 0; i < ser.upper.length; i++) {
        if (ser.upper[i] === null || ser.lower[i] === null) continue;
        upPts.push(xFor[i] + "," + yFor(ser.upper[i]));
        loPts.unshift(xFor[i] + "," + yFor(ser.lower[i]));
      }
      fill = upPts.concat(loPts);
      if (fill.length > 2) {
        svg.appendChild(el("polygon", { points: fill.join(" "), fill: ser.color, opacity: 0.12 }));
        svg.appendChild(el("polyline", { points: upPts.join(" "), fill: "none", stroke: ser.color, "stroke-width": 1.2 }));
        svg.appendChild(el("polyline", { points: loPts.slice().reverse().join(" "), fill: "none", stroke: ser.color, "stroke-width": 1.2 }));
      }
      return;
    }
    if (ser.kind === "bars") {
      var slot = xFor.length > 1 ? (xFor[1] - xFor[0]) * 0.62 : 4;
      if (slot > 26) slot = 26;
      for (var b = 0; b < ser.values.length; b++) {
        var val = ser.values[b];
        if (val === null || val === undefined) continue;
        var y0 = yFor(0);
        var y1 = yFor(val);
        if (val < 0) { var tmp = y0; y0 = y1; y1 = tmp; }
        svg.appendChild(el("rect", { x: xFor[b] - slot / 2, y: y0, width: slot, height: Math.max(1, y1 - y0), fill: ser.color, opacity: 0.85 }));
      }
      return;
    }
    if (ser.kind === "ohlc") {
      var slotW = xFor.length > 1 ? (xFor[1] - xFor[0]) * 0.62 : 5;
      if (slotW > 12) slotW = 12;
      for (var d = 0; d < ser.close.length; d++) {
        if (ser.open[d] === null || ser.close[d] === null || ser.high[d] === null || ser.low[d] === null) continue;
        var color = ser.close[d] >= ser.open[d] ? (ser.up || UP) : (ser.down || DOWN);
        var yHi = yFor(ser.high[d]), yLo = yFor(ser.low[d]), yO = yFor(ser.open[d]), yC = yFor(ser.close[d]);
        svg.appendChild(el("line", { x1: xFor[d], x2: xFor[d], y1: yHi, y2: yLo, stroke: color, "stroke-width": 1 }));
        svg.appendChild(el("line", { x1: xFor[d] - slotW / 2, x2: xFor[d], y1: yO, y2: yO, stroke: color, "stroke-width": 1 }));
        svg.appendChild(el("line", { x1: xFor[d], x2: xFor[d] + slotW / 2, y1: yC, y2: yC, stroke: color, "stroke-width": 1 }));
      }
      return;
    }
    if (ser.kind === "candles") {
      var w = xFor.length > 1 ? (xFor[1] - xFor[0]) * 0.62 : 5;
      if (w > 12) w = 12;
      for (var c = 0; c < ser.close.length; c++) {
        if (ser.open[c] === null || ser.close[c] === null || ser.high[c] === null || ser.low[c] === null) continue;
        var o = yFor(ser.open[c]), cl = yFor(ser.close[c]), hi = yFor(ser.high[c]), lo = yFor(ser.low[c]);
        var color = ser.close[c] >= ser.open[c] ? (ser.up || UP) : (ser.down || DOWN);
        svg.appendChild(el("line", { x1: xFor[c], x2: xFor[c], y1: hi, y2: lo, stroke: color, "stroke-width": 1 }));
        var top = Math.min(o, cl), bot = Math.max(o, cl);
        svg.appendChild(el("rect", { x: xFor[c] - w / 2, y: top, width: w, height: Math.max(1, bot - top), fill: color }));
      }
      return;
    }
  }

  function paneReadout(pane, idx, i0) {
    var out = [];
    var gi = i0 + idx;
    for (var s = 0; s < pane.series.length; s++) {
      var ser = pane.series[s];
      if (ser.kind === "candles" || ser.kind === "ohlc") {
        if (ser.close[gi] === null || ser.open[gi] === null) continue;
        out.push(ser.label + " O " + fmtPrice(ser.open[gi]) + " H " + fmtPrice(ser.high[gi]) + " L " + fmtPrice(ser.low[gi]) + " C " + fmtPrice(ser.close[gi]));
        continue;
      }
      var v = null;
      if (ser.kind === "band") {
        v = ser.upper[gi] !== null ? ser.upper[gi] : null;
      } else {
        v = ser.values[gi];
      }
      if (v === null || v === undefined) continue;
      out.push(ser.label + ": " + (pane.yFmt ? pane.yFmt(v) : fmtPrice(v)));
    }
    return out;
  }

  function xTicks(i0, i1, count) {
    var n = i1 - i0 + 1;
    var out = [];
    if (n <= count) {
      for (var i = 0; i < n; i++) out.push(i0 + i);
      return out;
    }
    for (var t = 0; t < count; t++) {
      out.push(i0 + Math.round((t * (n - 1)) / (count - 1)));
    }
    return out;
  }

  // ------------------------------------------------------------ shared state

  function PriceCtx() {
    this.prices = root.TREMOR_PRICES || {};
    this.dates = this.prices.dates || [];
    this.tickers = this.prices.tickers || [];
    this.series = this.prices.series || {};
  }

  PriceCtx.prototype.range = function (preset, start, end) {
    var n = this.dates.length;
    var i1 = n - 1;
    var i0 = 0;
    if (preset === "1Y") i0 = Math.max(0, n - 252);
    else if (preset === "3Y") i0 = Math.max(0, n - 756);
    else if (preset === "5Y") i0 = Math.max(0, n - 1260);
    else if (preset === "MAX") i0 = 0;
    if (start) {
      var s = indexForDate(this.dates, start, i0);
      if (s > i0) i0 = s;
    }
    if (end) {
      var e = indexForDate(this.dates, end, i1);
      if (e < i1) i1 = Math.max(i0 + 1, e);
    }
    return [i0, i1];
  };

  PriceCtx.prototype.window = function (i0, i1) {
    return { dates: sliceArr(this.dates, i0, i1), i0: i0, i1: i1, spanDays: barSpanDays(this.dates, i0, i1) };
  };

  function barSpanDays(dates, i0, i1) {
    var a = new Date(dates[i0] + "T00:00:00Z").getTime();
    var b = new Date(dates[i1] + "T00:00:00Z").getTime();
    return (b - a) / DAY;
  }

  function makeReadout(host, idSuffix) {
    var key = "tremor_readout_" + idSuffix;
    var box = root.document.createElement("div");
    box.id = key;
    box.style.cssText = "position:absolute;top:8px;right:8px;background:rgba(10,10,12,.9);border:1px solid rgba(255,255,255,.12);border-radius:8px;padding:6px 10px;font:11px ui-monospace,monospace;color:#EDEDEF;display:none;max-width:60%;z-index:5;";
    // Anchor the readout to the chart host (not the page column) so it stays
    // glued to the chart being hovered. The host keeps its legend and readout
    // across redraws; renderChart only replaces the <svg> child.
    host.style.position = "relative";
    host.appendChild(box);
    return {
      valueActor: function (idx, rows, dateLabel) {
        box.textContent = "";
        var dateNode = root.document.createElement("div");
        dateNode.textContent = dateLabel;
        box.appendChild(dateNode);
        // rows: one list of readout strings per pane; flatten in order
        var flat = [];
        for (var k = 0; k < rows.length; k++) for (var j = 0; j < rows[k].length; j++) flat.push(rows[k][j]);
        for (var f = 0; f < flat.length; f++) {
          var v = root.document.createElement("div");
          v.textContent = flat[f];
          box.appendChild(v);
        }
        box.style.display = "block";
      },
      clearActor: function () { box.style.display = "none"; }
    };
  }

  // --------------------------------------------------------------- range UI

  function wireRangeUi(containerId, onChange) {
    var rootEl = $(containerId);
    if (!rootEl) return null;
    var state = { preset: "5Y", start: "", end: "" };
    var apply = function () { onChange({ preset: state.preset, start: state.start, end: state.end }); };
    rootEl.querySelectorAll("[data-preset]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        rootEl.querySelectorAll("[data-preset]").forEach(function (b) { b.classList.remove("active"); });
        btn.classList.add("active");
        state.preset = btn.getAttribute("data-preset");
        state.start = "";
        state.end = "";
        var s = $("range_start_" + containerId), e = $("range_end_" + containerId);
        if (s) s.value = ""; if (e) e.value = "";
        apply();
      });
    });
    var startInput = $("range_start_" + containerId);
    var endInput = $("range_end_" + containerId);
    if (startInput) startInput.addEventListener("change", function () { state.start = startInput.value || ""; apply(); });
    if (endInput) endInput.addEventListener("change", function () { state.end = endInput.value || ""; apply(); });
    return { get: function () { return state; } };
  }

  // ---------------------------------------------------------- legend helpers

  function chip(text, color) {
    var span = root.document.createElement("span");
    span.style.cssText = "display:inline-flex;align-items:center;gap:.4rem;border:1px solid rgba(255,255,255,.12);border-radius:999px;padding:.2rem .7rem;font-size:.75rem;font-family:ui-monospace,monospace;";
    var sw = root.document.createElement("i");
    sw.style.cssText = "width:9px;height:9px;border-radius:2px;background:" + color + ";display:inline-block;";
    span.appendChild(sw);
    var txt = root.document.createElement("span");
    txt.textContent = text;
    span.appendChild(txt);
    return span;
  }

  function legendMount(host) {
    var wrap = root.document.createElement("div");
    wrap.style.cssText = "display:flex;flex-wrap:wrap;gap:.5rem;margin:.6rem 0;";
    host.appendChild(wrap);
    return function (chips) {
      wrap.textContent = "";
      for (var i = 0; i < chips.length; i++) wrap.appendChild(chips[i]);
    };
  }

  // -------------------------------------------------------------- GP (Graph Price)

  function initGP(hostId) {
    var ctx = new PriceCtx();
    var host = $(hostId);
    if (!host || !ctx.tickers.length) return;
    var readout = makeReadout(host, "gp");
    var legend = legendMount(host);
    var state = { ticker: ctx.tickers[0], range: { preset: "5Y", start: "", end: "" }, vol: true, smaFast: false, smaFastN: 20, smaSlow: false, smaSlowN: 50, ema: false, emaN: 200, bb: false, bbN: 20, bbK: 2 };

    var tickerSel = $("gp_ticker");
    tickerSel.textContent = "";
    ctx.tickers.forEach(function (t) {
      var opt = root.document.createElement("option");
      opt.value = t;
      opt.textContent = t + " \u2014 " + (ctx.series[t] && ctx.series[t].name ? ctx.series[t].name : "");
      tickerSel.appendChild(opt);
    });
    tickerSel.value = state.ticker;
    tickerSel.addEventListener("change", function () { state.ticker = tickerSel.value; draw(); });

    var bindNum = function (id, key) {
      var input = $(id);
      if (!input) return;
      input.addEventListener("change", function () {
        var v = parseInt(input.value, 10);
        if (!isNaN(v) && v > 0) { state[key] = v; draw(); }
      });
    };
    bindNum("gp_smaFastN", "smaFastN");
    bindNum("gp_smaSlowN", "smaSlowN");
    bindNum("gp_emaN", "emaN");
    bindNum("gp_bbN", "bbN");
    bindNum("gp_bbK", "bbK");
    var bindCheck = function (id, key) {
      var input = $(id);
      if (!input) return;
      input.addEventListener("change", function () { state[key] = input.checked; draw(); });
    };
    bindCheck("gp_vol", "vol");
    bindCheck("gp_smaFast", "smaFast");
    bindCheck("gp_smaSlow", "smaSlow");
    bindCheck("gp_ema", "ema");
    bindCheck("gp_bb", "bb");

    wireRangeUi("gp_ranges", function (range) { state.range = range; draw(); });

    function draw() {
      var s = ctx.series[state.ticker];
      if (!s) return;
      var r = ctx.range(state.range.preset, state.range.start, state.range.end);
      var win = ctx.window(r[0], r[1]);
      var close = sliceArr(s.close, r[0], r[1]);
      var main = [];
      var colorIdx = 0;
      var nextColor = function () { var c = COLORS[colorIdx % COLORS.length]; colorIdx += 1; return c; };
      main.push({ kind: "line", label: state.ticker + " close", color: "#5E6AD2", values: close });
      if (state.smaFast) {
        var smaFast = evalSeries(s, "SMA(close, " + state.smaFastN + ")", r);
        if (smaFast) main.push({ kind: "line", label: "SMA " + state.smaFastN, color: nextColor(), values: smaFast });
      }
      if (state.smaSlow) {
        var smaSlow = evalSeries(s, "SMA(close, " + state.smaSlowN + ")", r);
        if (smaSlow) main.push({ kind: "line", label: "SMA " + state.smaSlowN, color: nextColor(), values: smaSlow });
      }
      if (state.ema) {
        var emaVals = evalSeries(s, "EMA(close, " + state.emaN + ")", r);
        if (emaVals) main.push({ kind: "line", label: "EMA " + state.emaN, color: nextColor(), values: emaVals });
      }
      if (state.bb) {
        var bbUp = evalSeries(s, "BB_UPPER(close, " + state.bbN + ", " + state.bbK + ")", r);
        var bbLo = evalSeries(s, "BB_LOWER(close, " + state.bbN + ", " + state.bbK + ")", r);
        if (bbUp && bbLo) main.push({ kind: "band", label: "BB " + state.bbN, color: "#9D7BDF", upper: bbUp, lower: bbLo });
      }

      var panes = [{ key: "main", height: 330, series: main, yFmt: fmtPrice }];
      if (state.vol) {
        panes.push({ key: "volume", height: 96, series: [{ kind: "bars", label: "volume", color: "#F5B84C", values: sliceArr(s.volume, r[0], r[1]) }], yFmt: fmtVol, baseline: true });
      }
      renderChart(host, { dates: win.dates, i0: 0, i1: win.dates.length - 1, panes: panes, spanDays: win.spanDays, title: state.ticker }, readout, ctx.dates);
      var chips = [];
      for (var i = 0; i < main.length; i++) {
        chips.push(chip(main[i].label, main[i].kind === "band" ? "#9D7BDF" : main[i].color));
      }
      if (state.vol) chips.push(chip("volume", "#F5B84C"));
      legend(chips);
    }
    draw();
  }

  function evalSeries(series, formula, range) {
    var fields = { open: series.open, high: series.high, low: series.low, close: series.close, volume: series.volume };
    try {
      var out = root.TremorMath.evalSource(formula, fields);
      return sliceArr(out, range[0], range[1]);
    } catch (e) {
      return null; // caller treats as missing
    }
  }

  // ------------------------------------------------------- COMP (Comparative Return)

  function initCOMP(hostId) {
    var ctx = new PriceCtx();
    var host = $(hostId);
    if (!host || !ctx.tickers.length) return;
    var readout = makeReadout(host, "comp");
    var legend = legendMount(host);
    var state = { selected: [], range: { preset: "5Y", start: "", end: "" } };

    var grid = $("comp_pick");
    grid.textContent = "";
    var toggleMap = {};
    ctx.tickers.forEach(function (t, idx) {
      var label = root.document.createElement("label");
      label.style.cssText = "display:inline-flex;align-items:center;gap:.45rem;margin:.25rem .75rem .25rem 0;font-size:.8rem;";
      var cb = root.document.createElement("input");
      cb.type = "checkbox";
      cb.value = t;
      cb.checked = idx < 3; // default first three
      label.appendChild(cb);
      label.appendChild(root.document.createTextNode(t));
      grid.appendChild(label);
      toggleMap[t] = cb;
      if (cb.checked) state.selected.push(t);
      cb.addEventListener("change", function () {
        refreshSelected();
        draw();
      });
    });
    function refreshSelected() {
      state.selected = ctx.tickers.filter(function (t) { return toggleMap[t] && toggleMap[t].checked; });
    }

    wireRangeUi("comp_ranges", function (range) { state.range = range; draw(); });

    function draw() {
      var r = ctx.range(state.range.preset, state.range.start, state.range.end);
      var win = ctx.window(r[0], r[1]);
      var main = [];
      var changed = [];
      for (var k = 0; k < state.selected.length; k++) {
        var t = state.selected[k];
        var close = ctx.series[t].close;
        var baseIdx = -1;
        for (var i = r[0]; i <= r[1]; i++) {
          if (close[i] !== null) { baseIdx = i; break; }
        }
        if (baseIdx < 0) continue;
        var base = close[baseIdx];
        var vals = [];
        for (i = r[0]; i <= r[1]; i++) {
          vals.push(close[i] === null ? null : (close[i] / base) * 100);
        }
        var color = COLORS[k % COLORS.length];
        main.push({ kind: "line", label: t, color: color, values: vals });
        var lastVal = null;
        for (i = r[1]; i >= r[0]; i--) {
          if (close[i] !== null) { lastVal = close[i]; break; }
        }
        if (lastVal !== null) changed.push({ ticker: t, color: color, pct: (lastVal / base - 1) * 100 });
      }
      var panes = [{ key: "main", height: 360, series: main, yFmt: fmtPrice }];
      renderChart(host, { dates: win.dates, i0: 0, i1: win.dates.length - 1, panes: panes, spanDays: win.spanDays, title: "comparison" }, readout, ctx.dates);
      var chips = [];
      main.forEach(function (s) {
        var extra = "";
        for (var c = 0; c < changed.length; c++) {
          if (changed[c].ticker === s.label) extra = "  " + fmtPct(changed[c].pct);
        }
        chips.push(chip("" + s.label + " " + extra.trim(), s.color));
      });
      legend(chips);
    }
    draw();
  }

  // ------------------------------------------------ G (Custom Chart Builder)

  function initG(hostId) {
    var ctx = new PriceCtx();
    var host = $(hostId);
    if (!host || !ctx.tickers.length) return;
    var readout = makeReadout(host, "g");
    var legend = legendMount(host);
    var state = { ticker: ctx.tickers[0], range: { preset: "5Y", start: "", end: "" }, base: "line", formulas: [{ src: "SMA(close, 20)", pane: "overlay" }, { src: "RSI(close, 14)", pane: "lower" }] };
    var rowContainer = $("g_rows");

    var tickerSel = $("g_ticker");
    ctx.tickers.forEach(function (t) {
      var opt = root.document.createElement("option");
      opt.value = t;
      opt.textContent = t;
      tickerSel.appendChild(opt);
    });
    tickerSel.value = state.ticker;
    tickerSel.addEventListener("change", function () { state.ticker = tickerSel.value; draw(); });

    var baseSel = $("g_base");
    baseSel.addEventListener("change", function () { state.base = baseSel.value; draw(); });

    wireRangeUi("g_ranges", function (range) { state.range = range; draw(); });

    $("g_add").addEventListener("click", function () {
      state.formulas.push({ src: "", pane: "overlay" });
      rebuildRows();
    });

    function rebuildRows() {
      rowContainer.textContent = "";
      state.formulas.forEach(function (row, idx) {
        var wrap = root.document.createElement("div");
        wrap.style.cssText = "display:flex;gap:.5rem;align-items:center;margin:.5rem 0;";
        var input = root.document.createElement("input");
        input.type = "text";
        input.placeholder = "e.g. EMA(close, 50)";
        input.value = row.src;
        input.style.flex = "1";
        input.style.width = "auto";
        var sel = root.document.createElement("select");
        var o1 = root.document.createElement("option"); o1.value = "overlay"; o1.textContent = "Overlay";
        var o2 = root.document.createElement("option"); o2.value = "lower"; o2.textContent = "Lower pane";
        sel.appendChild(o1); sel.appendChild(o2);
        sel.value = row.pane;
        var err = root.document.createElement("span");
        err.style.cssText = "color:#E5484D;font-size:.72rem;font-family:ui-monospace,monospace;";
        var rm = root.document.createElement("button");
        rm.type = "button";
        rm.textContent = "Remove";
        rm.style.cssText = "background:transparent;border:1px solid rgba(255,255,255,.2);color:#EDEDEF;padding:.3rem .6rem;border-radius:6px;font-size:.72rem;";
        rm.addEventListener("click", function () {
          state.formulas.splice(idx, 1);
          rebuildRows();
          draw();
        });
        input.addEventListener("input", function () {
          row.src = input.value;
          draw();
        });
        sel.addEventListener("change", function () {
          row.pane = sel.value;
          draw();
        });
        wrap.appendChild(input);
        wrap.appendChild(sel);
        wrap.appendChild(err);
        wrap.appendChild(rm);
        rowContainer.appendChild(wrap);
      });
    }

    function draw() {
      var s = ctx.series[state.ticker];
      if (!s) return;
      var r = ctx.range(state.range.preset, state.range.start, state.range.end);
      var win = ctx.window(r[0], r[1]);
      var main = [];
      var lower = [];
      var colIdx = 0;
      var ohlc = {
        open: sliceArr(s.open, r[0], r[1]),
        high: sliceArr(s.high, r[0], r[1]),
        low: sliceArr(s.low, r[0], r[1]),
        close: sliceArr(s.close, r[0], r[1])
      };
      if (state.base === "candles") {
        main.push({ kind: "candles", label: state.ticker, open: ohlc.open, high: ohlc.high, low: ohlc.low, close: ohlc.close, up: UP, down: DOWN });
      } else {
        main.push({ kind: "line", label: state.ticker + " close", color: "#5E6AD2", values: ohlc.close });
      }
      var fields = { open: s.open, high: s.high, low: s.low, close: s.close, volume: s.volume };
      state.formulas.forEach(function (row) {
        var color = COLORS[(colIdx + 1) % COLORS.length];
        colIdx += 1;
        if (!row.src.trim()) return;
        var vals;
        try {
          vals = sliceArr(root.TremorMath.evalSource(row.src, fields), r[0], r[1]);
        } catch (e) {
          setRowError(row, "formula rejected: " + e.message);
          return;
        }
        clearRowError(row);
        (row.pane === "lower" ? lower : main).push({ kind: "line", label: row.src, color: color, values: vals });
      });
      var panes = [{ key: "main", height: 330, series: main, yFmt: fmtPrice }];
      if (lower.length) panes.push({ key: "lower", height: 130, series: lower, yFmt: fmtPrice });
      renderChart(host, { dates: win.dates, i0: 0, i1: win.dates.length - 1, panes: panes, spanDays: win.spanDays, title: state.ticker + " builder" }, readout, ctx.dates);
      var chips = [];
      main.forEach(function (m) {
        chips.push(chip(m.kind === "candles" ? m.label + " (candles)" : m.label, m.kind === "candles" ? UP : m.color));
      });
      lower.forEach(function (l) { chips.push(chip(l.label, l.color)); });
      legend(chips);
    }

    function setRowError(row, msg) {
      var idx = state.formulas.indexOf(row);
      if (idx < 0) return;
      var err = rowContainer.children[idx] && rowContainer.children[idx].children[2];
      if (err) err.textContent = msg;
    }
    function clearRowError(row) {
      setRowError(row, "");
    }

    rebuildRows();
    draw();
  }

  // ------------------------------------------------------------ GPO (candles)

  function initGPO(hostId) {
    var ctx = new PriceCtx();
    var host = $(hostId);
    if (!host || !ctx.tickers.length) return;
    var readout = makeReadout(host, "gpo");
    var legend = legendMount(host);
    var state = { ticker: ctx.tickers[0], range: { preset: "1Y", start: "", end: "" }, style: "candles", vol: true };

    var tickerSel = $("gpo_ticker");
    ctx.tickers.forEach(function (t) {
      var opt = root.document.createElement("option");
      opt.value = t;
      opt.textContent = t;
      tickerSel.appendChild(opt);
    });
    tickerSel.value = state.ticker;
    tickerSel.addEventListener("change", function () { state.ticker = tickerSel.value; draw(); });

    var styleSel = $("gpo_style");
    styleSel.addEventListener("change", function () { state.style = styleSel.value; draw(); });

    var volBox = $("gpo_vol");
    volBox.addEventListener("change", function () { state.vol = volBox.checked; draw(); });

    wireRangeUi("gpo_ranges", function (range) { state.range = range; draw(); });

    function draw() {
      var s = ctx.series[state.ticker];
      if (!s) return;
      var r = ctx.range(state.range.preset, state.range.start, state.range.end);
      var win = ctx.window(r[0], r[1]);
      var main = [];
      var cnt = r[1] - r[0] + 1;
      if (state.style === "candles") {
        main.push({ kind: "candles", label: state.ticker, open: sliceArr(s.open, r[0], r[1]), high: sliceArr(s.high, r[0], r[1]), low: sliceArr(s.low, r[0], r[1]), close: sliceArr(s.close, r[0], r[1]), up: UP, down: DOWN });
      } else {
        main.push({ kind: "ohlc", label: state.ticker, open: sliceArr(s.open, r[0], r[1]), high: sliceArr(s.high, r[0], r[1]), low: sliceArr(s.low, r[0], r[1]), close: sliceArr(s.close, r[0], r[1]), up: UP, down: DOWN });
      }
      var panes = [{ key: "main", height: cnt > 500 ? 300 : 340, series: main, yFmt: fmtPrice }];
      if (state.vol) {
        panes.push({ key: "volume", height: 96, series: [{ kind: "bars", label: "volume", color: "#F5B84C", values: sliceArr(s.volume, r[0], r[1]) }], yFmt: fmtVol, baseline: true });
      }
      renderChart(host, { dates: win.dates, i0: 0, i1: win.dates.length - 1, panes: panes, spanDays: win.spanDays, title: state.ticker }, readout, ctx.dates);
      legend([chip(state.ticker + " " + (state.style === "candles" ? "candles" : "OHLC bars"), UP), chip("volume", "#F5B84C")]);
    }
    draw();
  }

  // -------------------------------------------------------------- bootstrap

  function boot() {
    if (!root.document || !root.document.getElementById) return;
    if (root.document.readyState === "loading") {
      root.document.addEventListener("DOMContentLoaded", function () {
        initGP("gp_host");
        initCOMP("comp_host");
        initG("g_host");
        initGPO("gpo_host");
      });
    } else {
      initGP("gp_host");
      initCOMP("comp_host");
      initG("g_host");
      initGPO("gpo_host");
    }
  }
  root.TremorCharts = { initG: initG, initGPO: initGPO, initGP: initGP, initCOMP: initCOMP };
  if (typeof module === "object" && module.exports) module.exports = root.TremorCharts;
  boot();
})(typeof self !== "undefined" ? self : this);