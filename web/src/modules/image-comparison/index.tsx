import {ImageViewport, ZoomControls} from '../../image-viewport.tsx';
import type {ModuleProps} from '../../module-api.ts';
export default function ImageComparison(props: ModuleProps) {
  return (
    <>
      <ZoomControls {...props} />
      <div className="split module-comparison">
        <ImageViewport input={props.inputs.left} props={props} />
        <ImageViewport input={props.inputs.right} props={props} />
      </div>
    </>
  );
}
