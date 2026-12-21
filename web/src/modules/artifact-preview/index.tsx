import {Preview} from '../../artifacts.tsx';
import type {ModuleProps} from '../../module-api.ts';

export default function ArtifactPreview({inputs}: ModuleProps) {
  const {file} = inputs;
  if (file.type !== 'artifact') throw Error('Expected tabular or text preview');
  return <Preview file={file.artifact} />;
}
