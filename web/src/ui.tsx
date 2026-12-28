import {moveFocus} from './keys.tsx';
import {useIndicator} from './motion/hooks.ts';
import {useMonitor} from './monitor.tsx';
import {viewerTarget, stateFor} from './services.ts';
import {NewTab, LaunchWarning} from './web-access.tsx';
import {
  createContext,
  useContext,
  useState,
  useRef,
  useEffect,
  type CSSProperties,
  type ReactNode,
} from 'react';
import {
  ArrowUpRight,
  Table2,
  Files,
  FileText,
  Image,
  GitCompareArrows,
  X,
  Command,
  PanelsTopLeft,
  Waypoints,
  Folder,
  HardDrive,
  BookOpen,
  Presentation,
  Code2,
  FlaskConical,
  Database,
  Network,
  Router,
  Compass,
  GitBranch,
  type LucideIcon,
} from 'lucide-react';
import {
  bytes,
  usage,
  capacitySource,
  change,
  choose,
  comparison,
  date,
  display,
  link,
  neighbors,
  relationLabels,
  newestFirst,
  same,
  statuses,
  target,
  type Catalog,
  type Choice,
  type Experiment,
  type Route,
  type Run,
  type Storage,
} from './model.ts';

export interface Workspace {
  catalog: Catalog;
  route: Route;
  checked: Choice[];
  setChecked: (next: Choice[]) => void;
  arrivals?: ReadonlySet<string>;
  lastExperiment?: string;
  recent?: string[];
  toggleFocus?: () => void;
  resetPanels?: () => void;
  showKeys?: () => void;
  updateQuery?: (hash: string) => void;
}
export const Context = createContext<Workspace | null>(null);
export const usePortal = () => useContext(Context)!;
export const icons: Record<string, LucideIcon> = {
  page: PanelsTopLeft,
  command: Command,
  project: Folder,
  plan: Compass,
  decision: GitBranch,
  experiment: FlaskConical,
  report: FileText,
  output: Files,
  figure: Image,
  table: Table2,
  dataset: Database,
  code: Code2,
  system: Router,
  presentation: Presentation,
  manuscript: BookOpen,
};
export function Glyph({kind}: {kind: string}) {
  const Icon = Object.hasOwn(icons, kind) ? icons[kind] : Waypoints;
  return <Icon />;
}
export function Status({value}: {value: string}) {
  return (
    <span className="status" data-state={value.toLowerCase()}>
      <i />
      {display(statuses, value)}
    </span>
  );
}
export function Empty({children}: {children: ReactNode}) {
  return <p className="empty">{children}</p>;
}
export function Head({children, actions}: {children: ReactNode; actions?: ReactNode}) {
  return (
    <header className="page-heading">
      <h1>{children}</h1>
      <div className="row">{actions}</div>
    </header>
  );
}
export function Section({
  children,
  href,
  label = '모두 보기',
}: {
  children: ReactNode;
  href?: string;
  label?: string;
}) {
  return (
    <div className="section-heading">
      <h2>{children}</h2>
      {href && (
        <a className="subtle row" href={href}>
          {label}
          <ArrowUpRight />
        </a>
      )}
    </div>
  );
}
export function Viewer({url}: {url?: string}) {
  const {data} = useMonitor();
  const target = viewerTarget(data, url);
  if (!url) return null;
  if (!target)
    return (
      <a href="#/services" className="button" title="검증된 서비스에만 연결합니다.">
        뷰어 상태 확인
      </a>
    );
  return (
    <>
      {target.service.warning && <LaunchWarning service={target.service} />}
      <NewTab
        service={target.service}
        state={stateFor(data, target.service.id)}
        url={target.href}
        label="전용 뷰어"
      />
    </>
  );
}
export function GraphLink({id, local = true}: {id: string; local?: boolean}) {
  return (
    <a
      className="button"
      href={link('graph', '', {node: id, local: local ? '1' : undefined})}
    >
      <Network />
      관계 그래프
    </a>
  );
}
export function Select({
  title,
  value,
  options,
  select,
  empty,
}: {
  title: string;
  value: string;
  options: [string, string][];
  select: (id: string) => void;
  empty?: string;
}) {
  return (
    <select
      aria-label={title}
      value={value}
      title={title}
      onChange={(event) => select(event.target.value)}
    >
      {empty && <option value="">{empty}</option>}
      {options.map(([key, text]) => (
        <option value={key} key={key}>
          {text}
        </option>
      ))}
    </select>
  );
}
export function RunSelect({
  experiment,
  run,
  onChange,
  label = '실행 선택',
}: {
  experiment: Experiment;
  run?: Run;
  onChange: (id: string) => void;
  label?: string;
}) {
  if (!experiment.runs.length) return null;
  return (
    <Select
      title={label}
      value={run?.run_id || ''}
      options={[...experiment.runs]
        .sort(newestFirst)
        .map((item) => [item.run_id, item.run_id + ' · ' + display(statuses, item.status)])}
      select={onChange}
    />
  );
}
export function ComparePick({item, compact = false}: {item: Choice; compact?: boolean}) {
  const {checked, setChecked} = usePortal();
  const selected = checked.some((x) => same(item, x));
  const label =
    (selected ? '비교에서 제외' : '비교에 추가') +
    ' ' +
    item.key +
    (item.run ? ' ' + item.run : '');
  if (compact)
    return (
      <input
        type="checkbox"
        checked={selected}
        aria-label={label}
        title={label}
        onChange={() => setChecked(choose(checked, item))}
      />
    );
  return (
    <button
      aria-label={label}
      title={label}
      aria-pressed={selected}
      onClick={() => setChecked(choose(checked, item))}
    >
      <GitCompareArrows />
      {selected ? '비교에 추가됨' : '비교에 추가'}
    </button>
  );
}
export function Basket() {
  const {checked, setChecked} = usePortal();
  if (!checked.length) return null;
  return (
    <div className="basket row">
      {checked.map((c) => (
        <button
          title="비교에서 제외"
          className="chip"
          key={JSON.stringify(c)}
          onClick={() => setChecked(choose(checked, c))}
        >
          {c.key.split('/').at(-1)} {c.run}
          <X />
        </button>
      ))}
      <a className="button primary" href={comparison(checked[0], checked[1])}>
        <GitCompareArrows />
        {checked.length === 2 ? '선택 비교' : '비교 대상 선택'}
      </a>
    </div>
  );
}
export function Pagination({
  total,
  limit,
  page,
  setPage,
}: {
  total: number;
  limit: number;
  page: number;
  setPage: (p: number) => void;
}) {
  if (total <= limit) return null;
  return (
    <div className="pager row">
      <button disabled={!page} onClick={() => setPage(page - 1)}>
        이전
      </button>
      <span>
        {page + 1} / {Math.ceil(total / limit)}
      </span>
      <button disabled={(page + 1) * limit >= total} onClick={() => setPage(page + 1)}>
        다음
      </button>
    </div>
  );
}
export function Facts({rows}: {rows: [string, ReactNode][]}) {
  return (
    <dl>
      {rows.map(([label, v], i) =>
        v !== undefined && v !== '' && v !== null ? (
          <div key={label + i}>
            <dt>{label}</dt>
            <dd>{v}</dd>
          </div>
        ) : null,
      )}
    </dl>
  );
}
export function Relations({id, limit = 10}: {id: string; limit?: number}) {
  const {catalog} = usePortal();
  const [expanded, setExpanded] = useState(false);
  const edges = neighbors(id, catalog);
  if (!edges.length) return <Empty>기록된 관계가 없습니다.</Empty>;
  const index = new Map(catalog.graph.nodes.map((n) => [n.id, n]));
  return (
    <div className="relations">
      {edges.slice(0, expanded ? undefined : limit).map((edge, i) => {
        const incoming = edge.target === id;
        const n = index.get(incoming ? edge.source : edge.target);
        if (!n) return null;
        return (
          <div key={i} className="relation">
            <a href={target(n, catalog)} title={n.label}>
              <Glyph kind={n.kind} />
              <span className="clip">{n.label}</span>
            </a>
            <a
              href={link('graph', '', {node: n.id, local: '1'})}
              title={'연결 노드 보기 · ' + edge.type}
              className="relation-type"
            >
              {incoming ? '←' : '→'} {display(relationLabels, edge.type)}
            </a>
          </div>
        );
      })}
      {edges.length > limit && (
        <button className="quiet" onClick={() => setExpanded(!expanded)}>
          {expanded ? '접기' : edges.length - limit + '개 더 보기'}
        </button>
      )}
    </div>
  );
}
export function Capacity({device}: {device: Storage}) {
  const values = usage(device);
  if (!values)
    return (
      <span className="subtle">
        {device.status === 'future' ? '용량 미정' : '용량 미확인'}
      </span>
    );
  const {used, total, available, percent, fraction} = values;
  return (
    <div className="capacity" data-fill="" style={{'--fill': fraction} as CSSProperties}>
      <meter
        min="0"
        max={total}
        value={used}
        aria-valuetext={bytes(used) + ' 사용 · ' + percent}
        title={used.toLocaleString('en') + ' B 사용'}
        aria-label={device.title + ' 사용량'}
      />
      <span className="capacity-used" title={used.toLocaleString('en') + ' B'}>
        {bytes(used)} 사용 · {percent}
      </span>
      <span
        title={available.toLocaleString('en') + ' B / ' + total.toLocaleString('en') + ' B'}
      >
        {bytes(available)} 여유 / 전체 {bytes(total)}
      </span>
    </div>
  );
}
export function DeviceList({all = false}: {all?: boolean}) {
  const {catalog, route} = usePortal();
  return (
    <div>
      {catalog.storage.slice(0, all ? undefined : 3).map((d, i) => (
        <a
          className={
            'device ' +
            (all && (route.query.get('device') === d.id || (!route.query.has('device') && !i))
              ? 'active'
              : '')
          }
          href={link('storage', '', {
            device: d.id,
            project: all ? (route.query.get('project') ?? undefined) : undefined,
          })}
          key={d.id}
        >
          <div className="row">
            <HardDrive />
            {d.title}
            <Status value={d.status} />
          </div>
          {!all && <Capacity device={d} />}
          <span className="subtle" title={d.source}>
            {d.medium && d.medium + ' · '}
            {capacitySource(d)}
            {d.indexed_at ? ' · ' + date(d.indexed_at) : ''}
          </span>
        </a>
      ))}
    </div>
  );
}

