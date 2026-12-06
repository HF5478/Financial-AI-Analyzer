import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, it, expect } from 'vitest';
import {
  FIGURE_KIND_BY_SECTION,
  FIGURE_SECTION_IDS,
  figureKindFor,
  sectionIdForTitle,
  type FigureKind,
} from './figureSections';

/**
 * Contract test against the backend source: the section ids and titles here must match
 * backend/src/fin_analyzer/insight/sections.py and the special headings in full_report.py.
 * Vitest runs from the frontend/ directory (npm run test), so the backend sits one level up.
 */
const BACKEND_DIR = resolve(process.cwd(), '..', 'backend', 'src', 'fin_analyzer', 'insight');

function readBackend(name: string): string {
  return readFileSync(resolve(BACKEND_DIR, name), 'utf8');
}

/** (id, title) pairs for every Section(...) in sections.py, in declaration order. */
function backendSections(): Array<{ id: string; title: string }> {
  const source = readBackend('sections.py');
  const pairs = [...source.matchAll(/id="([^"]+)",\s*title="([^"]+)"/g)];
  return pairs.map((m) => ({ id: m[1] ?? '', title: m[2] ?? '' }));
}

const EXPECTED_KIND: Record<string, FigureKind> = {
  summary: 'overview',
  overview: 'overview',
  profitability: 'profitability',
  liquidity: 'liquidity',
  leverage: 'leverage',
  efficiency: 'efficiency',
  cash_flow: 'cash_flow',
  health_scores: 'health_scores',
  peers: 'peers',
  red_flags: 'red_flags',
  bottom_line: 'scorecard',
};

describe('backend section contract', () => {
  it('parses the expected number of sections from sections.py', () => {
    expect(backendSections()).toHaveLength(10);
  });

  it('maps every backend section title to the id the backend would create', () => {
    for (const { id, title } of backendSections()) {
      expect(sectionIdForTitle(title), `title "${title}"`).toBe(id);
    }
  });

  it('maps every backend section to its expected figure component, except risks', () => {
    for (const { id, title } of backendSections()) {
      const sectionId = sectionIdForTitle(title);
      if (id === 'risks') {
        expect(figureKindFor(sectionId), 'risks has no figures').toBeNull();
        continue;
      }
      expect(figureKindFor(sectionId), `title "${title}"`).toBe(EXPECTED_KIND[id]);
    }
  });

  it('handles the two special headings added by full_report.py', () => {
    const fullReport = readBackend('full_report.py');
    expect(fullReport).toContain('"executive summary": SUMMARY_ID');
    expect(fullReport).toContain('"bottom line": BOTTOM_LINE_ID');
    expect(sectionIdForTitle('Executive Summary')).toBe('summary');
    expect(sectionIdForTitle('Bottom Line')).toBe('bottom_line');
    expect(figureKindFor('summary')).toBe('overview');
    expect(figureKindFor('bottom_line')).toBe('scorecard');
  });

  it('tolerates the markdown decoration the backend strips from headings', () => {
    expect(sectionIdForTitle('**Bottom Line:**')).toBe('bottom_line');
    expect(sectionIdForTitle('  Profitability & Margins  ')).toBe('profitability');
  });

  it('slugifies unknown titles the way the backend does', () => {
    expect(sectionIdForTitle('Some New Section!')).toBe('some_new_section');
    expect(sectionIdForTitle('***')).toBe('untitled');
  });
});

describe('figure section ids', () => {
  it('lists exactly the ids that have a figure kind, and no others', () => {
    expect([...FIGURE_SECTION_IDS].sort()).toEqual(Object.keys(FIGURE_KIND_BY_SECTION).sort());
    expect(FIGURE_SECTION_IDS).not.toContain('risks');
  });

  it('returns null for unknown ids and risks', () => {
    expect(figureKindFor('risks')).toBeNull();
    expect(figureKindFor('not_a_section')).toBeNull();
    expect(figureKindFor('constructor')).toBeNull();
  });
});
