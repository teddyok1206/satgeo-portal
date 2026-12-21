import {ComparisonPanes, ImageViewport, ZoomControls} from '../../image-viewport.tsx';
import type {ModuleProps} from '../../module-api.ts';
export default function ImageComparison(props: ModuleProps) {
  return (
    <>
      <ZoomControls {...props} />
      <div className="sync-caption">상대 배율과 이동량 연결 · 픽셀 정합 미확인</div>
      <ComparisonPanes name="module-comparison" memory={props.memory}>
        <ImageViewport input={props.inputs.left} props={props} />
        <ImageViewport input={props.inputs.right} props={props} />
      </ComparisonPanes>
    </>
  );
}
