// Exercise the actual TS import boundary without a browser or model calls.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
const filename = path.join(__dirname, '../src/features/agentic-editor/experimentEvidence.ts');
const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), { compilerOptions: {
  module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
} }).outputText;
const instance = new Module(filename, module);
instance.filename = filename; instance.paths = Module._nodeModulePaths(path.dirname(filename));
instance._compile(compiled, filename);
const { parseExperiment, firstDrift } = instance.exports;
const metric = (value, status = value === null ? 'unverified' : 'passed') => ({ value, status, source: 'fixture', evidenceId: 'test' });
function fixture() {
  return { formalExperiment: false, episodes: [{ episodeId: 'test', method: 'fixture', formalExperiment: false, rounds: [{ round: 1, action: 'test', evidence: {
    formalExperiment: false, format: 'verified-fidelity-v2',
    metrics: { goalCompletionRate: metric(1), activeGoalRetentionRate: metric(1), unauthorizedChangeCount: metric(0),
      protectedStateRetentionRate: metric(1), functionalRegressionRate: metric(null), layoutNonTargetShift: metric(null) },
    activeGoals: 1, verifiedGoals: 1, unknownGoals: [],
    goalChecks: [{ id: 'new', passed: true, source: 'task', evidenceId: 'new' }],
    historyChecks: [{ id: 'old', passed: true, source: 'task', evidenceId: 'old' }], functionalChecks: [], snapshotDiff: [], authorizedDiff: [],
  } }] }] };
}
let count = 0;
function test(name, body) { body(); count++; console.log('PASS ' + name); }
test('Valid nonformal evidence parses and unknown function stays null', () => {
  const p = parseExperiment(JSON.stringify(fixture())); assert.equal(p.episodes[0].rounds[0].evidence.metrics.functionalRegressionRate.value, null);
  assert.equal(firstDrift(p.episodes[0].rounds), null);
});
test('Formal claims cannot enter the fixture importer', () => { const p = fixture(); p.formalExperiment = true; assert.throws(() => parseExperiment(JSON.stringify(p))); });
test('Child formal claims rejected', () => { const p = fixture(); p.episodes[0].rounds[0].evidence.formalExperiment = true; assert.throws(() => parseExperiment(JSON.stringify(p))); });
test('Passing null measurement rejected', () => { const p = fixture(); p.episodes[0].rounds[0].evidence.metrics.layoutNonTargetShift.status = 'passed'; assert.throws(() => parseExperiment(JSON.stringify(p))); });
test('Mismatched truth and claimed rate rejected', () => { const p = fixture(); p.episodes[0].rounds[0].evidence.goalChecks[0].passed = false; assert.throws(() => parseExperiment(JSON.stringify(p))); });
test('Unknown function cannot be reported as success', () => { const p = fixture(); p.episodes[0].rounds[0].evidence.metrics.functionalRegressionRate = metric(1); assert.throws(() => parseExperiment(JSON.stringify(p))); });
test('False coverage rejected', () => { const p = fixture(); p.episodes[0].rounds[0].evidence.verifiedGoals = 0; assert.throws(() => parseExperiment(JSON.stringify(p))); });
test('Duplicate rounds rejected', () => { const p = fixture(); p.episodes[0].rounds.push(p.episodes[0].rounds[0]); assert.throws(() => parseExperiment(JSON.stringify(p))); });
test('Missing metrics rejected', () => { const p = fixture(); delete p.episodes[0].rounds[0].evidence.metrics.goalCompletionRate; assert.throws(() => parseExperiment(JSON.stringify(p))); });
test('Exact failure round comes from independent checks', () => {
  const p = fixture(); const r = JSON.parse(JSON.stringify(p.episodes[0].rounds[0])); r.round = 2;
  r.evidence.historyChecks[0].passed = false; r.evidence.metrics.activeGoalRetentionRate = metric(0, 'failed'); p.episodes[0].rounds.push(r);
  assert.equal(firstDrift(parseExperiment(JSON.stringify(p)).episodes[0].rounds), 2);
});
console.log(JSON.stringify({ passed: true, checks: count, scope: 'nonformal evidence import and provenance consistency' }));
