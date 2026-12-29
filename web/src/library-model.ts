export type LibraryFile = {
  id: string;
  name: string;
  path: string;
  type: string;
  size: number;
  modified: string;
};

/** The folder that holds the files, below the research root. */
export type Owner = `projects/${string}` | `systems/${string}`;

export type LibraryGroup = {
  owner: Owner;
  path: string;
  label: string;
  exists: boolean;
  files: LibraryFile[];
  left_out: number;
};

export type Library = {project_id: string; groups: LibraryGroup[]; issues: string[]};

export type LibrarySort = 'name' | 'modified';

/** Match every word, regardless of case or how macOS composed the Korean file name. */
export function findFiles(files: LibraryFile[], query: string, sort: LibrarySort) {
  const words = query.normalize('NFC').toLowerCase().split(/\s+/).filter(Boolean);
  const found = files.filter((file) => {
    const text = file.path.normalize('NFC').toLowerCase();
    return words.every((word) => text.includes(word));
  });
  return found.sort((a, b) =>
    sort === 'modified'
      ? b.modified.localeCompare(a.modified)
      : a.name.localeCompare(b.name, 'ko', {numeric: true}),
  );
}
