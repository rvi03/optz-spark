import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { ConfigDiffViewer } from '@/components/ConfigDiffViewer';
import type { ConfigChange } from '@/lib/types';

const SAMPLE_CHANGES: ConfigChange[] = [
  {
    config_key: 'spark.sql.adaptive.enabled',
    current_value: 'true',
    recommended_value: 'true',
    scope: 'RUNTIME',
    rationale: 'Already enabled.',
    doc_anchor: 'docs/sql-performance-tuning.md#adaptive-query-execution',
  },
  {
    config_key: 'spark.sql.adaptive.skewJoin.enabled',
    current_value: 'false',
    recommended_value: 'true',
    scope: 'RUNTIME',
    rationale: 'Split skewed join partitions dynamically.',
    doc_anchor: 'docs/sql-performance-tuning.md#optimizing-skew-join',
  },
];

describe('ConfigDiffViewer', () => {
  it('suppresses no-op configs and copies diff and spark-submit flags', async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    });

    render(
      <ConfigDiffViewer
        shaclValidated
        changes={SAMPLE_CHANGES}
        sparkSubmitFlags={['--conf spark.sql.adaptive.skewJoin.enabled=true']}
      />
    );

    expect(screen.getByText('SHACL PASS · DOC CITED')).toBeInTheDocument();
    expect(
      screen.getByText('- spark.sql.adaptive.skewJoin.enabled = false')
    ).toBeInTheDocument();
    expect(
      screen.getByText('+ spark.sql.adaptive.skewJoin.enabled = true')
    ).toBeInTheDocument();
    expect(screen.getByText(/Already active \(1\):/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Copy Diff/i }));
    expect(writeText).toHaveBeenCalledWith(
      '- spark.sql.adaptive.skewJoin.enabled = false\n+ spark.sql.adaptive.skewJoin.enabled = true'
    );

    await user.click(screen.getByRole('button', { name: /spark-submit/i }));
    expect(writeText).toHaveBeenCalledWith(
      '--conf spark.sql.adaptive.skewJoin.enabled=true'
    );
  });

  it('shows clean empty message when all recommended configs are already active', () => {
    render(
      <ConfigDiffViewer shaclValidated={false} changes={[SAMPLE_CHANGES[0]!]} />
    );

    expect(screen.getByText('PENDING SHACL CHECK')).toBeInTheDocument();
    expect(
      screen.getByText(/All recommended Spark 3.5 configs are already active/i)
    ).toBeInTheDocument();
  });
});
