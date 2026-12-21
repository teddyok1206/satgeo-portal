import test from 'node:test';
import assert from 'node:assert/strict';
import {
  approvedViewer,
  applicationPath,
  canSetAutomatic,
  counts,
  mergeSnapshot,
  duration,
  expireObservations,
  frameSandbox,
  matchesFilter,
  serviceFor,
  stateFor,
  status,
  unknown,
  validResponse,
  verifiedUrl,
  verifyNavigation,
  shouldPoll,
} from '../src/services.ts';

const service = {
  id: 'example',
  type: 'web',
  title: 'Mock',
  application_id: 'app',
  host: '127.0.0.1',
  port: 59599,
  url: 'http://127.0.0.1:59599/',
  capabilities: ['open', 'embed'],
  interval: 20,
  identity: {executable: 'fixture'},
  dependencies: [],
};
const app = {id: 'app', kind: 'simulation', title: 'Test', service_id: 'example'};
const state = {
  ...unknown,
  status: 'running',
  port: service.port,
  pid: 1,
  started_at: 1.5,
  checked_at: new Date().toISOString(),
  verified: true,
  responding: true,
};
const data = {applications: [app], services: [service], states: {example: state}};
test('only a matching verified web service may expose an application URL', () => {
  assert.equal(verifiedUrl(service, state), service.url);
  assert.equal(approvedViewer(data, service.url), service.url);
  for (const blocked of [
    {port: 1},
    {verified: false},
    {status: 'stopped'},
    {status: 'unknown'},
    {status: 'degraded'},
    {responding: false},
    {checked_at: '2000-01-01T00:00:00Z'},
  ]) {
    assert.equal(verifiedUrl(service, {...state, ...blocked}), undefined);
  }
  for (const invalid of [
    {host: 'localhost'},
    {url: 'http://example.test:59599/'},
    {url: 'http://user@127.0.0.1:59599/'},
    {type: 'api'},
    {capabilities: ['health']},
  ])
    assert.equal(verifiedUrl({...service, ...invalid}, state), undefined);
  assert.equal(approvedViewer(data, service.url + 'unregistered'), undefined);
  assert.equal(
    approvedViewer(data, service.url + '?exp=exam-018'),
    service.url + '?exp=exam-018',
  );
  for (const suffix of [
    '?exp=../../a',
    '?id=bad',
    '?exp=ok&redirect=/',
    '?exp=bad%20id',
    '?exp=ok#x',
    'other?exp=exam-018',
  ])
    assert.equal(approvedViewer(data, service.url + suffix), undefined);
});
test('an app requires reciprocal service registration', () => {
  assert.equal(applicationPath(app), '#/simulations/app');
  assert.equal(serviceFor(data, app), service);
  assert.equal(serviceFor(data, {...app, id: 'foreign'}), undefined);
  assert.equal(serviceFor(data, {...app, service_id: 'other'}), undefined);
  assert.ok(validResponse(data));
  assert.ok(!validResponse({...data, states: {example: {}}}));
});
test('unknown, stopped, attention and jobs stay distinct in the status bar', () => {
  assert.equal(status({...state, verified: false}), 'unknown');
  assert.equal(stateFor(data, 'constructor'), unknown);
  assert.deepEqual(counts(data), {running: 1, attention: 0, unknown: 0, jobs: undefined});
  const services = [service, {id: 'no-data'}, {id: 'warn'}, {id: 'stop'}, {id: 'alert'}];
  const states = {
    example: {...state, jobs: 2},
    warn: {status: 'degraded'},
    stop: {status: 'stopped'},
    alert: {status: 'unreachable'},
  };
  assert.deepEqual(counts({services, states}), {
    running: 1,
    attention: 2,
    unknown: 1,
    jobs: 2,
  });
  assert.equal(matchesFilter(states.warn, 'attention'), true);
  assert.equal(matchesFilter(states.stop, 'attention'), false);
  assert.equal(matchesFilter(unknown, 'jobs'), false);
  assert.equal(duration(61), '1분');
});
test('manual polling expires stale identity and never reuses previous authorization', () => {
  const expired = expireObservations(data, Date.now() + 121000);
  assert.equal(approvedViewer(expired, service.url), undefined);
  assert.equal(expired.states.example.verified, false);
  assert.equal(expired.states.example.status, 'unknown');
  assert.equal(state.verified, true);
});

