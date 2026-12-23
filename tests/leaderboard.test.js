const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

// Use the same standalone script embedded in every offline report.
const context = {
  fields: {accuracy: '', rubric: '', hybrid_log: '', token_efficiency: '', turn_efficiency: ''},
  model: r => r.model, harness: r => r.harness, available: c => !!c.trace
};
vm.runInNewContext(fs.readFileSync('forecasting/offline/assets/leaderboard.js', 'utf8'), context);
const {boardData, confidenceBins, metricLabels, sameQuestions, scale, valueFor} = context;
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

test('efficiency pools Brier reward over measured usage, with independent common sets', () => {
  const sample = (brier_reward, tokens, turns) => ({rewards: {brier_reward}, usage: {tokens, turns}});
  const metered = [
    {model: 'A', harness: 'Pi', metrics: {}, cases: [
      sample(.8, 100000, 4), sample(.2, 900000, 6), sample(.5, 200000, 10), sample(null, 50, 4)]},
    {model: 'B', harness: 'Codex', metrics: {}, cases: [
      sample(.7, 350000, 7), sample(.6, null, 3), sample(0, 50000, 0), sample(.1, 200000, 2)]}
  ];
  const all = boardData(metered, false, 'token_efficiency', false);
  const a = all.rows.find(row => row.i === 0);
  assert.equal(a.metrics.token_efficiency.mean, 1.25);
  assert.equal(a.metrics.token_efficiency.per_case, 400000);
  assert.equal(a.metrics.turn_efficiency.mean, .75);
  assert.equal(valueFor(a.r.cases[0], 'token_efficiency'), 8);
  const shared = boardData(metered, true, 'token_efficiency', false);
  assert.deepEqual(shared.indices.token_efficiency, [0, 2]);
  assert.deepEqual(shared.indices.turn_efficiency, [0, 1]);
  assert.equal(shared.rows[0].i, 0);
  assert.equal(shared.rows[0].metrics.token_efficiency.total, 300000);
  assert.equal(shared.rows[0].metrics.token_efficiency.per_case, 150000);
  assert.equal(shared.rows[0].metrics.turn_efficiency.mean, 1);
  assert.equal(shared.rows[1].metrics.token_efficiency.n, 2);
  assert.equal(boardData(metered, true, 'turn_efficiency', false).rows[0].i, 1);
  assert.equal(boardData(metered, true, 'turn_efficiency', true).rows[0].i, 0);
  assert.equal(metricLabels(metered).rubric, undefined);
  for (const name of ['token_efficiency', 'turn_efficiency']) {
    assert.ok(metricLabels(metered)[name]);
    const axis = scale([2, 5], name);
    assert.ok(axis.position(5) > axis.position(2) && axis.position(5) <= 100);
  }
});

test('legacy runs do not acquire imaginary usage or zero-valued scores', () => {
  const labels = metricLabels(runs);
  assert.equal(labels.token_efficiency, undefined);
  assert.equal(labels.turn_efficiency, undefined);
  const rows = boardData(runs, true, 'turn_efficiency', false).rows;
  assert.equal(rows[0].metrics.turn_efficiency.mean, null);
  assert.equal(rows[0].metrics.turn_efficiency.per_case, null);
  assert.equal(valueFor({rewards: {brier_reward: .7}, usage: null}, 'token_efficiency'), null);
});

function forecast(model, ps, groups = []) {
  return {model, dataset: 'worlds', snapshot: 'v2', policy: {lambda: .5, epsilon: 1e-6},
    cases: ps.map((p, i) => ({
      id: 'q'+i, task_group: groups[i], options: ['A', 'B'], winner: 'A',
      probabilities: {A: p, B: 1-p}, rewards: {valid: 1, settled: 1, brier_reward: 1-(1-p)**2}
    }))};
}

