/**
 * TremorMath — browser port of `tremor.charts.formula` + `formula_eval`.
 *
 * Semantics are pinned by `tests/test_charts_formula.py` and cross-checked
 * against this file by `tests/test_charts_js_parity.py` (node runs this module
 * against fixture data and the Python reference must agree). Change either side
 * only together, and keep the parity test green.
 *
 * UMD: loads in a browser as `window.TremorMath` and in node via `require`.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TremorMath = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var FIELDS = ["OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"];

  // ------------------------------------------------------------------ tokenizer

  var TOKEN_RE = /(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|([+\-*/%^(),])|(\s+)/g;

  function tokenize(source) {
    var tokens = [];
    var last = 0;
    var m;
    TOKEN_RE.lastIndex = 0;
    while ((m = TOKEN_RE.exec(source)) !== null) {
      last = m.index + m[0].length;
      if (m[1]) tokens.push(["num", m[1], m.index]);
      else if (m[2]) tokens.push(["ident", m[2], m.index]);
      else if (m[3]) tokens.push(["op", m[3], m.index]);
      // else whitespace, skip
    }
    if (last !== source.length) {
      throw new FError("unexpected character " + JSON.stringify(source[last]) + " at position " + last);
    }
    return tokens;
  }

  // ------------------------------------------------------------------- parser

  // AST: ["num", v] | ["field", name] | ["neg", node] |
  //      ["bin", op, l, r] | ["func", name, [args]]

  function FError(message) {
    var err = new Error(message);
    err.name = "FormulaError";
    return err;
  }
  FError.prototype = Object.create(Error.prototype);

  function parse(source) {
    if (!source || !source.trim()) throw FError("empty formula");
    var tokens = tokenize(source);
    var pos = 0;

    function peek() { return pos < tokens.length ? tokens[pos] : null; }
    function take() {
      if (pos >= tokens.length) throw FError("unexpected end of formula");
      return tokens[pos++];
    }
    function expect(value) {
      var tok = take();
      if (tok[1] !== value) {
        throw FError("expected " + JSON.stringify(value) + " but found " + JSON.stringify(tok[1]) + " at position " + tok[2]);
      }
    }

    function parseExpr() {
      var node = parseTerm();
      var op;
      while ((op = peek()) && (op[1] === "+" || op[1] === "-")) {
        take();
        node = ["bin", op[1], node, parseTerm()];
      }
      return node;
    }
    function parseTerm() {
      var node = parseUnary();
      var op;
      while ((op = peek()) && (op[1] === "*" || op[1] === "/")) {
        take();
        node = ["bin", op[1], node, parseUnary()];
      }
      return node;
    }
    function parseUnary() {
      var op = peek();
      if (op && op[1] === "-") {
        take();
        return ["neg", parseUnary()];
      }
      return parsePower();
    }
    function parsePower() {
      var node = parseAtom();
      var op = peek();
      if (op && op[1] === "^") {
        take();
        node = ["bin", "^", node, parseUnary()]; // right-associative
      }
      return node;
    }
    function parseAtom() {
      var tok = take();
      var kind = tok[0], text = tok[1], at = tok[2];
      if (kind === "num") return ["num", parseFloat(text)];
      if (kind === "ident") {
        var upper = text.toUpperCase();
        var next = peek();
        if (next && next[1] === "(") {
          take();
          var args = [];
          if (peek() && peek()[1] === ")") {
            take();
          } else {
            args.push(parseExpr());
            while (peek() && peek()[1] === ",") {
              take();
              args.push(parseExpr());
            }
            expect(")");
          }
          return makeCall(upper, args, at);
        }
        if (FIELDS.indexOf(upper) >= 0) return ["field", upper];
        throw FError("unknown name " + JSON.stringify(text) + " at position " + at +
          ": use a field (" + FIELDS.join(", ") + ") or a function");
      }
      if (text === "(") {
        var node = parseExpr();
        expect(")");
        return node;
      }
      throw FError("unexpected " + JSON.stringify(text) + " at position " + at);
    }

    var ast = parseExpr();
    if (pos < tokens.length) {
      var tok = tokens[pos];
      throw FError("unexpected " + JSON.stringify(tok[1]) + " at position " + tok[2]);
    }
    return ast;
  }

  var FUNCTIONS = null; // filled at the bottom so impls can use helpers above

  function makeCall(name, args, at) {
    var sig = FUNCTIONS[name];
    if (!sig) throw FError("unknown function " + JSON.stringify(name) + " at position " + at);
    if (args.length !== sig.arity) {
      throw FError(name + "() takes " + sig.arity + " argument(s), got " + args.length);
    }
    sig.intArgs.forEach(function (idx) {
      var node = args[idx];
      if (node[0] !== "num" || node[1] % 1 !== 0) {
        throw FError(name + "() argument " + (idx + 1) + " must be an integer literal");
      }
      var min = sig.min[idx] !== undefined ? sig.min[idx] : 1;
      if (node[1] < min) throw FError(name + "() argument " + (idx + 1) + " must be at least " + min);
    });
    sig.floatArgs.forEach(function (idx) {
      var node = args[idx];
      if (node[0] !== "num") {
        throw FError(name + "() argument " + (idx + 1) + " must be a number literal");
      }
      var min = sig.min[idx] !== undefined ? sig.min[idx] : 0;
      if (node[1] < min) throw FError(name + "() argument " + (idx + 1) + " must be at least " + min);
    });
    return ["func", name, args];
  }

  // ---------------------------------------------------------------- evaluation

  function fieldRefs(ast, out) {
    if (ast[0] === "field") out.push(ast[1].toLowerCase());
    else if (ast[0] === "bin") { fieldRefs(ast[2], out); fieldRefs(ast[3], out); }
    else if (ast[0] === "neg") fieldRefs(ast[1], out);
    else if (ast[0] === "func") {
      for (var i = 0; i < ast[2].length; i++) fieldRefs(ast[2][i], out);
    }
    return out;
  }

  function seriesLength(ast, fields) {
    var refs = fieldRefs(ast, []);
    if (refs.length === 0) throw FError("formula references no data field");
    for (var i = 0; i < refs.length; i++) {
      var values = fields[refs[i]];
      if (values === undefined || values === null) {
        throw FError("no data for field " + JSON.stringify(refs[i]));
      }
      return values.length;
    }
    throw FError("formula references no data field"); // unreachable
  }

  function broadcast(value, n) {
    var out = new Array(n);
    for (var i = 0; i < n; i++) out[i] = value;
    return out;
  }

  function evalNode(ast, fields, n) {
    var sep;
    if (ast[0] === "num") return broadcast(ast[1], n);
    if (ast[0] === "field") {
      var values = fields[ast[1].toLowerCase()];
      if (values === undefined || values === null) {
        throw FError("no data for field " + JSON.stringify(ast[1].toLowerCase()));
      }
      if (values.length !== n) throw FError("field " + JSON.stringify(ast[1].toLowerCase()) + " has " + values.length + " bars, expected " + n);
      return values.slice();
    }
    if (ast[0] === "neg") {
      sep = evalNode(ast[1], fields, n);
      var out = new Array(n);
      for (var i = 0; i < n; i++) out[i] = sep[i] === null ? null : -sep[i];
      return out;
    }
    if (ast[0] === "bin") {
      var left = evalNode(ast[2], fields, n);
      var right = evalNode(ast[3], fields, n);
      return binOp(ast[1], left, right, n);
    }
    if (ast[0] === "func") {
      var sig = FUNCTIONS[ast[1]];
      var args = [];
      for (var j = 0; j < ast[2].length; j++) args.push(evalNode(ast[2][j], fields, n));
      return sig.impl(args, n);
    }
    throw FError("cannot evaluate node " + JSON.stringify(ast[0]));
  }

  function binOp(op, left, right, n) {
    var out = new Array(n);
    for (var i = 0; i < n; i++) {
      var a = left[i], b = right[i];
      if (a === null || b === null) { out[i] = null; continue; }
      var r;
      if (op === "+") r = a + b;
      else if (op === "-") r = a - b;
      else if (op === "*") r = a * b;
      else if (op === "/") r = b !== 0 ? a / b : null;
      else if (op === "^") {
        r = Math.pow(a, b);
        if (!isFinite(r) || isNaN(r)) r = null;
      } else r = null;
      out[i] = r;
    }
    return out;
  }

  function evaluate(ast, fields) {
    var n = seriesLength(ast, fields);
    if (n === 0) throw FError("no data to draw");
    return evalNode(ast, fields, n);
  }

  function evalSource(source, fields) {
    return evaluate(parse(source), fields);
  }

  // ---------------------------------------------------------------- indicators

  function rolling(values, window, fn) {
    var out = new Array(values.length);
    for (var i = 0; i < window - 1; i++) out[i] = null;
    for (i = window - 1; i < values.length; i++) {
      var clean = true;
      for (var j = i - window + 1; j <= i; j++) {
        if (values[j] === null) { clean = false; break; }
      }
      out[i] = clean ? fn(values, i - window + 1, i) : null;
    }
    return out;
  }

  function sumChunk(values, lo, hi) {
    var s = 0;
    for (var i = lo; i <= hi; i++) s += values[i];
    return s;
  }

  function meanChunk(values, lo, hi) {
    return sumChunk(values, lo, hi) / (hi - lo + 1);
  }

  function pstdevChunk(values, lo, hi) {
    var m = meanChunk(values, lo, hi);
    var ss = 0;
    for (var i = lo; i <= hi; i++) ss += (values[i] - m) * (values[i] - m);
    return Math.sqrt(ss / (hi - lo + 1));
  }

  var INDICATORS = {
    sma: function (args, n) {
      var w = args[1][0];
      return rolling(args[0], w, function (vals, lo, hi) { return meanChunk(vals, lo, hi); });
    },
    stddev: function (args, n) {
      var w = args[1][0];
      return rolling(args[0], w, function (vals, lo, hi) { return pstdevChunk(vals, lo, hi); });
    },
    bb: function (args, n, sign) {
      var w = args[1][0];
      var k = args[2][0];
      return rolling(args[0], w, function (vals, lo, hi) {
        return meanChunk(vals, lo, hi) + sign * k * pstdevChunk(vals, lo, hi);
      });
    },
    ema: function (args, n) {
      var values = args[0];
      var w = args[1][0];
      var out = new Array(values.length);
      for (var i = 0; i < values.length; i++) out[i] = null;
      if (w > values.length) return out;
      var state = null;
      var seededAt = -1;
      for (var s = w - 1; s < values.length; s++) {
        var ok = true;
        for (var j = s - w + 1; j <= s; j++) {
          if (values[j] === null) { ok = false; break; }
        }
        if (!ok) continue;
        state = meanChunk(values, s - w + 1, s);
        out[s] = state;
        seededAt = s;
        break;
      }
      if (seededAt < 0) return out;
      var alpha = 2.0 / (w + 1);
      for (var t = seededAt + 1; t < values.length; t++) {
        if (values[t] === null) { out[t] = null; continue; }
        state = values[t] * alpha + state * (1.0 - alpha);
        out[t] = state;
      }
      return out;
    },
    rsi: function (args, n) {
      var values = args[0];
      var w = args[1][0];
      var out = new Array(values.length);
      for (var i = 0; i < values.length; i++) out[i] = null;
      if (values.length <= w) return out;
      var deltas = new Array(values.length);
      deltas[0] = null;
      for (i = 1; i < values.length; i++) {
        deltas[i] = (values[i - 1] === null || values[i] === null)
          ? null : values[i] - values[i - 1];
      }
      var avgGain = null, avgLoss = null;
      for (i = w; i < values.length; i++) {
        var d = deltas[i];
        if (d === null) { out[i] = null; continue; }
        var g = Math.max(d, 0), l = Math.max(-d, 0);
        if (avgGain === null || avgLoss === null) {
          var ok = true;
          for (var j = i - w + 1; j <= i; j++) {
            if (deltas[j] === null) { ok = false; break; }
          }
          if (!ok) { out[i] = null; continue; }
          avgGain = 0; avgLoss = 0;
          for (j = i - w + 1; j <= i; j++) {
            var dj = deltas[j];
            avgGain += Math.max(dj, 0);
            avgLoss += Math.max(-dj, 0);
          }
          avgGain /= w;
          avgLoss /= w;
        } else {
          avgGain = (avgGain * (w - 1) + g) / w;
          avgLoss = (avgLoss * (w - 1) + l) / w;
        }
        out[i] = avgLoss === 0 ? 100.0 : 100.0 - 100.0 / (1.0 + avgGain / avgLoss);
      }
      return out;
    }
  };

  var UNARY_MATH = {
    abs: { name: "abs", fn: function (x) { return Math.abs(x); } },
    log: {
      name: "log",
      fn: function (x) { if (x <= 0) return null; var r = Math.log(x); return isFinite(r) ? r : null; }
    },
    sqrt: {
      name: "sqrt",
      fn: function (x) { if (x < 0) return null; var r = Math.sqrt(x); return isFinite(r) ? r : null; }
    }
  };

  Object.keys(UNARY_MATH).forEach(function (key) {
    var spec = UNARY_MATH[key];
    UNARY_MATH[key] = function (args, n) {
      var src = args[0];
      var out = new Array(n);
      for (var i = 0; i < n; i++) {
        if (src[i] === null) out[i] = null;
        else out[i] = spec.fn(src[i]);
      }
      return out;
    };
  });

  function pairMath(fn) {
    return function (args, n) {
      var a = args[0], b = args[1];
      var out = new Array(n);
      for (var i = 0; i < n; i++) {
        out[i] = (a[i] === null || b[i] === null) ? null : fn(a[i], b[i]);
      }
      return out;
    };
  }

  FUNCTIONS = {
    SMA: { arity: 2, intArgs: [1], floatArgs: [], min: { 1: 1 }, impl: INDICATORS.sma },
    EMA: { arity: 2, intArgs: [1], floatArgs: [], min: { 1: 1 }, impl: INDICATORS.ema },
    RSI: { arity: 2, intArgs: [1], floatArgs: [], min: { 1: 1 }, impl: INDICATORS.rsi },
    STDDEV: { arity: 2, intArgs: [1], floatArgs: [], min: { 1: 1 }, impl: INDICATORS.stddev },
    BB_UPPER: { arity: 3, intArgs: [1], floatArgs: [2], min: { 1: 1, 2: 0 }, impl: function (args, n) { return INDICATORS.bb(args, n, 1); } },
    BB_LOWER: { arity: 3, intArgs: [1], floatArgs: [2], min: { 1: 1, 2: 0 }, impl: function (args, n) { return INDICATORS.bb(args, n, -1); } },
    ABS: { arity: 1, intArgs: [], floatArgs: [], min: {}, impl: UNARY_MATH.abs },
    LOG: { arity: 1, intArgs: [], floatArgs: [], min: {}, impl: UNARY_MATH.log },
    SQRT: { arity: 1, intArgs: [], floatArgs: [], min: {}, impl: UNARY_MATH.sqrt },
    MIN: { arity: 2, intArgs: [], floatArgs: [], min: {}, impl: pairMath(Math.min) },
    MAX: { arity: 2, intArgs: [], floatArgs: [], min: {}, impl: pairMath(Math.max) }
  };

  return {
    FIELDS: FIELDS,
    FormulaError: FError,
    evaluate: evaluate,
    evalSource: evalSource,
    parse: parse,
    tokenize: tokenize
  };
});