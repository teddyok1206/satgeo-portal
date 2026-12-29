import assert from 'node:assert/strict';
import {renderToStaticMarkup} from 'react-dom/server';
import {Context} from '../src/ui.tsx';
import {Overview, ProjectPage, Experiments, Detail, Outputs} from '../src/research.tsx';
import {Compare} from '../src/compare.tsx';
import {Graph} from '../src/graph.tsx';
import {StoragePage} from '../src/storage.tsx';
import {route} from '../src/model.ts';
import {Paper} from '../src/frame.tsx';
import {LibraryView} from '../src/library.tsx';

const markup = renderToStaticMarkup(
  <Paper
    text={
      '# Title\n\n*Draft*\n\n## Abstract\n\n$x$\n\n## 1. Introduction\n\n## 2. Methods\n\n$$\ny=x\n$$\n![figure](https://example.invalid/image.png)\n[notes](notes.md)'
    }
  />,
);
assert.ok(
  markup.includes('paper-math') &&
    markup.includes('2. Methods') &&
    markup.includes('<em>Draft</em>'),
);
assert.ok(!markup.includes('<img') && !markup.includes('href='));

const unsafe = '<img src=x onerror="alert(1)">';
const library = renderToStaticMarkup(
  <LibraryView
    onRefresh={() => {}}
    data={{
      project_id: 'test-project',
      issues: [],
      groups: [
        {
          owner: 'projects/test-project',
          path: 'datasheets',
          label: 'Datasheets',
          exists: true,
          left_out: 2,
          files: [
            {
              id: '0123456789abcdef',
              name: unsafe + '.pdf',
              path: 'datasheets/radio/' + unsafe + '.pdf',
              type: 'pdf',
              size: 1,
              modified: '2026-01-01T00:00:00+00:00',
            },
          ],
        },
        {
          owner: 'projects/test-project',
          path: 'literature',
          label: 'Papers',
          exists: false,
          left_out: 0,
          files: [],
        },
      ],
    }}
  />,
);
assert.ok(!library.includes('<img') && library.includes('열기') && library.includes('radio'));
assert.ok(library.includes('폴더가 없습니다') && library.includes('제외한 파일 2개'));
const project = {
  id: 'test-project',
  title: 'Fixture',
  path: 'projects/test-project',
  description: unsafe,
  viewer: 'javascript:alert(1)',
};
const metric = {unit: 'm', condition: 'test', direction: 'min', value: 1};
const file = {
  id: 'fixture-file',
  preview: 'image',
  kind: 'figure',
  title: 'Figure A',
  path: 'charts/example.png',
  size: 4096,
  modified: '2026-01-01',
};
const experiment = {
  project_id: project.id,
  key: project.id + '/EX-001',
  experiment_id: 'EX-001',
  series_id: 'EX',
  title: unsafe,
  path: 'projects/test-project/experiments/EX-001',
  status: 'partial',
  configuration: {scale: 40},
  parameters: {setting: 'night'},
  metrics: {},
  artifacts: [],
  objective: 'test question',
  datasets: ['Synthetic'],
  parent_experiments: [],
  runs: [
    {
      run_id: 'r01',
      status: 'completed',
      configuration: {},
      parameters: {},
      artifacts: [file],
      metrics: {distance: {...metric, value: 2}},
    },
    {
      run_id: 'r02',
      status: 'completed',
      configuration: {scale: 20},
      parameters: {},
      artifacts: [],
      metrics: {distance: metric},
    },
  ],
};
const projectNode = {
  id: 'project:' + project.id,
  kind: 'project',
  label: project.title,
  project_id: project.id,
};
const experimentNode = {
  id: 'experiment:' + experiment.key,
  kind: 'experiment',
  label: experiment.experiment_id,
  project_id: project.id,
  experiment_key: experiment.key,
};
const catalog = {
  projects: [project],
  experiments: [experiment],
  indexed_at: '2026-01-01',
  issues: [],
  graph: {
    nodes: [projectNode, experimentNode],
    edges: [{source: experimentNode.id, target: projectNode.id, type: 'included_in'}],
  },
  storage: [
    {
      id: 'internal',
      title: 'Mock device',
      status: 'unknown',
      source: 'offline fixture',
      entries: [{path: project.path, project_id: project.id}],
      missing: [],
    },
  ],
};

