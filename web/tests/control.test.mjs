import test from 'node:test';
import assert from 'node:assert/strict';
import {canOpenRequested, matchesFilter, verifiedUrl} from '../src/services.ts';

test('on-demand embedding follows only a recent explicit request for the same generation', () => {
  const request = {generation: 'current', expires: Date.now() + 10000};
  const state = {
    status: 'running',
    verified: true,
    responding: true,
    embed: 'allowed',
    management: {policy: 'on_demand', generation: request.generation, owned: true},
  };
  assert.equal(canOpenRequested(request, state), true);
  assert.equal(canOpenRequested(undefined, state), false);
  assert.equal(canOpenRequested({...request, expires: 0}, state), false);
  assert.equal(canOpenRequested({...request, generation: 'other'}, state), false);
  for (const patch of [
    {status: 'starting'},
    {responding: false},
    {verified: false},
    {embed: 'blocked'},
    {management: {...state.management, owned: false}},
    {management: {...state.management, policy: 'manual'}},
  ]) {
    assert.equal(canOpenRequested(request, {...state, ...patch}), false);
  }
});

test('a failed or stopping service has no web entry and failure counts towards attention', () => {
  const service = {type: 'web', capabilities: ['open'], url: 'http://127.0.0.1:9999/'};
  assert.equal(matchesFilter({status: 'failed'}, 'attention'), true);
  assert.equal(matchesFilter({status: 'stopping'}, 'attention'), false);
  for (const status of ['failed', 'stopping']) {
    assert.equal(verifiedUrl(service, {status, verified: true, responding: true}), undefined);
  }
});
