import { z } from 'zod';

const metric = z.object({
  value: z.number().finite().nullable(),
  status: z.enum(['passed', 'failed', 'unverified', 'not_applicable']),
  source: z.string().max(500), evidenceId: z.string().max(500),
  reason: z.string().optional(), coverage: z.number().min(0).max(1).nullable().optional(),
}).passthrough().superRefine((m, ctx) => {
  if (m.status === 'passed' && m.value === null)
    ctx.addIssue({ code: 'custom', message: '通过状态必须有测量值' });
});
const check = z.object({ id: z.string(), passed: z.boolean().nullable(), source: z.string(), evidenceId: z.string() }).passthrough();
const evidence = z.object({
  formalExperiment: z.literal(false), format: z.literal('verified-fidelity-v2'),
  metrics: z.record(z.string(), metric), activeGoals: z.number().int().nonnegative(),
  verifiedGoals: z.number().int().nonnegative(), unknownGoals: z.array(z.string()),
  goalChecks: z.array(check), historyChecks: z.array(check), functionalChecks: z.array(check),
  snapshotDiff: z.array(z.object({ path: z.string(), before: z.unknown(), after: z.unknown() }).passthrough()),
  authorizedDiff: z.array(z.object({ path: z.string(), classification: z.string() }).passthrough()),
}).passthrough();
const row = z.object({
  round: z.number().int().positive(), action: z.string(), evidence,
  firstAttemptGoalPassed: z.boolean().optional(), oracleRepair: z.boolean().optional(),
}).passthrough();
const episode = z.object({
  episodeId: z.string(), method: z.string(), formalExperiment: z.literal(false),
  rounds: z.array(row).min(1).max(100),
}).passthrough();
const packet = z.object({ formalExperiment: z.literal(false), episodes: z.array(episode).min(1).max(50) }).passthrough();
export type ExperimentEpisode = z.infer<typeof episode>;
export type ExperimentRow = z.infer<typeof row>;
const required = ['goalCompletionRate', 'activeGoalRetentionRate', 'unauthorizedChangeCount', 'protectedStateRetentionRate', 'functionalRegressionRate', 'layoutNonTargetShift'];

export function parseExperiment(text: string): { episodes: ExperimentEpisode[]; raw: unknown } {
  const raw: unknown = JSON.parse(text);
  const parsed = packet.parse(raw);
  for (const e of parsed.episodes) {
    const rounds = e.rounds.map(r => r.round);
    if (new Set(rounds).size !== rounds.length || rounds.some((n, i) => i > 0 && n <= rounds[i - 1]))
      throw Error('轮次必须唯一且递增');
    for (const r of e.rounds) {
      if (required.some(k => !r.evidence.metrics[k])) throw Error('缺少必要保真指标');
      if (r.evidence.verifiedGoals > r.evidence.activeGoals) throw Error('目标核验分母不一致');
      const knownHistory = r.evidence.historyChecks.filter(c => c.passed !== null);
      if (r.evidence.activeGoals !== r.evidence.historyChecks.length || r.evidence.verifiedGoals !== knownHistory.length ||
        r.evidence.unknownGoals.length !== r.evidence.historyChecks.length - knownHistory.length)
        throw Error('目标覆盖率与原始断言不一致');
      for (const [key, checks] of [
        ['goalCompletionRate', r.evidence.goalChecks], ['activeGoalRetentionRate', r.evidence.historyChecks],
        ['functionalRegressionRate', r.evidence.functionalChecks],
      ] as const) {
        const known = checks.filter(c => c.passed !== null);
        const rate = known.length ? known.filter(c => c.passed).length / known.length : null;
        const reported = r.evidence.metrics[key].value;
        if ((rate === null) !== (reported === null) || (rate !== null && reported !== null && Math.abs(rate - reported) > 1e-9))
          throw Error('汇总比例与原始断言不一致');
      }
      for (const [key, m] of Object.entries(r.evidence.metrics)) {
        if (m.value !== null && (key.endsWith('Rate') || key.endsWith('Retention')) && (m.value < 0 || m.value > 1))
          throw Error('比例指标超出范围');
      }
    }
  }
  return { episodes: parsed.episodes, raw };
}

export function firstDrift(rows: ExperimentRow[]): number | null {
  return rows.find(r => (r.evidence.metrics.unauthorizedChangeCount.value ?? 0) > 0 ||
    r.evidence.goalChecks.some(c => c.passed === false) || r.evidence.historyChecks.some(c => c.passed === false) ||
    r.evidence.functionalChecks.some(c => c.passed === false))?.round ?? null;
}