function render(hash, page, expected) {
  globalThis.location = {hash};
  const value = {catalog, route: route(hash), checked: [], setChecked: () => {}};
  const html = renderToStaticMarkup(
    <Context.Provider value={value}>{page}</Context.Provider>,
  );
  for (const part of expected) assert.ok(html.includes(part), hash + ' missing ' + part);
  assert.ok(!html.includes('<img src=x'));
  assert.ok(!html.includes('javascript:'));
  return html;
}
render('#/overview', <Overview />, ['최근 실험', 'Figure A', 'EX-001', '부분 완료']);
render('#/projects/test-project', <ProjectPage project={project} />, [
  '&lt;img',
  '관련 실험',
]);
assert.ok(!render('#/projects', <ProjectPage />, ['프로젝트']).includes('기존 폴더 연결'));
catalog.project_links = true;
render('#/projects', <ProjectPage />, ['기존 폴더 연결', '연결 관리']);
render(
  '#/projects/test-project',
  <ProjectPage
    project={{
      ...project,
      direct: true,
      status: 'planned',
      project_type: 'laboratory_assignment',
    }}
  />,
  ['원본 직접 감시', '읽기 전용', '계획 중', '연구실 과제'],
);
render(
  '#/projects/test-project?tab=frame',
  <ProjectPage project={{...project, frame: true}} />,
  ['논문 초안', 'frame.md', '프로젝트 섹션'],
);
render('#/projects/test-project?tab=frame', <ProjectPage project={project} />, [
  '연결된 원고가 없습니다',
]);
delete catalog.project_links;
render('#/experiments', <Experiments />, ['실험 목록', 'EX-001']);
render(
  '#/experiments/test-project/EX-001?run=r01&tab=results',
  <Detail experiment={experiment} />,
  ['/api/artifacts/fixture-file', 'Figure A'],
);
render(
  '#/experiments/test-project/EX-001?run=r02&tab=metrics',
  <Detail experiment={experiment} />,
  ['실행 지표', 'distance'],
);
render('#/experiments/test-project/EX-001?run=unknown', <Detail experiment={experiment} />, [
  '등록되지 않은 실행',
]);
render(
  '#/experiments/test-project/EX-001?run=r02&tab=results&artifact=fixture-file',
  <Detail experiment={experiment} />,
  ['현재 색인에서 찾을 수 없습니다'],
);
render('#/compare?a=test-project/EX-001&ra=r01&b=test-project/EX-001&rb=r02', <Compare />, [
  '파라미터 차이',
  '설정 차이',
  '개선',
  'Figure A',
]);
render('#/graph?local=1&node=experiment:test-project/EX-001', <Graph />, [
  'EX-001',
  '백링크',
  'included_in',
]);
render('#/storage', <StoragePage />, ['Mock device', '미확인', 'test-project']);
render('#/outputs', <Outputs />, ['Figure A', 'run=r01']);

experiment.metrics = {distance: metric};
const inactive = experiment.runs[1];
for (const status of ['failed', 'planned', 'interrupted', 'partial']) {
  inactive.status = status;
  const compared = render(
    '#/compare?a=test-project/EX-001&ra=r01&b=test-project/EX-001&rb=r02',
    <Compare />,
    ['판정 보류', '실험 공통 지표', '선택한 실행의 판정에서 제외'],
  );
  assert.doesNotMatch(compared, /개선|악화|동일/);
}
inactive.metrics = {};
inactive.status = 'completed';
const noMetrics = render(
  '#/compare?a=test-project/EX-001&ra=r01&b=test-project/EX-001&rb=r02',
  <Compare />,
  ['누락', '판정 보류'],
);
assert.doesNotMatch(noMetrics, /개선|악화|동일/);
inactive.status = 'failed';
const detail = render(
  '#/experiments/test-project/EX-001?run=r02',
  <Detail experiment={experiment} />,
  ['실행 상태', '실패', '실험 공통 지표'],
);
assert.doesNotMatch(detail, /실행 지표/);

// Exercise the extension tab through React's streaming renderer, including lazy imports.
import {renderToPipeableStream} from 'react-dom/server';
import {Writable} from 'node:stream';
const panel = (id, module, inputs, extra = {}) => ({
  id,
  module,
  inputs,
  version: '1.0.0',
  config: {},
  ...extra,
});
const view = {
  schema_version: 1,
  versions: {'metrics-table': '1.0.0'},
  issues: [],
  sources: [{scope: 'experiment', path: 'mock/view.yaml', sha256: 'sample'}],
  tabs: [
    {
      id: 'lab',
      title: '모듈 보기',
      layout: 'vertical',
      panels: [
        panel('left', 'image-viewer', {image: file.id}, {sync_group: 'example'}),
        panel('right', 'image-viewer', {image: file.id}, {sync_group: 'example'}),
        panel('compare', 'image-comparison', {left: file.id, right: file.id}),
        panel('table', 'metrics-table', {metrics: '$metrics'}),
        panel('plot', 'interactive-plot', {metrics: '$metrics'}),
        panel('absent', 'unregistered', {}),
        panel('incompatible', 'metrics-table', {metrics: '$metrics'}, {version: '5.0.0'}),
        panel('bad', 'image-viewer', {image: 'different-run'}),
        panel('invalid', 'metrics-table', {}, {error: '설정 오류'}),
      ],
    },
  ],
};
const exp = {...experiment, view};
function streamed(tree) {
  return new Promise((resolve, reject) => {
    let html = '';
    const target = new Writable({
      write(chunk, encoding, next) {
        html += chunk.toString();
        next();
      },
    });
    target.on('finish', () => resolve(html));
    const stream = renderToPipeableStream(tree, {
      onAllReady() {
        stream.pipe(target);
      },
      onError: reject,
    });
  });
}
const hash = '#/experiments/test-project/EX-001?run=r01&tab=view:lab';
const pending = streamed(
  <Context.Provider value={{catalog, route: route(hash), checked: [], setChecked: () => {}}}>
    <Detail experiment={exp} />
  </Context.Provider>,
);
const ensureCompletion = setTimeout(() => {
  throw new Error('Module rendering timed out');
}, 5000);
pending
  .then((html) => {
    clearTimeout(ensureCompletion);

    for (const text of [
      '모듈 보기',
      '적용된 보기 설정',
      'mock/view.yaml',
      'data-view="lab"',
      'data-plot-info',
      'data-metric="distance"',
      '버전이 다릅니다',
      '설정 오류',
      '빌드에 등록되지 않은 모듈',
      '기본 결과물 열기',
      '관련 연구',
    ])
      assert.ok(html.includes(text), text);
    for (const [needle, count] of [
      ['data-viewport=', 4],
      ['data-sync-group="example"', 2],
      ['data-panel-error=', 4],
      ['data-action="expand"', 9],
    ])
      assert.equal(html.split(needle).length - 1, count);
  })
  .catch((error) => {
    clearTimeout(ensureCompletion);
    console.error(error);
    process.exitCode = 1;
  });

