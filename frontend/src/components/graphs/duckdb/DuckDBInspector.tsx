'use client';

import { Database, KeyRound, Link2, ShieldCheck } from 'lucide-react';
import type { ReactElement } from 'react';

import type {
  GlyphTone,
  getGlyphSwatches,
} from '@/components/architecture/ArchGlyphs';
import { getBottleneckLabel, getRuleLabel } from '@/lib/analytics';
import type { TelemetrySchemaTable } from '@/lib/types';

import {
  RULE_GROUP_VISUALS,
  TABLE_VISUALS,
  getColumnCategoryVisual,
  type ErEdge,
  type RuleGroupSummary,
  type SelectionState,
} from './layout';

interface DuckDBInspectorProps {
  dark: boolean;
  swatches: ReturnType<typeof getGlyphSwatches>;
  selectedRuleGroup: RuleGroupSummary | null;
  selectedTable: TelemetrySchemaTable | null;
  referencedBy: readonly ErEdge[];
  onSelect: (next: SelectionState) => void;
}

/**
 * Right-side docked inspector showing either a SQL detection rule family
 * or the selected Parquet table's PK/FK graph and analytical column dictionary.
 */
export function DuckDBInspector({
  dark,
  swatches,
  selectedRuleGroup,
  selectedTable,
  referencedBy,
  onSelect,
}: DuckDBInspectorProps): ReactElement {
  const pkInk = dark ? '#D9C99E' : '#635127';
  const fkInk = dark ? '#A5C2E3' : '#294D77';

  const selectedTableVisual = selectedTable
    ? (TABLE_VISUALS[selectedTable.table_name] ?? {
        icon: Database,
        tone: 'sage' as GlyphTone,
      })
    : { icon: Database, tone: 'sage' as GlyphTone };
  const SelectedTableIcon = selectedTableVisual.icon;
  const selectedTableSwatch = swatches[selectedTableVisual.tone];

  const selectedRuleVisual = selectedRuleGroup
    ? (RULE_GROUP_VISUALS[selectedRuleGroup.groupId] ?? {
        icon: ShieldCheck,
        tone: 'sage' as GlyphTone,
      })
    : { icon: ShieldCheck, tone: 'sage' as GlyphTone };
  const SelectedRuleIcon = selectedRuleVisual.icon;
  const selectedRuleSwatch = swatches[selectedRuleVisual.tone];

  return (
    <div className="lg:col-span-4 min-h-0 flex flex-col bg-[var(--surface)] overflow-hidden">
      <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-4">
        {selectedRuleGroup ? (
          <div className="space-y-4" data-testid="duckdb-rule-group-inspector">
            <div className="flex items-start gap-3">
              <span
                className="w-9 h-9 rounded-[7px] inline-flex items-center justify-center shrink-0"
                style={{
                  background: selectedRuleSwatch.halo,
                  border: `1px solid ${selectedRuleSwatch.edge}`,
                  color: selectedRuleSwatch.ink,
                }}
              >
                <SelectedRuleIcon className="w-4 h-4" />
              </span>
              <div className="min-w-0 space-y-1">
                <div className="mono text-[9.5px] uppercase tracking-[0.1em] text-[var(--muted)]">
                  SQL Rule Family &middot; {selectedRuleGroup.rules.length}{' '}
                  Rules
                </div>
                <h3 className="text-[16px] font-medium text-[var(--ink)] leading-tight">
                  {selectedRuleGroup.label}
                </h3>
              </div>
            </div>

            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="mono text-[9.5px] uppercase text-[var(--muted)] mr-1">
                Queries:
              </span>
              {selectedRuleGroup.sourceTables.map((src) => (
                <button
                  key={src}
                  type="button"
                  onClick={() => onSelect({ kind: 'table', tableName: src })}
                  className="optz-tag accent cursor-pointer hover:opacity-85"
                >
                  {src}.parquet -&gt;
                </button>
              ))}
            </div>

            <div className="space-y-2.5">
              {selectedRuleGroup.rules.map((rule) => (
                <div
                  key={rule.rule_id}
                  className="p-3.5 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] space-y-2"
                >
                  <div className="flex items-center justify-between gap-2 mono text-[11px]">
                    <span
                      className="font-medium"
                      style={{ color: selectedRuleSwatch.ink }}
                    >
                      {getBottleneckLabel(rule.bottleneck_id)}
                    </span>
                    <span className="text-[10px] text-[var(--muted)]">
                      {rule.source_tables.join(' + ')}
                    </span>
                  </div>
                  <div className="text-[13px] font-medium text-[var(--ink)]">
                    {rule.title}
                  </div>
                  <p className="mono text-[11px] text-[var(--body)] leading-relaxed">
                    {rule.signal}
                  </p>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {rule.key_columns.map((col) => (
                      <span
                        key={col}
                        className="px-2 py-0.5 rounded-[4px] border border-[var(--hairline)] bg-[var(--surface)] mono text-[10px] text-[var(--muted)]"
                      >
                        {col}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : selectedTable ? (
          <div className="space-y-4" data-testid="duckdb-table-inspector">
            <div className="flex items-start gap-3">
              <span
                className="w-9 h-9 rounded-[7px] inline-flex items-center justify-center shrink-0"
                style={{
                  background: selectedTableSwatch.halo,
                  border: `1px solid ${selectedTableSwatch.edge}`,
                  color: selectedTableSwatch.ink,
                }}
              >
                <SelectedTableIcon className="w-4 h-4" />
              </span>
              <div className="min-w-0 space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="mono text-[15px] font-medium text-[var(--ink)]">
                    {selectedTable.table_name}.parquet
                  </span>
                  <span
                    className="mono text-[10px] px-1.5 py-0.5 rounded-[4px]"
                    style={{
                      background: selectedTableSwatch.halo,
                      color: selectedTableSwatch.ink,
                    }}
                  >
                    {selectedTable.total_columns} COLS
                  </span>
                </div>
                <p className="text-[12.5px] text-[var(--body)] leading-relaxed">
                  {selectedTable.description}
                </p>
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex items-center gap-1.5 flex-wrap mono text-[10px]">
                <span className="inline-flex items-center gap-1 px-2 py-1 rounded-[5px] border border-[var(--border)] bg-[var(--bg)] text-[var(--ink)]">
                  <KeyRound className="w-3 h-3" style={{ color: pkInk }} />
                  <span>PK: {selectedTable.primary_key}</span>
                </span>
                {selectedTable.foreign_keys.map((fk) => (
                  <button
                    key={`${fk.column}-${fk.target_table}`}
                    type="button"
                    onClick={() =>
                      onSelect({ kind: 'table', tableName: fk.target_table })
                    }
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-[5px] border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)] cursor-pointer"
                  >
                    <Link2 className="w-3 h-3" style={{ color: fkInk }} />
                    <span>
                      {fk.column} -&gt; {fk.target_table}
                    </span>
                  </button>
                ))}
              </div>

              {referencedBy.length > 0 && (
                <div className="flex items-center gap-1.5 flex-wrap mono text-[10px]">
                  <span className="text-[9.5px] uppercase tracking-[0.08em] text-[var(--muted)]">
                    Referenced by:
                  </span>
                  {referencedBy.map((rel) => (
                    <button
                      key={rel.id}
                      type="button"
                      onClick={() =>
                        onSelect({ kind: 'table', tableName: rel.childTable })
                      }
                      className="px-2 py-0.5 rounded-[4px] border border-[var(--hairline)] bg-[var(--bg)] text-[var(--body)] hover:border-[var(--border-strong)] cursor-pointer"
                    >
                      {rel.childTable}.{rel.childColumn}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {selectedTable.used_by_rules.length > 0 && (
              <div className="flex items-center gap-1.5 flex-wrap">
                <span className="mono text-[9.5px] uppercase tracking-[0.08em] text-[var(--muted)]">
                  Feeds Rules:
                </span>
                {selectedTable.used_by_rules.map((rid) => (
                  <span key={rid} className="optz-tag accent">
                    {getRuleLabel(rid)}
                  </span>
                ))}
              </div>
            )}

            <div className="space-y-2">
              <div className="mono text-[10px] uppercase tracking-[0.11em] text-[var(--muted)]">
                Major Analytical Columns ({selectedTable.major_columns.length}{' '}
                of {selectedTable.total_columns})
              </div>
              <div className="space-y-1.5">
                {selectedTable.major_columns.map((col) => {
                  const colVisual = getColumnCategoryVisual(col.category);
                  const ColIcon = colVisual.icon;
                  const colSw = swatches[colVisual.tone];
                  return (
                    <div
                      key={col.name}
                      className="p-2.5 rounded-[6px] border border-[var(--hairline)] bg-[var(--bg)] flex items-start gap-2.5"
                    >
                      <span
                        className="w-6 h-6 rounded-[5px] inline-flex items-center justify-center shrink-0 mt-0.5"
                        style={{
                          background: colSw.halo,
                          color: colSw.ink,
                        }}
                        title={col.category}
                      >
                        <ColIcon className="w-3.5 h-3.5" />
                      </span>
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="mono text-[11.5px] font-medium text-[var(--ink)] truncate">
                            {col.name}
                          </span>
                          <span className="mono text-[9.5px] text-[var(--subtle)] shrink-0">
                            {col.data_type}
                          </span>
                        </div>
                        <div className="text-[11.5px] text-[var(--muted)] leading-snug">
                          {col.note}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
