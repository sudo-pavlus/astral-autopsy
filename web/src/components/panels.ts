/**
 * Only one side panel is open at a time ("Why did the bot trade?" and the act-5 certificate panel).
 * Each panel registers a close function; opening one closes the others without moving focus,
 * because the panel being opened takes focus itself.
 */
type Closer = () => void;

const closers = new Map<string, Closer>();

export function registerPanel(name: string, closeQuietly: Closer): void {
  closers.set(name, closeQuietly);
}

/** Close every registered panel except `name`. */
export function claimPanel(name: string): void {
  for (const [n, close] of closers) if (n !== name) close();
}
