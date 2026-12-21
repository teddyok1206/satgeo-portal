import {travel, type Motion, type TimeToken} from './tokens.ts';

export type Preset = {token: TimeToken; frames: Keyframe[]};

/** Only apply to navigation chrome. Never include image or data ancestors. */
export function entrance(motion: Motion, compact = false): Preset {
  return {
    token: compact ? 'fast' : 'normal',
    frames: [
      {
        opacity: compact ? 0.65 : 0.45,
        translate: '0 ' + motion.distance(compact ? travel.list : travel.page) + 'px',
      },
      {opacity: 1, translate: '0 0'},
    ],
  };
}
export function resizeTab(width: number, opening: boolean): Preset {
  const frames: Keyframe[] = [
    {width: '0px', opacity: 0, paddingLeft: '0px'},
    {width: width + 'px', opacity: 1},
  ];
  return {token: 'normal', frames: opening ? frames : frames.reverse()};
}
export function shiftTab(delta: number): Preset {
  return {token: 'normal', frames: [{translate: delta + 'px 0'}, {translate: '0 0'}]};
}
