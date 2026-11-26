// Sources behind flags and never-together rules: a short chip label from the link's site, and
// the title and link from the API's one-line citations. Pure functions, unit tested.

export type Source = { title: string; url: string };

// Which site a source comes from decides its chip. Unknown sites show their host name.
const CHIPS: [host: RegExp, label: string][] = [
  [/(^|\.)aad\.org$/, 'AAD'],
  [/(^|\.)fda\.gov$/, 'FDA'],
  [/(^|\.)eur-lex\.europa\.eu$/, 'EU'],
  [/(^|\.)doi\.org$/, 'Study'],
  [/(^|\.)pubchem\.ncbi\.nlm\.nih\.gov$/, 'PubChem'],
  [/(^|\.)ec\.europa\.eu$/, 'CosIng'],
];

function hostOf(url: string): string {
  const match = /^https?:\/\/([^/?#]+)/i.exec(url);
  return (match?.[1] ?? '').toLowerCase();
}

/** "AAD", "FDA", "EU", "Study", "PubChem" or "CosIng": the short label on a source chip. */
export function sourceChipLabel(url: string): string {
  const host = hostOf(url);
  return CHIPS.find(([pattern]) => pattern.test(host))?.[1] ?? host.replace(/^www\./, '');
}

/**
 * A never-together rule's citation is one line: the title, then the link, e.g.
 * 'American Academy of Dermatology, "How to safely exfoliate at home" (updated 2026-02-06). https://…'.
 * Returns null when there's no link to open.
 */
export function parseCitation(citation: string | null): Source | null {
  if (!citation) return null;
  const match = /\s(https?:\/\/\S+)\s*$/.exec(citation);
  if (!match) return null;
  const title = citation.slice(0, match.index).trim().replace(/\.$/, '');
  return { title, url: match[1] };
}

/** The part of a source title in quotation marks, e.g. "How to safely exfoliate at home". */
export function shortTitle(title: string): string {
  const quoted = /["“]([^"”]+)["”]/.exec(title);
  return quoted ? quoted[1].replace(/\.$/, '') : title;
}