import {MonitorContext} from '../src/monitor.tsx';
import {Applications, Services, Settings, StatusLinks} from '../src/applications.tsx';
import {unknown} from '../src/services.ts';
const system = {
  id: 'demo-system',
  kind: 'system',
  signals: {collector: 'demo-collector', api: 'demo-api'},
  title: 'Test App',
  service_id: 'demo-web',
};
const simulation = {
  id: 'demo-sim',
  kind: 'simulation',
  title: 'Test Sim',
  service_id: 'demo-sim-web',
  experiment_keys: [experiment.key],
};
const service = {
  id: 'demo-web',
  title: 'Test UI',
  warning: 'Test warning & <code>',
  application_id: 'demo-system',
  type: 'web',
  port: 59599,
  host: '127.0.0.1',
  url: 'http://127.0.0.1:59599/',
  identity: {executable: 'fixture'},
  dependencies: [],
  capabilities: ['open', 'embed'],
  interval: 30,
};
const state = {
  ...unknown,
  pid: 1,
  started_at: 1.5,
  checked_at: new Date().toISOString(),
  verified: true,
  status: 'running',
  responding: true,
  embed: 'allowed',
  history: [
    {at: 't', cpu_percent: 3},
    {at: 't2', cpu_percent: 2},
  ],
};
const data = {
  applications: [system, simulation],
  services: [service],
  states: {'demo-web': state},
};
function monitored(hash, body, expected, snapshot = data) {
  const panel = (
    <MonitorContext.Provider
      value={{data: snapshot, pending: false, failed: false, poll: 30}}
    >
      {body}
    </MonitorContext.Provider>
  );
  return render(hash, panel, expected);
}
monitored('#/overview', <Overview />, [
  'data-overview-area="systems"',
  'data-overview-area="simulations"',
  'Test App',
  'Test Sim',
]);
monitored('#/services', <Services />, ['Test UI', 'data-status="running"']);
monitored('#/services/demo-web', <Services />, [
  'data-service-detail="demo-web"',
  'data-app-warning',
  'data-launch-warning',
  'Test warning &amp; &lt;code&gt;',
  'data-app-signals',
  '최근 추이',
  '수집 감독',
  '실행 위치',
  '승인된 로그가 없습니다',
]);
monitored('#/settings', <Settings />, ['data-poll-interval', '수동 조회']);
monitored('#/simulations/demo-sim', <Applications />, ['Test Sim', 'EX-001']);
monitored('#/overview', <StatusLinks storage={catalog.storage} />, [
  'data-status-link="external"',
  '실행 작업',
]);
const appHtml = monitored('#/systems/demo-system', <Applications />, [
  'data-application="demo-system"',
  'data-app-signals',
  'data-app-warning',
  'data-launch-warning',
  'data-action="open-app"',
  'data-action="new-tab"',
  '데이터베이스',
  '마지막 LLM 분석',
]);
assert.doesNotMatch(appHtml, /<iframe|href="http:/);
assert.ok(appHtml.indexOf('data-app-warning') < appHtml.indexOf('data-action="open-app"'));
assert.match(appHtml, /<button data-action="new-tab"/);
const blocked = monitored('#/systems/demo-system', <Applications />, ['연결을 차단'], {
  ...data,
  states: {'demo-web': {...state, verified: false}},
});
assert.doesNotMatch(blocked, /new-tab|<iframe|http:\/\/127\.0\.0\.1/);
