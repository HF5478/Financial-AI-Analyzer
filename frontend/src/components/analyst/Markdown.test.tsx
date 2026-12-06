import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { Markdown, parseBlocks, resolveCitation } from './Markdown';
import type { Citation } from '../../api';

afterEach(() => cleanup());

const cite = (id: string, title: string): Citation => ({
  id,
  kind: 'web',
  title,
  url: 'https://example.com/a',
  ticker: null,
  fy: null,
  section: null,
  snippet: '',
});

describe('Markdown', () => {
  it('renders bold, italic, code, lists and headings without raw HTML', () => {
    const text = '## Heading\n\n**bold** and *it* and `x<y`\n\n- one\n- two\n\n1. first\n2. second\n\n<img src=x onerror=alert(1)>';
    const { container } = render(<Markdown text={text} />);
    expect(container.querySelector('strong')).toHaveTextContent('bold');
    expect(container.querySelector('em')).toHaveTextContent('it');
    expect(container.querySelector('code')).toHaveTextContent('x<y');
    expect(container.querySelectorAll('ul li')).toHaveLength(2);
    expect(container.querySelectorAll('ol li')).toHaveLength(2);
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText('Heading')).toBeInTheDocument();
  });

  it('only turns http(s) markdown links into anchors', () => {
    const { container } = render(<Markdown text="[ok](https://example.com) and [bad](javascript:alert(1))" />);
    const links = container.querySelectorAll('a');
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute('href', 'https://example.com');
    expect(container).toHaveTextContent('[bad](javascript:alert(1))');
  });

  it('turns [n] into a citation chip that calls back with the citation', () => {
    const onCitation = vi.fn();
    render(<Markdown text="Revenue rose [2] and [9] is unknown." citations={[cite('a', 'First'), cite('b', 'Second')]} onCitation={onCitation} />);
    fireEvent.click(screen.getByRole('button', { name: /Citation 2: Second/ }));
    expect(onCitation).toHaveBeenCalledWith(expect.objectContaining({ id: 'b' }));
    expect(screen.getByText(/\[9\]/)).toBeInTheDocument();
  });

  it('resolves citation tokens by id first, then by 1-based position', () => {
    const cs = [cite('c1', 'One'), cite('c2', 'Two')];
    expect(resolveCitation(cs, 'c2')?.title).toBe('Two');
    expect(resolveCitation(cs, '1')?.title).toBe('One');
    expect(resolveCitation(cs, '3')).toBeNull();
    expect(resolveCitation(undefined, '1')).toBeNull();
  });

  it('splits blocks into paragraphs, lists and code fences', () => {
    const blocks = parseBlocks('p1 line\nline2\n\n- a\n- b\n\n```\ncode\n```');
    expect(blocks.map((b) => b.kind)).toEqual(['p', 'ul', 'code']);
  });
});
