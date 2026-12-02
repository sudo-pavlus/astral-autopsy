/**
 * The sound toggle's state (Req 26.1-26.4). Off by default. The AudioContext is created only in a
 * visitor gesture: the toggle's click, or, when the choice "on" was remembered, the first pointer
 * or key event on the page. Until then nothing sounds, but the toggle shows the remembered state.
 */
import type { Prefs } from "./prefs";

export interface EngineControl {
  start(): void;
  stop(): void;
  setHidden(hidden: boolean): void;
}

export interface NarratorControl {
  setEnabled(on: boolean): void;
  setHidden(hidden: boolean): void;
}

export interface SoundState {
  /** the visitor's choice, as shown on the toggle */
  on: boolean;
  /** on, but waiting for the visitor's first interaction before anything sounds */
  waiting: boolean;
}

export interface ControllerDeps {
  engine: EngineControl;
  narrator: NarratorControl;
  prefs: Prefs;
  onState(state: SoundState): void;
}

export class SoundController {
  private on = false;
  private unlocked = false;

  constructor(private readonly deps: ControllerDeps) {}

  get state(): SoundState {
    return { on: this.on, waiting: this.on && !this.unlocked };
  }

  /** Read the remembered choice; never starts anything. */
  init(): void {
    this.on = this.deps.prefs.read() === "on";
    this.emit();
  }

  /** The toggle was clicked (a gesture). */
  toggle(): void {
    this.unlocked = true;
    this.on = !this.on;
    this.deps.prefs.write(this.on ? "on" : "off");
    if (this.on) {
      this.deps.engine.start();
      this.deps.narrator.setEnabled(true);
    } else {
      this.deps.narrator.setEnabled(false);
      this.deps.engine.stop();
    }
    this.emit();
  }

  /** Any pointer or key event on the page (a gesture): starts a remembered "on". */
  interact(): void {
    if (this.unlocked) return;
    this.unlocked = true;
    if (!this.on) return;
    this.deps.engine.start();
    this.deps.narrator.setEnabled(true);
    this.emit();
  }

  setHidden(hidden: boolean): void {
    this.deps.engine.setHidden(hidden);
    this.deps.narrator.setHidden(hidden);
  }

  private emit(): void {
    this.deps.onState(this.state);
  }
}
