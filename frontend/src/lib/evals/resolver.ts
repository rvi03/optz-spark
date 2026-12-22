import type { EvalLayerScore, EvalScorecard } from '@/lib/types';

import { STAT_SHIP_GATE_SPECS } from './stat-gates';
import {
  formatEvalMetric,
  type EvalComponentSpec,
  type MetricVerdict,
  type ResolvedComponentEval,
  type ResolvedHeroDial,
  type ResolvedMetric,
} from './types';

function buildLayerIndex(
  scorecard: EvalScorecard | null
): Map<string, EvalLayerScore> {
  const map = new Map<string, EvalLayerScore>();
  if (!scorecard) {
    return map;
  }
  for (const layer of scorecard.layers) {
    map.set(layer.layer_id, layer);
  }
  return map;
}

function readMetricValue(
  layerIndex: Map<string, EvalLayerScore>,
  layerId: string,
  metricKey: string
): number | null {
  const layer = layerIndex.get(layerId);
  if (!layer) {
    return null;
  }
  const value = layer.metrics[metricKey];
  return typeof value === 'number' ? value : null;
}

export function resolveComponentEval(
  spec: EvalComponentSpec,
  scorecard: EvalScorecard | null
): ResolvedComponentEval {
  const layerIndex = buildLayerIndex(scorecard);

  const primaryVal = readMetricValue(
    layerIndex,
    spec.primaryLayerId,
    spec.primaryMetricKey
  );
  const primaryDisplay = formatEvalMetric(primaryVal, spec.primaryFormat);
  const primaryPct = primaryVal !== null ? spec.primaryDialPct(primaryVal) : 0;

  const heroDials: ResolvedHeroDial[] = spec.heroMetrics.map((hero, idx) => {
    const val = readMetricValue(layerIndex, hero.sourceLayerId, hero.key);
    const verdict = val !== null ? hero.evaluate(val) : 'warn';
    return {
      indexLabel: String(idx + 1).padStart(2, '0'),
      name: hero.name,
      displayValue: formatEvalMetric(val, hero.format),
      pct: val !== null ? hero.dialPct(val) : 0,
      note: hero.note,
      passed: verdict !== 'warn',
    };
  });

  let passedGates = 0;
  let totalGates = 0;
  let totalMetrics = 0;

  const groups = spec.groups.map((group) => {
    const metrics: ResolvedMetric[] = group.metrics.map((mSpec) => {
      const value = readMetricValue(layerIndex, mSpec.sourceLayerId, mSpec.key);
      const verdict: MetricVerdict =
        value !== null ? mSpec.evaluate(value) : 'warn';
      totalMetrics += 1;
      if (verdict !== 'info') {
        totalGates += 1;
        if (verdict === 'pass') {
          passedGates += 1;
        }
      }
      return {
        spec: mSpec,
        value,
        displayValue: formatEvalMetric(value, mSpec.format),
        verdict,
      };
    });
    return {
      id: group.id,
      title: group.title,
      subtitle: group.subtitle,
      metrics,
    };
  });

  const sourceLayers = spec.sourceLayerIds
    .map((id) => layerIndex.get(id))
    .filter((l): l is EvalLayerScore => Boolean(l));

  const graderModalities = Array.from(
    new Set(
      sourceLayers
        .map((l) => l.grader_modality)
        .filter((m): m is string => Boolean(m))
    )
  );

  const allSourceLayersPassed =
    sourceLayers.length > 0 && sourceLayers.every((l) => l.passed);
  const passed =
    scorecard !== null && allSourceLayersPassed && passedGates === totalGates;

  return {
    spec,
    passed,
    passedGates,
    totalGates,
    totalMetrics,
    primaryDisplay,
    primaryPct,
    heroDials,
    groups,
    graderModalities,
  };
}

export function resolveStatShipGates(scorecard: EvalScorecard | null): {
  passed: boolean;
  thresholdNotes: string;
  metrics: ResolvedMetric[];
} {
  const layerIndex = buildLayerIndex(scorecard);
  const d7 = layerIndex.get('D7-EVAL-SCIENCE');
  const metrics: ResolvedMetric[] = STAT_SHIP_GATE_SPECS.map((mSpec) => {
    const value = readMetricValue(layerIndex, mSpec.sourceLayerId, mSpec.key);
    const verdict: MetricVerdict =
      value !== null ? mSpec.evaluate(value) : 'warn';
    return {
      spec: mSpec,
      value,
      displayValue: formatEvalMetric(value, mSpec.format),
      verdict,
    };
  });
  return {
    passed: Boolean(d7?.passed),
    thresholdNotes:
      d7?.threshold_notes ??
      'Gate: Kappa >= 0.75, Gwet AC1 >= 0.80, Bootstrap CI >= 0.85, Swap Stability = 100%',
    metrics,
  };
}
