import {
  Component,
  lazy,
  Suspense,
  useEffect,
  useReducer,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import {Expand, Link2, X} from 'lucide-react';
import {registry} from './registry.generated.ts';
import {
  initial,
  interactionKey,
  resolveInputs,
  updateInteraction,
  type Events,
  type Registration,
  type ModuleProps,
  type Interaction,
  type Panel,
  type ResolvedView,
  type ViewTab,
} from './module-api.ts';
import {change, type Experiment, type Run} from './model.ts';
import {useMotion} from './motion/provider.tsx';
import {recall, remember} from './preferences.ts';
import {useSave} from './use-save.ts';
import {
  linkedTime,
  panelRevision,
  restoreGroups,
  serialise,
  timeLink,
} from './science/restore.ts';
import {Expandable, usePortal} from './ui.tsx';

/** A module is loaded only when a visible and valid panel asks for it. */
function panelLoader(load: Registration['load']) {
  if (typeof window === 'undefined') return lazy(load);
  type Loaded = Awaited<ReturnType<typeof load>>;
  let cached: Loaded | undefined;
  // Suspense throttles successive reveals, leaving metadata events on detached
  // media. Mount validated browser panels when their local import is ready.
  return function PanelContent(props: ModuleProps) {
    const [ready, setReady] = useState(() => cached);
    const [failed, setFailed] = useState(false);
    useEffect(() => {
      if (ready) return;
      let active = true;
      load().then(
        (module) => {
          cached = module;
          if (active) setReady(module);
        },
        () => {
          if (active) setFailed(true);
        },
      );
      return () => {
        active = false;
      };
    }, [ready]);
    if (failed) return <Failure message="모듈을 불러오지 못했습니다. 보기를 다시 여세요." />;
    return ready ? <ready.default {...props} /> : <Loading />;
  };
}
function Loading() {
  return (
    <p role="status" className="empty">
      패널을 준비하는 중…
    </p>
  );
}
const renderers = new Map([...registry].map(([id, item]) => [id, panelLoader(item.load)]));
export const viewID = (tab: ViewTab) => 'view:' + tab.id;

function Failure({message}: {message: string}) {
  const {route} = usePortal();
  return (
    <div className="module-error" data-panel-error="" role="status">
      <p>{message}</p>
      <a href={change(route, {tab: 'results', artifact: undefined})}>기본 결과물 열기</a>
    </div>
  );
}
class Boundary extends Component<{children: ReactNode}, {failed: boolean}> {
  state = {failed: false};
  static getDerivedStateFromError() {
    return {failed: true};
  }
  render() {
    return this.state.failed ? (
      <Failure message="이 패널을 표시할 수 없습니다. 입력과 모듈 버전을 확인하세요." />
    ) : (
      this.props.children
    );
  }
}
interface PanelProps {
  revision: string;
  scope: string;
  synced: string;
  exp: Experiment;
  run?: Run;
  panel: Panel;
  view: ResolvedView;
  groups: Events;
  dispatch: (change: {key: string; event: Interaction}) => void;
}
function Body({
  exp,
  run,
  panel,
  view,
  groups,
  revision,
  scope,
  dispatch,
  expanded,
}: PanelProps & {expanded: boolean}) {
  const {level, spatial, visible, duration, distance, feedback} = useMotion();
  const module = registry.get(panel.module);
  const Renderer = renderers.get(panel.module);
  if (panel.error)
    return <Failure message={panel.origin + ' · ' + panel.id + ' · ' + panel.error} />;
  if (!module || !Renderer) return <Failure message="빌드에 등록되지 않은 모듈입니다." />;
  const {manifest} = module;
  const version = view.versions[panel.module];
  if (
    manifest.digest !== panel.digest ||
    (version && version !== manifest.version) ||
    (panel.version && panel.version !== manifest.version)
  )
    return <Failure message="등록된 모듈과 요청한 버전이 다릅니다." />;
  let inputs;
  try {
    inputs = resolveInputs(panel, manifest, exp, run);
  } catch {
    return <Failure message="선택한 실험 또는 실행에 사용할 수 있는 입력이 없습니다." />;
  }
  const key = interactionKey(panel);
  function emit(event: Interaction) {
    if (manifest.interactions.includes(event.type)) dispatch({key, event});
  }
  return (
    <Suspense fallback={<Loading />}>
      <Renderer
        memory={{scope, revision: JSON.stringify([revision, panel.id])}}
        motion={{level, spatial, visible, duration, distance, feedback}}
        inputs={inputs}
        config={{...manifest.defaults, ...panel.config}}
        state={groups.get(key) || initial}
        emit={emit}
        expanded={expanded}
      />
    </Suspense>
  );
}
function ViewPanel(props: PanelProps) {
  const {panel} = props;
  const [expanded, setExpanded] = useState(false);
  const manifest = registry.get(panel.module)?.manifest;
  const title =
    typeof panel.config?.title === 'string'
      ? panel.config.title
      : manifest?.name || panel.module;
  const body = (
    <section
      className="view-panel"
      data-scientific=""
      data-panel={panel.id}
      data-module={panel.module}
      data-sync-group={panel.sync_group}
    >
      <header className="row">
        <h3>{title}</h3>
        {panel.sync_group && (
          <small title={'동기화 그룹 · ' + panel.sync_group} className="row">
            <Link2 />
            {props.synced || panel.sync_group}
          </small>
        )}
        <button
          className="quiet"
          data-action={expanded ? 'collapse' : 'expand'}
          aria-label={expanded ? '닫기' : '패널 확대'}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? <X /> : <Expand />}
        </button>
      </header>
      <Boundary>
        <Body {...props} expanded={expanded} />
      </Boundary>
    </section>
  );
  return (
    <Expandable
      expanded={expanded}
      cls="expanded-panel"
      title={title}
      close={() => setExpanded(false)}
    >
      {body}
    </Expandable>
  );
}
type VisualProps = {exp: Experiment; run?: Run; view: ResolvedView; tab: ViewTab};