test('observations count each shared question once and keep original case and run IDs', () => {
  const a = forecast('a', [.8, .3, .2, .5, .1, .1, .1]);
  const b = forecast('b', [.7, .2, .9, .4, 1, 1, 1]);
  b.policy = {epsilon: 1e-6, lambda: .5};
  a.cases[4].failure = 'timeout';
  b.cases[5].rewards.settled = 0;
  a.cases[6].rewards.brier_reward = null;
  const data = sameQuestions([a, forecast(null, [.5]), b]);
  assert.equal(data.n, 4);
  assert.equal(data.agents, 2);
  assert.deepEqual({...data.counts}, {right: 1, wrong: 1, split: 1, tied: 1});
  assert.equal(data.widest.j, 2);
  assert.equal(data.widest.i, 2);
  assert.equal(data.widest.option, 'A');
  assert.equal(data.widest.lo, .2);
  assert.equal(data.widest.hi, .9);
  assert.equal(data.stability, null);
});

test('observations require multiple comparable runs and at least one shared settled question', () => {
  const a = forecast('a', [.8]);
  const b = forecast('b', [.8]);
  assert.equal(sameQuestions([a, forecast(null, [.5])]), null);
  for (const change of [{dataset: 'other'}, {snapshot: 'v1'}, {policy: {lambda: 1}}, {policy: null}]) {
    assert.equal(sameQuestions([a, {...b, ...change}]), null);
  }
  assert.equal(sameQuestions([a,b]).widest, null);
  for (const change of [{id: 'other'}, {winner: 'B'}, {probabilities: null}, {rewards: {}}]) {
    assert.equal(sameQuestions([a, {...b, cases: [{...b.cases[0], ...change}]}]), null);
  }
});

test('different losing picks count as a split, tied top choices stay separate', () => {
  const a = forecast('a', [.1, .1]), b = forecast('b', [.1, .1]);
  for (const c of [...a.cases, ...b.cases]) c.options.push('C');
  for (const c of a.cases) c.probabilities = {A: .1, B: .6, C: .3};
  b.cases[0].probabilities = {A: .1, B: .2, C: .7};
  b.cases[1].probabilities = {A: .1, B: .45, C: .45};
  const data = sameQuestions([a,b]);
  assert.deepEqual({...data.counts}, {right: 0, wrong: 0, split: 1, tied: 1});
  assert.equal(data.widest.option, 'B');
});

test('leave-one-match-out removes whole groups and credits both co-leaders', () => {
  const groups = ['Q1','Q1','Q2','F'];
  const a = forecast('a', [.9, .5, .2, .5], groups);
  const b = forecast('b', [.2, .5, .9, .5], groups);
  const result = sameQuestions([a,b]).stability;
  assert.equal(result.n, 3);
  assert.deepEqual(result.leaders.map(r => [r.i,r.n]), [[0,2],[1,2]]);
  b.cases[1].task_group = 'other';
  assert.equal(sameQuestions([a,b]).stability, null);
  assert.equal(sameQuestions([forecast('a',[1],['F']), forecast('b',[0],['F'])]).stability, null);
});

test('the task filter preserves replay indices and scopes coverage, scores and disagreement together', () => {
  const agents = [forecast('alpha', [1, .3, .6]), forecast('beta', [.1, .6, .7])];
  for (const agent of agents) agent.cases.forEach((c, j) => {
    c.category = j === 1 ? 'game_winner' : 'series_winner';
    c.usage = {tokens: 100000, turns: 5};
    c.rewards.accuracy = c.probabilities.A > .5 ? 1 : 0;
    c.trace = j < 2;
  });
  for (const shared of [true, false]) {
    const board = boardData(agents, shared, 'accuracy', false, 'game_winner');
    assert.deepEqual(board.indices.accuracy, [1]);
    assert.equal(board.rows[0].i, 1);
    assert.equal(board.rows[0].submitted, 1);
    assert.equal(board.rows[1].atif, 1);
    assert.equal(board.rows[0].metrics.token_efficiency.total, 100000);
    assert.equal(board.rows[1].metrics.accuracy.mean, 0);
  }
  const observed = sameQuestions(agents, 'game_winner');
  assert.equal(observed.n, 1);
  assert.equal(observed.widest.j, 1);
  assert.equal(sameQuestions(agents, 'series_winner').n, 2);
});
