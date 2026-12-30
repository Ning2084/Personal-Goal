export type KindTone = { bg: string; fg: string };

const TONES: KindTone[] = [
  { bg: "#E8F1EC", fg: "#255944" },
  { bg: "#E8EFF4", fg: "#33546D" },
  { bg: "#F4EAE3", fg: "#8A4B2E" },
  { bg: "#F4EFE0", fg: "#7A5C22" },
];

const NAMED: Record<string, KindTone> = {
  goal: TONES[0],
  plan: TONES[1],
  digest: TONES[2],
  news_brief: TONES[0],
  learn_tech: TONES[0],
  daily_digest: TONES[2],
  trip_plan: TONES[1],
  novel_reco: TONES[2],
  media_reco: TONES[2],
  dining_reco: TONES[3],
};

export function kindTone(kind: string | null | undefined): KindTone {
  if (kind && NAMED[kind]) return NAMED[kind];
  const key = kind || "task";
  let hash = 0;
  for (let i = 0; i < key.length; i += 1) hash = (hash * 31 + key.charCodeAt(i)) >>> 0;
  return TONES[hash % TONES.length];
}
