import {useState} from 'react';
import {Search} from 'lucide-react';
import {measurements, type ModuleProps} from '../../module-api.ts';
export default function MetricsTable(props: ModuleProps) {
  const {entries, source} = measurements(props);
  const [query, setQuery] = useState('');
  const rows = entries.filter(([k, m]) =>
    [k, m.unit, m.condition].join(' ').toLowerCase().includes(query.toLowerCase()),
  );
  return (
    <>
      <div className="row wrap module-controls">
        <small>{source}</small>
        {entries.length > 4 && (
          <label className="filter row">
            <Search />
            <input
              type="search"
              aria-label="지표 검색"
              placeholder="지표 검색"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
        )}
      </div>
      {!rows.length ? (
        <p className="empty">표시할 지표가 없습니다.</p>
      ) : (
        <div className="scroll metric-scroll">
          <table className="module-metrics">
            <thead>
              <tr>
                <th>지표</th>
                <th>값</th>
                <th>단위</th>
                <th>평가 조건</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([key, metric]) => (
                <tr
                  key={key}
                  data-highlight={props.state.selection === key || props.state.hover === key}
                >
                  <th>
                    <button
                      data-metric={key}
                      className="quiet"
                      aria-pressed={props.state.selection === key}
                      onPointerEnter={() => props.emit({type: 'hover', value: key})}
                      onPointerLeave={() => props.emit({type: 'hover', value: null})}
                      onClick={() =>
                        props.emit({
                          type: 'selection',
                          value: props.state.selection === key ? null : key,
                        })
                      }
                    >
                      {key}
                    </button>
                  </th>
                  <td>{metric.value}</td>
                  <td>{metric.unit || '—'}</td>
                  <td>{metric.condition || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
