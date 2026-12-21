import {ImageViewport, ZoomControls} from '../../image-viewport.tsx';
import type {ModuleProps} from '../../module-api.ts';
export default function ImageViewer(props: ModuleProps) {
  return (
    <>
      <ZoomControls {...props} />
      <ImageViewport input={props.inputs.image} props={props} />
    </>
  );
}
