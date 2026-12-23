const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

// Use the same standalone script embedded in every offline report.
const context = {
  fields: {accuracy: '', rubric: '', hybrid_log: ''},
  model: r => r.model, harness: r => r.harness, available: c => !!c.trace
};
vm.runInNewContext(fs.readFileSync('forecasting/offline/assets/leaderboard.js', 'utf8'), context);
const {boardData, confidenceBins, scale} = context;
const runs = [
  {model: 'A', harness: 'Pi', metrics: {accuracy: {mean: .5}, hybrid_log: {mean: -1}},
    cases: [{rewards: {accuracy: 1, hybrid_log: -1}}, {rewards: {accuracy: 0}, review: {rubric: 80}}]},
  {model: 'B', harness: 'Codex', metrics: {accuracy: {mean: .8}, hybrid_log: {mean: null}},
    cases: [{rewards: {accuracy: .8}}, {rewards: {}, review: {rubric: 0}}]}
];

test('sorting uses the current scope and keeps original replay IDs', () => {
  const all = boardData(runs, false, 'accuracy', false);
  assert.deepEqual(all.rows.map(r => r.i), [1, 0]);
  assert.equal(all.comparable.accuracy, false);
  const shared = boardData(runs, true, 'accuracy', false);
  assert.deepEqual(shared.rows.map(r => r.i), [0, 1]);
  assert.deepEqual(shared.indices.accuracy, [0]);
  assert.deepEqual(shared.indices.rubric, [1]);
  assert.equal(shared.rows[1].metrics.rubric.mean, 0);
  assert.equal(shared.rows[0].metrics.hybrid_log.mean, null);
  assert.equal(runs[0].metrics.accuracy.mean, .5);
});

test('missing scores stay last in both directions, ties keep input order', () => {
  for (const asc of [false, true]) {
    assert.equal(boardData(runs, false, 'hybrid_log', asc).rows[0].i, 0);
    assert.equal(boardData(runs, true, 'hybrid_log', asc).rows[0].i, 0);
    assert.equal(boardData(runs, false, 'harness', asc).rows[0].i, asc ? 1 : 0);
  }
  assert.ok(Number.isFinite(scale([1, 1], 'accuracy').position(1)));
});

test('confidence bins respect fractional hits, boundaries and unsettled questions', () => {
  const trial = (p, accuracy) => ({probabilities: {A: p, B: 1-p}, rewards: {accuracy}});
  const bins = confidenceBins([trial(.5, .5), trial(.6, 1), trial(.69, 0), trial(.8), trial(1, 1)]);
  assert.equal(bins[0].accuracy, .5);
  assert.equal(bins[1].n, 2);
  assert.equal(bins[1].accuracy, .5);
  assert.equal(bins[3].accuracy, null);
  assert.equal(bins[4].confidence, 1);
});
