// The name and role travel to the API as X-User / X-Role headers. When the server has sign-in
// turned on (WEB_USERS), it replaces both with the signed-in person: "managed" below.
import { useSyncExternalStore } from "react";
import type { Role } from "./types";

export interface Identity {
  name: string;
  role: Role;
  /** The server decided who this is, so the screen cannot change it. */
  managed?: boolean;
}

export const ROLE_LABELS: Record<Role, string> = {
  ap_executive: "AP executive",
  finance_manager: "Finance manager",
};

const KEY = "crossexam.identity";
const listeners = new Set<() => void>();

function load(): Identity {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (saved && typeof saved.name === "string" && saved.role in ROLE_LABELS) return { name: saved.name, role: saved.role };
  } catch {
    /* storage blocked or corrupt: fall back to the demo user */
  }
  return { name: "priya", role: "ap_executive" };
}

let current = load();

export function getIdentity(): Identity {
  return current;
}

export function setIdentity(next: Partial<Identity>): void {
  current = { ...current, ...next };
  try {
    localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    /* keep it for this tab only */
  }
  listeners.forEach((fn) => fn());
}

function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Asks the server who is signed in. Call it before the first render. */
export async function loadSession(): Promise<void> {
  try {
    const res = await fetch("/api/me");
    if (res.status === 401) return location.assign("/login");
    const me = res.ok ? await res.json() : null;
    if (me?.managed) current = { name: me.name, role: me.role, managed: true };
  } catch {
    /* no answer (for example the Vite dev server): keep the local demo user */
  }
}

export function useIdentity(): Identity {
  return useSyncExternalStore(subscribe, getIdentity);
}
