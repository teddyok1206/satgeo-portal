import {useState} from 'react';
import {Link2, PanelsTopLeft, Unlink} from 'lucide-react';
import {comparisonImages, type Experiment, type Run} from './model.ts';
import {Figure} from './artifacts.tsx';
import {ComparisonPanes, ImageViewport, ZoomControls} from './image-viewport.tsx';
import {clampView, initial, type ModuleProps, type Viewport} from './module-api.ts';
import {recall, remember, record} from './preferences.ts';
import {useSave} from './use-save.ts';
import {Empty, Select, usePortal} from './ui.tsx';

type Side = {exp: Experiment; run?: Run; label: string};
type Mode = 'gallery' | 'independent' | 'linked';
function usePicture({exp, run, label}: Side, scope: string) {
  const all = comparisonImages(exp, run);
  const revision = JSON.stringify([exp.key, run?.run_id]);
  const [image, set] = useState(() => {
    const saved = recall(scope, 'picture', revision);
    return typeof saved === 'string' ? saved : all[0]?.key || '';
  });
  const selected = all.find((item) => item.key === image);
  return {
    all,
    selected,
    label,
    image,
    revision,
    select: (key: string) => {
      set(key);
      remember(scope, 'picture', revision, key);
    },
  };
}
type Picture = ReturnType<typeof usePicture>;

function View({picture, props}: {picture: Picture; props?: ModuleProps}) {
  const {image, selected, all, label, select} = picture;
  return (
    <div>
      {image && !selected && (
        <p role="status" className="hint" data-revision-changed="">
          비교할 그림이 변경되었거나 누락되었습니다. 원본을 다시 확인하세요.
        </p>
      )}
      {all.length ? (
        <Select
          title={'그림 ' + label}
          value={selected?.key || ''}
          empty={selected ? undefined : '비교할 그림 선택'}
          options={all.map(({key, scope, file}) => [
            key,
            (scope || '공통') + ' · ' + file.title,
          ])}
          select={select}
        />
      ) : (
        <Empty>미리 볼 그림이 없습니다.</Empty>
      )}
      {selected &&
        (props ? (
          <>
            <ZoomControls {...props} />
            <ImageViewport
              key={selected.key}
              input={{
                type: 'artifact',
                artifact: selected.file,
                source: selected.scope || '공통',
              }}
              props={props}
            />
          </>
        ) : (
          <Figure file={selected.file} key={selected.key} />
        ))}
    </div>
  );
}

function restored(value: unknown): Viewport {
  return record(value) &&
    typeof value.zoom === 'number' &&
    typeof value.x === 'number' &&
    typeof value.y === 'number'
    ? clampView({x: value.x, y: value.y, zoom: value.zoom})
    : initial.viewport;
}

function Pair({
  left,
  right,
  revision,
  scope,
}: {
  left: Picture;
  right: Picture;
  revision: string;
  scope: string;
}) {
  const available = !!(left.selected && right.selected);
  const [state, set] = useState(() => {
    const saved = recall(scope, 'pair', revision);
    const data = record(saved) ? saved : {};
    const mode: Mode =
      available && (data.mode === 'linked' || data.mode === 'independent')
        ? data.mode
        : 'gallery';
    const a = restored(data.a);
    return {mode: mode as Mode, a, b: mode === 'linked' ? a : restored(data.b), fit: ''};
  });
  useSave(revision, state, () =>
    remember(scope, 'pair', revision, {...state, fit: undefined}),
  );
  function controls(side: 'a' | 'b'): ModuleProps | undefined {
    if (state.mode === 'gallery') return;
    return {
      state: {...initial, viewport: state[side], fit: state.fit.includes(side)},
      emit(event) {
        if (event.type !== 'viewport') return;
        const value = clampView(event.value);
        set((s) =>
          s.mode === 'linked'
            ? {...s, a: value, b: value, fit: event.fit ? 'ab' : ''}
            : {...s, [side]: value, fit: event.fit ? side : ''},
        );
      },
      inputs: {},
      config: {height: 'pair'},
      expanded: false,
    };
  }
  return (
    <>
      <div className="section-heading pair-toolbar">
        <h2>그림 비교</h2>
        {available && (
          <div className="row" role="group" aria-label="그림 조작">
            {(
              [
                ['gallery', '나란히', PanelsTopLeft],
                ['independent', '개별 확대', Unlink],
                ['linked', '확대·이동 연결', Link2],
              ] as const
            ).map(([mode, label, Icon]) => (
              <button
                key={mode}
                aria-pressed={state.mode === mode}
                onClick={() =>
                  set((s) => ({...s, mode, b: mode === 'linked' ? s.a : s.b, fit: ''}))
                }
                title={
                  mode === 'linked'
                    ? 'A의 화면 맞춤 기준 상대 배율과 이동량을 공유합니다'
                    : label
                }
              >
                <Icon />
                {label}
              </button>
            ))}
          </div>
        )}
      </div>
      {state.mode === 'linked' && (
        <p className="sync-caption">
          상대 배율과 이동량만 연결됨 · 좌표와 픽셀 정합은 확인되지 않았습니다.
        </p>
      )}
      <ComparisonPanes name="pictures" memory={{scope, revision}}>
        <View picture={left} props={controls('a')} />
        <View picture={right} props={controls('b')} />
      </ComparisonPanes>
    </>
  );
}

export function ComparisonPictures({a, b}: {a: Side; b: Side}) {
  const {catalog} = usePortal();
  const scope = catalog.workspace || 'session';
  const left = usePicture(a, scope);
  const right = usePicture(b, scope);
  const revision = JSON.stringify([left.revision, left.image, right.revision, right.image]);
  return <Pair key={revision} {...{left, right, scope, revision}} />;
}