test('opening requires live verification of the same process, endpoint and permission', async () => {
  const previous = {...state, embed: 'allowed'};
  const signal = new AbortController().signal;
  const verify = (current, embed = true) =>
    verifyNavigation(service, previous, embed, signal, async (url, options) => {
      assert.equal(url, '/api/services/example/verify');
      assert.equal(options.cache, 'no-store');
      assert.equal(options.method, 'GET');
      assert.equal(options.redirect, 'error');
      return {ok: true, json: async () => current};
    });
  assert.ok(await verify(previous));
  assert.ok(await verify({...previous, embed: 'blocked'}, false));
  for (const patch of [
    {pid: 2},
    {started_at: 2},
    {verified: false},
    {responding: false},
    {status: 'stopped'},
    {port: 7},
    {embed: 'unknown'},
    {pid: undefined},
    {started_at: undefined},
  ])
    assert.equal(await verify({...previous, ...patch}), false);
});
test('failed verification and interrupted launches never authorize navigation', async () => {
  const controller = new AbortController();
  for (const request of [
    async () => {
      throw Error();
    },
    async () => ({ok: false}),
    async () => ({ok: true, json: async () => null}),
  ])
    assert.equal(
      await verifyNavigation(service, state, false, controller.signal, request),
      false,
    );
  controller.abort();
  assert.equal(
    await verifyNavigation(service, state, false, controller.signal, async () => ({
      ok: true,
      json: async () => state,
    })),
    false,
  );
});
test('manual service polling is silent on visibility return and after retries', () => {
  assert.equal(shouldPoll(0, false, false, false), true);
  assert.equal(shouldPoll(0, true, false, false), false);
  assert.equal(shouldPoll(0, true, true, false), true);
  assert.equal(shouldPoll(0, true, false, true), false);
  assert.equal(shouldPoll(5, true, false, false), true);
  assert.equal(shouldPoll(5, true, false, true), false);
});

test('operational UI requires a verified owner and responsive web listener independently of engine state', () => {
  const live = {...service, observation: 'operational', operational: true};
  for (const status of ['starting', 'running', 'degraded']) {
    const open = {...state, status, management: {owned: true, generation: 'a'}};
    assert.equal(verifiedUrl(live, open), service.url);
    assert.equal(
      verifiedUrl(live, {...open, management: {owned: false, generation: 'a'}}),
      undefined,
    );
    assert.equal(verifiedUrl(live, {...open, management: {owned: true}}), undefined);
    assert.equal(verifiedUrl(live, {...open, responding: false}), undefined);
    assert.equal(verifiedUrl(live, {...open, status: 'stopped'}), undefined);
  }
});

test('a changed launch generation cannot inherit a pending navigation', async () => {
  const live = {...service, observation: 'operational', operational: true};
  const current = {...state, embed: 'allowed', management: {owned: true, generation: 'a'}};
  const verify = (generation) =>
    verifyNavigation(live, current, true, new AbortController().signal, async () => ({
      ok: true,
      json: async () => ({...current, management: {owned: true, generation}}),
    }));
  assert.equal(await verify('a'), true);
  assert.equal(await verify('b'), false);
  assert.equal(await verify(undefined), false);
});

test('invalid clocks, expired service checks and sleep cannot preserve active controls', () => {
  const now = Date.now();
  for (const checked_at of [
    'invalid',
    new Date(now + 6000).toISOString(),
    new Date(now - 95000).toISOString(),
  ]) {
    const stale = {...state, checked_at, management: {actions: ['restart']}};
    const expired = expireObservations({...data, states: {example: stale}}, now);
    assert.equal(expired.states.example.status, 'unknown');
    assert.equal(expired.states.example.management, undefined);
    assert.equal(expired.states.example.stale, true);
  }
});

test('a simultaneous individual check cannot suppress other services or change a new registry', () => {
  const now = Date.now();
  const second = {...service, id: 'another'};
  const snapshot = {
    ...data,
    services: [service, second],
    states: {example: state, another: {...state, pid: 5}},
  };
  const checked = {...unknown, error: 'verification failed'};
  const old = {...data, states: {example: checked}};
  const recent = new Set(['example']);
  const merged = mergeSnapshot(old, snapshot, recent, now);
  assert.equal(merged.states.example, checked);
  assert.equal(merged.states.another.pid, 5);
  assert.equal(
    mergeSnapshot(old, {...snapshot, build: 'new'}, recent, now).states.example,
    state,
  );
  assert.equal(
    mergeSnapshot(old, {...snapshot, services: [{...service, url: 'changed'}]}, recent, now)
      .states.example,
    state,
  );
  const earlier = {...unknown, checked_at: new Date(now - 30000).toISOString()};
  assert.equal(
    mergeSnapshot({...old, states: {example: earlier}}, snapshot, recent, now).states.example,
    state,
  );
});

test('an unavailable service can revoke automatic startup but cannot enable it', () => {
  const now = Date.now();
  const live = {...service, operational: true};
  const result = {
    ...unknown,
    checked_at: new Date(now).toISOString(),
    management: {actions: [], automatic: true},
  };
  assert.equal(canSetAutomatic(live, result, now), true);
  assert.equal(canSetAutomatic(service, result, now), false);
  assert.equal(canSetAutomatic(live, result, now + 100000), false);
  assert.equal(
    canSetAutomatic(live, {...result, management: {automatic: false}}, now),
    false,
  );
  assert.equal(
    canSetAutomatic(
      live,
      {...result, management: {automatic: false, generation: 'idle'}},
      now,
    ),
    true,
  );
});

test('only an explicitly authorized operational app may open sandboxed popups', () => {
  const live = {...service, operational: true};
  const granted = frameSandbox({...live, allow_popups: true});
  assert.equal(granted, frameSandbox(live) + ' allow-popups');
  assert.equal(granted.includes('allow-popups-to-escape-sandbox'), false);
  for (const sample of [
    undefined,
    service,
    live,
    {...service, allow_popups: true},
    {...live, allow_popups: 'true'},
  ]) {
    assert.equal(frameSandbox(sample).includes('allow-popups'), false);
  }
});
