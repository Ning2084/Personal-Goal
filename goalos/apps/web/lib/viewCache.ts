import type { Goal, LifeResult } from "@/lib/api";

let goals: Goal[] | null = null;
let inbox: LifeResult[] | null = null;
const details = new Map<string, LifeResult>();

export function peekGoals(): Goal[] | null {
  return goals;
}

export function putGoals(rows: Goal[]) {
  goals = rows;
}

export function peekInbox(): LifeResult[] | null {
  return inbox;
}

export function putInbox(rows: LifeResult[]) {
  inbox = rows;
  for (const row of rows) {
    const prev = details.get(row.id);
    details.set(row.id, prev?.body ? { ...row, body: prev.body } : row);
  }
}

export function peekResult(id: string): LifeResult | null {
  return details.get(id) || inbox?.find((row) => row.id === id) || null;
}

export function putResult(row: LifeResult) {
  const prev = details.get(row.id);
  const next = row.body ? row : { ...row, body: prev?.body || "" };
  details.set(row.id, next);
  if (inbox) {
    inbox = inbox.map((item) => (item.id === row.id ? { ...item, ...next, body: item.body && !row.body ? item.body : next.body } : item));
  }
}