export function Modal({
  title,
  close,
  children,
  cls = '',
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  cls?: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = dialog.current!;
    const previous = document.activeElement;
    el.showModal();
    return () => {
      el.close();
      if (
        previous instanceof HTMLElement &&
        previous.isConnected &&
        !previous.closest('[inert]')
      )
        previous.focus({preventScroll: true});
    };
  }, []);
  return (
    <dialog
      className={cls}
      ref={dialog}
      aria-label={title}
      onCancel={close}
      onClick={(event) => {
        if (event.target === dialog.current) close();
      }}
    >
      <div>{children}</div>
    </dialog>
  );
}

export function Tabs({
  items,
  selected,
  label = '실험 섹션',
}: {
  items: [string, string][];
  selected: string;
  label?: string;
}) {
  const {route} = usePortal();
  const indicator = useIndicator(selected);
  useEffect(() => {
    const row = indicator.current;
    const active = row?.querySelector<HTMLElement>('[aria-current=page]');
    if (
      row &&
      active &&
      (active.offsetLeft < row.scrollLeft ||
        active.offsetLeft + active.offsetWidth > row.scrollLeft + row.clientWidth)
    )
      row.scrollLeft = active.offsetLeft - 12;
  }, [indicator, selected]);
  return (
    <nav
      ref={indicator}
      onKeyDown={(e) => moveFocus(e, 'a')}
      className="tabs experiment-tabs"
      aria-label={label}
    >
      {items.map(([id, label]) => (
        <a
          href={change(route, {
            tab: id,
            artifact: undefined,
            kind: undefined,
            view: undefined,
            state: undefined,
          })}
          key={id}
          aria-current={selected === id ? 'page' : undefined}
        >
          {label}
        </a>
      ))}
    </nav>
  );
}

/** Retain child controls and the same iframe DOM node while moving to the top layer. */
export function Expandable({
  expanded,
  close,
  title,
  children,
  cls,
}: {
  expanded: boolean;
  close: () => void;
  title: string;
  children: ReactNode;
  cls: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    if (expanded !== el.matches(':modal')) {
      el.close();
      if (expanded) el.showModal();
      else el.show();
    }
  }, [expanded]);
  return (
    <dialog
      ref={ref}
      open
      className={expanded ? cls : 'inline-panel ' + cls + '-inline'}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (expanded && e.target === ref.current) close();
      }}
    >
      {children}
    </dialog>
  );
}
