// Parity harness: reads {mode, fields, formulas} on stdin, writes JSON on stdout.
const fs = require('fs');
const TM = require(process.argv[2]);
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {};
if (payload.mode === 'evaluate') {
  out.results = payload.formulas.map(src => TM.evalSource(src, payload.fields));
} else if (payload.mode === 'parse') {
  out.results = {};
  for (const src of payload.formulas) {
    try { TM.parse(src); out.results[src] = 'ok'; }
    catch (e) { out.results[src] = e.name === 'FormulaError' ? 'error' : 'unexpected:' + e.name; }
  }
}
process.stdout.write(JSON.stringify(out.results));