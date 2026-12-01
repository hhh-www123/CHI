import { useState } from 'react';
import { firstDrift, parseExperiment, type ExperimentEpisode } from './experimentEvidence';

const percent = (n: number | null | undefined) => n == null ? '未验证' : `${(n * 100).toFixed(1)}%`;
const methodName: Record<string, string> = { guarded_api_with_oracle_repair: '受保护 API（oracle修复）', unprotected_snapshot_replay: '无保护快照副本', real_browser_fixture: '真实浏览器 fixture' };

export function FidelityExperimentView() {
  const [episodes, setEpisodes] = useState<ExperimentEpisode[]>([]);
  const [selected, setSelected] = useState(0);
  const [round, setRound] = useState(1);
  const [raw, setRaw] = useState<unknown>(null);
  const [error, setError] = useState('');
  const episode = episodes[selected];
  const row = episode?.rounds.find(r => r.round === round) ?? episode?.rounds[0];
  const drift = episode ? firstDrift(episode.rounds) : null;
  async function load(file?: File) {
    if (!file) return;
    setError('');
    try {
      if (file.size > 20 * 1024 * 1024) throw Error('单份报告上限 20 MB，请选择单个任务 JSON');
      const next = parseExperiment(await file.text());
      setEpisodes(next.episodes); setRaw(next.raw); setSelected(0); setRound(next.episodes[0].rounds[0].round);
    } catch (e) {
      setError(e instanceof Error ? `报告未加载：${e.message}` : '报告格式无效');
    }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(raw, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a'); link.href = url; link.download = '非正式保真实验.json'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <section data-testid="fidelity-experiment" aria-label="非正式实验结果">
    <p className="governance-help">导入单个任务文件（例如 description-L20-T1.json）。报告仅在本地浏览器读取，不会写入行程。导入数据由文件提供，未与当前数据库核对，不能据此认证真实模型效果。</p>
    <label className="field-label">选择非正式实验 JSON<input data-testid="import-fidelity-evidence" type="file" accept=".json,application/json" onChange={e => void load(e.target.files?.[0])} /></label>
    {error && <p role="alert" className="phase2-error">{error}</p>}
    {episode && <>
      <label className="field-label">执行方法<select data-testid="experiment-method" value={selected} onChange={e => { setSelected(Number(e.target.value)); setRound(1); }}>
        {episodes.map((e, i) => <option key={`${e.episodeId}-${e.method}`} value={i}>{e.episodeId} · {methodName[e.method] ?? e.method}</option>)}
      </select></label>
      <p data-testid="first-drift">首次已测失真：{drift === null ? '在已核验项目中未发现' : `第 ${drift} 轮`}。未知语义仍不计成功；布局变化单独报告。</p>
      <p>非正式 fixture 机制对照。受保护方法中，首次拒绝与 oracle 提供修复后的结果分别保留。</p>
      <p>保持率只针对可判定目标；请结合核验覆盖率阅读。曲线不包含未知偏好，不能代表完整语义保持。</p>
      <button className="button secondary" onClick={download}>导出当前实验原始证据</button>
      <svg viewBox="0 0 600 130" role="img" aria-label="逐轮已核验历史目标保持率趋势" className="fidelity-trend">
        <path d="M25 10 V110 H590" fill="none" stroke="#aab6a0" />
        {episode.rounds.map((r, i, all) => {
          const value = r.evidence.metrics.activeGoalRetentionRate.value;
          const x = 25 + i * 560 / Math.max(1, all.length - 1);
          const y = value === null ? 120 : 110 - value * 95;
          const next = all[i + 1]?.evidence.metrics.activeGoalRetentionRate.value;
          return <g key={r.round}>
            {value !== null && next != null && <line x1={x} y1={y} x2={25 + (i + 1) * 560 / Math.max(1, all.length - 1)} y2={110 - next * 95} stroke="#527247" strokeWidth="2" />}
            <circle cx={x} cy={y} r="4" fill={value === null ? '#a28a55' : '#527247'}><title>第{r.round}轮：{percent(value)}；覆盖{r.evidence.verifiedGoals}/{r.evidence.activeGoals}</title></circle>
          </g>;
        })}
      </svg>
      <div className="table-scroll" tabIndex={0} aria-label="实验逐轮指标表"><table className="fidelity-table"><thead><tr>
        <th>轮次</th><th>首次完成</th><th>修复后完成</th><th>历史目标 / 覆盖</th><th>状态保持</th><th>越权路径</th><th>功能通过</th><th>布局位移</th>
      </tr></thead><tbody>{episode.rounds.map(r => <tr key={r.round} className={r.round === row?.round ? 'is-current' : ''}>
        <td><button className="button ghost" aria-label={`查看实验第${r.round}轮`} onClick={() => setRound(r.round)}>{r.round}</button></td>
        <td>{r.firstAttemptGoalPassed === undefined ? '未记录' : r.firstAttemptGoalPassed ? '通过' : '未完成'}</td>
        <td>{percent(r.evidence.metrics.goalCompletionRate.value)}{r.oracleRepair && '（oracle修复）'}</td>
        <td>{percent(r.evidence.metrics.activeGoalRetentionRate.value)}<small className="evidence-coverage">{r.evidence.verifiedGoals}/{r.evidence.activeGoals} 已核验{r.evidence.unknownGoals.length > 0 && ' · 整体未验证'}</small></td>
        <td>{percent(r.evidence.metrics.protectedStateRetentionRate.value)}</td><td>{r.evidence.metrics.unauthorizedChangeCount.value ?? '未验证'}</td>
        <td>{percent(r.evidence.metrics.functionalRegressionRate.value)}</td><td>{r.evidence.metrics.layoutNonTargetShift.value ?? '未验证'}</td>
      </tr>)}</tbody></table></div>
      {row && <section aria-label="实验轮次证据详情" className="fidelity-detail">
        <h3>第 {row.round} 轮 · {row.action}</h3>
        <p>未验证目标 {row.evidence.unknownGoals.join('、') || '无'}；证据来源与具体断言如下。</p>
        {[...row.evidence.goalChecks, ...row.evidence.historyChecks, ...row.evidence.functionalChecks].map((c, i) => <p key={`${c.id}-${i}`} className={`evidence-metric evidence-${c.passed === null ? 'unverified' : c.passed ? 'passed' : 'failed'}`}>
          {c.passed === null ? '未验证' : c.passed ? '通过' : '失败'} · {c.id}<br />来源 {c.source} · {c.evidenceId}
        </p>)}
        <details><summary>实际 Diff · {row.evidence.snapshotDiff.length} 项</summary><ul className="version-paths">{row.evidence.snapshotDiff.map(c => <li key={c.path}>
          <code>{c.path}</code> · {row.evidence.authorizedDiff.find(d => d.path === c.path)?.classification ?? '未验证'}
          <div>{JSON.stringify(c.before)} → {JSON.stringify(c.after)}</div>
        </li>)}</ul></details>
      </section>}
    </>}
  </section>;
}