function syncLabel(tab: ViewTab, panel: Panel) {
  const events = registry.get(panel.module)?.manifest.interactions ?? [];
  const peers = tab.panels.filter(
    (p) => p.id !== panel.id && !p.error && p.sync_group === panel.sync_group,
  );
  const labels: Record<string, string> = {
    time: '시각',
    viewport: '상대 배율·이동',
    selection: '선택',
    hover: '포인터',
  };
  return events
    .filter((t) =>
      peers.some((p) => registry.get(p.module)?.manifest.interactions.includes(t)),
    )
    .map((k) => labels[k])
    .filter(Boolean)
    .join(' / ');
}

export function VisualTab(props: VisualProps) {
  const revision = panelRevision(props.exp, props.run, props.tab);
  return <Scene key={revision} revision={revision} {...props} />;
}

function Scene({exp, run, view, tab, revision}: VisualProps & {revision: string}) {
  const {catalog, route, updateQuery} = usePortal();
  const scope = catalog.workspace || 'session';
  const link = route.query.get('moment');
  const pending = useRef<string | undefined>(undefined);
  const [groups, send] = useReducer(updateInteraction, revision, () => {
    const states = restoreGroups(tab, recall(scope, 'scenes', revision));
    const initialTime = link && linkedTime(tab, run, link);
    return initialTime ? updateInteraction(states, initialTime) : states;
  });
  const dispatch: PanelProps['dispatch'] = (action) => {
    if (action.event.type === 'time')
      pending.current = timeLink(tab, action.key, run, action.event.value);
    send(action);
  };
  useSave(revision, groups, () => remember(scope, 'scenes', revision, serialise(groups)));
  useEffect(() => {
    if (!pending.current) return;
    const hash = location.hash;
    const timer = setTimeout(() => {
      if (!pending.current || location.hash !== hash) return;
      const wanted = pending.current;
      pending.current = undefined;
      if (link !== wanted) updateQuery?.(change(route, {moment: wanted}));
    }, 200);
    return () => clearTimeout(timer);
  }, [groups, link, route, updateQuery]);
  useEffect(() => {
    const target = link && linkedTime(tab, run, link);
    if (target && !pending.current) send(target);
  }, [link, tab, run]);
  return (
    <div className="view-panels" data-layout={tab.layout} data-view={tab.id}>
      {link && !linkedTime(tab, run, link) && (
        <p className="hint" role="alert">
          시각 링크의 실행 또는 입력이 변경되어 적용할 수 없습니다. 현재 자료의 시각을 다시
          선택하세요.
        </p>
      )}
      {tab.panels.length ? (
        tab.panels.map((panel) => (
          <ViewPanel
            key={panel.id}
            synced={panel.sync_group ? syncLabel(tab, panel) : ''}
            {...{exp, run, panel, view, groups, dispatch, revision, scope}}
          />
        ))
      ) : (
        <Failure message="현재 탭에 표시할 패널이 없습니다." />
      )}
    </div>
  );
}
export function Inspector({view}: {view: ResolvedView}) {
  return (
    <details className="view-inspector" data-effective-view="">
      <summary>
        적용된 보기 설정{view.issues.length ? ' · 확인 ' + view.issues.length + '건' : ''}
      </summary>
      {view.issues.map((msg, i) => (
        <p key={i} className="hint">
          {msg}
        </p>
      ))}
      {view.default_tab && (
        <p>
          첫 탭 <code>{view.default_tab}</code> · {view.default_origin}
        </p>
      )}
      <h3>설정 출처</h3>
      <ol>
        {view.sources.map((item, i) => (
          <li key={i}>
            <b>{item.scope}</b> <code>{item.path}</code>
            <code className="filepath">{item.sha256}</code>
          </li>
        ))}
      </ol>
      <h3>모듈 버전</h3>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>모듈</th>
              <th>색인</th>
              <th>현재 빌드</th>
            </tr>
          </thead>
          <tbody>
            {[...new Set([...Object.keys(view.versions), ...registry.keys()])].map((id) => (
              <tr key={id}>
                <th>
                  <code>{id}</code>
                </th>
                <td>{view.versions[id] || '—'}</td>
                <td>{registry.get(id)?.manifest.version || '미등록'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>병합된 탭과 패널</h3>
      <pre>{JSON.stringify(view.tabs, null, 2)}</pre>
    </details>
  );
}
