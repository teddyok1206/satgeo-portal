import {X} from 'lucide-react';
import {useEffect, type KeyboardEvent as ReactKey} from 'react';
import {Modal} from './ui.tsx';
import {nextIndex} from './panes.ts';

export function moveFocus(e: ReactKey<HTMLElement>, selector: string) {
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.nativeEvent.isComposing) return;
  const options = Array.from(e.currentTarget.querySelectorAll<HTMLElement>(selector));
  const next = nextIndex(e.key, options.indexOf(e.target as HTMLElement), options.length);
  if (next === undefined) return;
  e.preventDefault();
  options[next].focus({preventScroll: true});
  options[next].scrollIntoView({block: 'nearest', inline: 'nearest'});
}
type Commands = {
  search: () => void;
  help: () => void;
  focus: () => void;
  escape: () => void;
  left: () => void;
};
/** Keep editing, composition, native media and embedded apps in their own key scopes. */
export function useCommands(commands: Commands) {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        e.isComposing ||
        e.keyCode === 229 ||
        e.altKey ||
        document.querySelector('dialog:modal')
      )
        return;
      const target = e.composedPath()[0];
      const inside = target instanceof Element ? target : undefined;
      if (
        inside?.getRootNode() instanceof ShadowRoot ||
        inside?.closest('iframe,video,audio,[data-key-scope]')
      )
        return;
      if (
        inside?.closest(
          'textarea,select,input,[contenteditable]:not([contenteditable=false]),[role=textbox],[role=combobox]',
        )
      )
        return;
      const key = e.key.toLowerCase();
      if (e.metaKey || e.ctrlKey) {
        if (e.shiftKey) return;
        if (key === 'k') commands.search();
        else if (key === 'enter') commands.focus();
        else if (key === 'b') commands.left();
        else return;
      } else if (key === 'escape') commands.escape();
      else if (key === '?') commands.help();
      else if (key === 'f' && !e.shiftKey) commands.focus();
      else return;
      e.preventDefault();
    }
    const act = (e: KeyboardEvent) => {
      if (!e.repeat) onKey(e);
    };
    window.addEventListener('keydown', act);
    return () => window.removeEventListener('keydown', act);
  }, [commands]);
}

export function ShortcutHelp({close}: {close: () => void}) {
  const commands = [
    ['⌘ K', '통합 검색과 명령'],
    ['⌘ B', '탐색기 열기 또는 닫기'],
    ['F / ⌘ Enter', '집중 모드 전환'],
    ['Esc', '대화상자 닫기 또는 집중 모드 복귀'],
    ['← → / Home End', '탭 이동 후 Enter로 열기'],
    ['⌥ ← →', '열린 실험 탭 순서 변경'],
    ['← →', '분할선에 포커스한 뒤 폭 조절'],
    ['0', '초점을 둔 공통 지도 또는 이미지 맞춤'],
    ['Space', '초점을 둔 영상 재생 또는 정지'],
    ['?', '단축키 도움말'],
  ];
  return (
    <Modal title="단축키" close={close} cls="keys-box">
      <header className="row">
        <h2>키보드 단축키</h2>
        <button className="quiet" aria-label="단축키 닫기" onClick={close}>
          <X />
        </button>
      </header>
      <dl>
        {commands.map(([key, label]) => (
          <div className="row" key={key}>
            <dt>{label}</dt>
            <dd>
              <kbd>{key}</kbd>
            </dd>
          </div>
        ))}
      </dl>
      <small>
        입력 중에는 편집기가, 내장 앱에서는 해당 앱이 키를 처리합니다. 인쇄와 페이지 검색은
        브라우저 단축키를 그대로 사용합니다.
      </small>
    </Modal>
  );
}
