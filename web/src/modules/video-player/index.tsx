import {useEffect, useRef, useState} from 'react';
import {observation} from '../../science/clock.ts';
import {useInstrument} from '../../readout.tsx';
import type {ModuleProps} from '../../module-api.ts';
import {source} from '../../science/shared.tsx';

/** Only the active transport publishes. Followers seek without replaying the event. */
function Player({inputs, state, emit, motion, config}: ModuleProps) {
  const ref = useRef<HTMLVideoElement>(null);
  const last = useRef<number | undefined>(undefined);
  const target = useRef<number | undefined>(undefined);
  const leader = useRef(false);
  const frame = useRef<number | undefined>(undefined);
  const [duration, setDuration] = useState(0);
  const [failed, setFailed] = useState(false);
  const start = Number(config.originMs);
  const time = state.time;
  const position = time === undefined ? 0 : (time - start) / 1000;
  // The shared clock is integral milliseconds. A fractional end may round up.
  const outside =
    !!duration && (position < 0 || (time ?? start) - start > Math.round(duration * 1000));
  const stamp = start !== 0 ? observation(time ?? start) : undefined;
  const offset = position.toFixed(3) + ' s';
  const point = useInstrument(
    failed
      ? undefined
      : {
          title: typeof config.title === 'string' ? config.title : '영상',
          status: outside ? ['영상 범위 밖'] : [offset, ...(stamp ? [stamp] : [])],
          values: [
            ['공유 위치', offset],
            ['길이', duration ? duration.toFixed(3) + ' s' : '—'],
            ['시각 기준', start === 0 ? '상대 시간' : observation(start)],
          ],
        },
  );
  useEffect(() => {
    const el = ref.current;
    if (!el || !duration || time === undefined || last.current === time) return;
    last.current = undefined;
    leader.current = false;
    el.pause();
    if (outside) return;
    // Preserve only the latest pending time while a slower decoder finishes.
    if (target.current !== undefined) return;
    if (Math.abs(position - el.currentTime) >= 0.0005) {
      target.current = position;
      el.currentTime = Math.min(position, el.duration);
    }
  }, [duration, time, outside, position]);
  useEffect(() => {
    if (motion?.visible === false) ref.current?.pause();
  }, [motion?.visible]);
  function cancel(el: HTMLVideoElement) {
    if (frame.current !== undefined) el.cancelVideoFrameCallback(frame.current);
    frame.current = undefined;
  }
  useEffect(() => {
    const el = ref.current;
    // A cached video may already have metadata when Suspense attaches this tree.
    if (el && el.readyState >= 1 && Number.isFinite(el.duration)) setDuration(el.duration);
    return () => {
      if (el) cancel(el);
    };
  }, []);
  function publish(el: HTMLVideoElement, seconds = el.currentTime) {
    if (target.current !== undefined || el.seeking || !Number.isFinite(seconds)) return;
    const value = start + Math.round(seconds * 1000);
    last.current = value;
    emit({type: 'time', value});
  }
  function play(el: HTMLVideoElement) {
    target.current = undefined;
    leader.current = true;
    publish(el);
    cancel(el);
    if (!el.requestVideoFrameCallback) return;
    const show: VideoFrameRequestCallback = (_, info) => {
      if (!leader.current || el.paused) return;
      publish(el, info.mediaTime);
      frame.current = el.requestVideoFrameCallback(show);
    };
    frame.current = el.requestVideoFrameCallback(show);
  }
  return (
    <div className="science">
      <video
        ref={ref}
        aria-label="실험 영상"
        controls
        onFocus={() => point()}
        onPointerEnter={() => point()}
        muted
        playsInline
        preload="metadata"
        src={source(inputs.file, 'mp4')}
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration)}
        onError={() => setFailed(true)}
        onSeeked={(e) => {
          const el = e.currentTarget;
          const pending = target.current;
          if (pending === undefined) publish(el);
          else {
            target.current = undefined;
            if (
              !outside &&
              pending !== position &&
              Math.abs(position - el.currentTime) > 0.001 &&
              position <= el.duration + 0.0005
            ) {
              target.current = position;
              el.currentTime = Math.min(position, el.duration);
            }
          }
        }}
        onPlay={(e) => play(e.currentTarget)}
        onPause={(e) => {
          cancel(e.currentTarget);
          if (leader.current) publish(e.currentTarget);
          leader.current = false;
        }}
        onTimeUpdate={(e) => {
          if (leader.current && frame.current === undefined && !e.currentTarget.paused)
            publish(e.currentTarget);
        }}
      />
      {failed ? (
        <p data-panel-error="" role="status">
          비디오 형식, 브라우저 코덱과 원본 용량을 확인하세요.
        </p>
      ) : outside ? (
        <p role="status">공유 시각이 영상 범위 밖입니다. 마지막 프레임을 유지합니다.</p>
      ) : (
        <output>
          공유 위치 {offset}
          {stamp && ' · ' + stamp + ' UTC'}
        </output>
      )}
      <small>{inputs.file.source}</small>
    </div>
  );
}
export default function VideoPlayer(props: ModuleProps) {
  return (
    <Player key={source(props.inputs.file, 'mp4') + ':' + props.config.originMs} {...props} />
  );
}
