import {Component, lazy, Suspense, useReducer, useState, type ReactNode} from 'react';
import {Expand, Link2, X} from 'lucide-react';
import {registry} from './registry.generated.ts';
import {
  initial,
  interactionKey,
  resolveInputs,
  updateInteraction,
  type Events,
  type Interaction,
  type Panel,
  type ResolvedView,
  type ViewTab,
} from './module-api.ts';
import {change, type Experiment, type Run} from './model.ts';
import {useMotion} from './motion/provider.tsx';
import {Expandable, usePortal} from './ui.tsx';

/** A module is loaded only when a visible and valid panel asks for it. */
const renderers = new Map([...registry].map(([id, item]) => [id, lazy(item.load)]));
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
    <Suspense fallback={<p className="empty">패널을 준비하는 중…</p>}>
      <Renderer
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
          <small title="동기화 그룹" className="row">
            <Link2 />
            {panel.sync_group}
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
export function VisualTab({
  exp,
  run,
  view,
  tab,
}: {
  exp: Experiment;
  run?: Run;
  view: ResolvedView;
  tab: ViewTab;
}) {
  const [groups, dispatch] = useReducer(updateInteraction, new Map());
  return (
    <div className="view-panels" data-layout={tab.layout} data-view={tab.id}>
      {tab.panels.length ? (
        tab.panels.map((panel) => (
          <ViewPanel key={panel.id} {...{exp, run, panel, view, groups, dispatch}} />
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
