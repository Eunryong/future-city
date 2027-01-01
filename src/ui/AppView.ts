import type { components } from '../types';
import {
  MOMENT_SHORT_LABELS,
  MOMENT_SPOT_CAM_LABELS,
  UI_STRINGS,
  basisLabel,
  formatClockMmSs,
  formatKrw,
  formatSeconds,
  pickText,
  type Locale,
  type MomentId,
} from '../i18n/messages';
import type { CameraPreset } from '../scene/VillageScene';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type SimulationResponse = components['schemas']['SimulationResponse'];
type SimulationStep = components['schemas']['SimulationStep'];
type DayMomentConfig = components['schemas']['DayMomentConfig'];

export type InspectorTab = 'my-day' | 'tech-cost' | 'ai-sources';

export interface AppViewCallbacks {
  onSelectMoment: (momentId: MomentId) => Promise<void>;
  onSelectChoice: (momentId: MomentId, choiceId: string) => Promise<void>;
  onAskQuestion: (momentId: MomentId, question: string) => Promise<void>;
  onRunLiveGemini: (momentId: MomentId) => Promise<void>;
  onLocaleChange?: (locale: Locale) => void;
  onClockChange?: (clockSec: number) => void;
  onCameraPresetChange?: (preset: CameraPreset) => void;
}

export class AppView {
  private readonly root: HTMLElement;
  private bootstrap: BootstrapResponse;
  private activeMomentId: MomentId = 'morning';
  private simulation: SimulationResponse | null;
  private readonly callbacks: AppViewCallbacks;

  private locale: Locale = 'en';
  private activeTab: InspectorTab = 'my-day';
  private cameraPreset: CameraPreset = 'follow';
  private isBusy = false;
  private isPlaying = true;
  private speedMultiplier = 4;
  private currentClockSec = 0;
  private lastRenderedStepCount = -1;
  private lastRenderedFinished = false;
  private questionDraft = '';
  private showOtherNightConditions = false;

  private playbackRaf = 0;
  private lastTickMs = 0;

  private shellEl: HTMLElement | null = null;
  private viewportSlot: HTMLElement | null = null;
  private dialogEl: HTMLDialogElement | null = null;

  constructor(
    root: HTMLElement,
    bootstrap: BootstrapResponse,
    initialSimulation: SimulationResponse | null,
    callbacks: AppViewCallbacks,
  ) {
    this.root = root;
    this.bootstrap = bootstrap;
    this.activeMomentId = bootstrap.activeMomentId || 'morning';
    this.simulation = initialSimulation;
    this.callbacks = callbacks;

    this.renderShell();
    this.startPlaybackLoop();
  }

  public getViewportElement(): HTMLElement {
    if (!this.viewportSlot) throw new Error('Viewport element not mounted');
    return this.viewportSlot;
  }

  public getLocale(): Locale {
    return this.locale;
  }

  public getActiveMomentId(): MomentId {
    return this.activeMomentId;
  }

  public getActiveTab(): InspectorTab {
    return this.activeTab;
  }

  public setActiveTab(tab: InspectorTab): void {
    this.activeTab = tab;
    this.updateDynamicContent();
  }

  public setLocale(locale: Locale): void {
    this.locale = locale;
    document.documentElement.lang = locale;
    this.callbacks.onLocaleChange?.(locale);
    this.updateDynamicContent();
  }

  public setMomentAndSimulation(
    momentId: MomentId,
    sim: SimulationResponse | null,
    resetClock = true,
  ): void {
    this.activeMomentId = momentId;
    this.simulation = sim;
    if (
      momentId === 'night' &&
      sim?.choiceId &&
      sim.choiceId !== 'goheung_2035_ideal_night_a'
    ) {
      this.showOtherNightConditions = true;
    }
    if (resetClock) {
      this.currentClockSec = 0;
      this.lastRenderedStepCount = -1;
      this.lastRenderedFinished = false;
      this.isPlaying = Boolean(sim && !sim.refusedUnrelatedQuestion);
      this.callbacks.onClockChange?.(0);
    }
    this.updateDynamicContent();
  }

  public setSimulation(sim: SimulationResponse | null, resetClock = true): void {
    this.setMomentAndSimulation(this.activeMomentId, sim, resetClock);
  }

  public setBusy(busy: boolean): void {
    this.isBusy = busy;
    this.updateDynamicContent();
  }

  public setCameraPresetUI(preset: CameraPreset): void {
    this.cameraPreset = preset;
    this.callbacks.onCameraPresetChange?.(preset);
    this.renderCameraBar();
  }

  public setClock(sec: number): void {
    const maxSec = this.simulation?.totalElapsedSeconds ?? 0;
    this.currentClockSec = Math.max(0, Math.min(maxSec, sec));
    this.callbacks.onClockChange?.(this.currentClockSec);
    this.updateClockDependentDom();
  }

  public pause(): void {
    this.isPlaying = false;
    this.renderSubtitleDeck();
  }

  private getCurrentMomentConfig(): DayMomentConfig {
    return (
      this.bootstrap.world.moments.find((m) => m.momentId === this.activeMomentId) ||
      this.bootstrap.world.moments[0]
    );
  }

  private isMomentFinished(): boolean {
    const sim = this.simulation;
    if (!sim || sim.refusedUnrelatedQuestion || sim.totalElapsedSeconds <= 0) return false;
    return this.currentClockSec >= sim.totalElapsedSeconds - 0.05;
  }

  private revealedSteps(): SimulationStep[] {
    const sim = this.simulation;
    if (!sim || this.currentClockSec <= 0.05) return [];
    return sim.steps.filter((s) => s.startSec <= this.currentClockSec + 0.01);
  }

  private renderShell(): void {
    this.root.innerHTML = `
      <div class="day-shell" id="day-shell-root">
        <header class="arrival-header" id="header-slot"></header>
        <div class="moment-stepper" id="moment-stepper-slot"></div>

        <main class="day-main">
          <section class="village-stage">
            <div class="viewport-wrap" id="village-viewport">
              <div class="camera-bar" id="camera-bar-slot"></div>
              <div class="moment-pill-overlay" id="moment-pill-slot"></div>
              <div class="map-legend-overlay" id="map-legend-slot"></div>
            </div>
            <div class="subtitle-deck" id="subtitle-deck-slot"></div>
          </section>

          <aside class="side-panel">
            <nav class="tab-strip" id="tab-strip-slot" role="tablist"></nav>
            <div class="tab-body" id="tab-body-slot"></div>
          </aside>
        </main>

        <footer class="attribution-footer" id="footer-slot"></footer>

        <dialog id="prediction-dialog" class="prediction-dialog" closedby="any" aria-labelledby="prediction-dialog-title">
          <div id="prediction-dialog-body"></div>
        </dialog>
      </div>
    `;

    this.shellEl = this.root.querySelector<HTMLElement>('#day-shell-root');
    this.viewportSlot = this.root.querySelector<HTMLElement>('#village-viewport');
    this.dialogEl = this.root.querySelector<HTMLDialogElement>('#prediction-dialog');

    if (this.dialogEl && !('closedBy' in HTMLDialogElement.prototype)) {
      const dlg = this.dialogEl;
      dlg.addEventListener('click', (event) => {
        if (event.target !== dlg) return;
        const rect = dlg.getBoundingClientRect();
        const inside =
          rect.top <= event.clientY &&
          event.clientY <= rect.top + rect.height &&
          rect.left <= event.clientX &&
          event.clientX <= rect.left + rect.width;
        if (!inside) dlg.close();
      });
    }

    this.updateDynamicContent();
  }

  private openPredictionDialog = (): void => {
    if (!this.dialogEl) return;
    if (typeof this.dialogEl.showModal === 'function') {
      if (!this.dialogEl.open) this.dialogEl.showModal();
    } else {
      this.dialogEl.setAttribute('open', '');
    }
  };

  private renderExecutionSourceBadge(sim: SimulationResponse): string {
    const t = UI_STRINGS[this.locale];
    const datePart = sim.executedAtDate ? ` · ${sim.executedAtDate}` : '';
    if (sim.executionSource === 'live_gemini') {
      return `${t.sourceLiveGemini} · ${sim.modelUsed}${datePart}`;
    }
    if (sim.executionSource === 'saved_gemini_replay' && sim.savedFromLiveGemini) {
      return `${t.sourceSavedGemini} · ${sim.modelUsed}${datePart}`;
    }
    return `${t.sourceFixture} · ${sim.modelUsed}`;
  }

  private renderCameraBar(): void {
    const t = UI_STRINGS[this.locale];
    const camBar = this.root.querySelector<HTMLElement>('#camera-bar-slot');
    if (!camBar) return;
    const spotLabel = MOMENT_SPOT_CAM_LABELS[this.activeMomentId][this.locale];
    const presets: { id: CameraPreset; label: string }[] = [
      { id: 'follow', label: t.camFollow },
      { id: 'home', label: t.camHome },
      { id: 'field', label: spotLabel },
      { id: 'map', label: t.camMap },
    ];
    camBar.innerHTML = presets
      .map(
        (p) =>
          `<button type="button" class="btn ${this.cameraPreset === p.id ? 'btn--active' : ''}" data-cam="${p.id}" data-testid="cam-btn-${p.id}">${p.label}</button>`,
      )
      .join('');
    camBar.querySelectorAll<HTMLButtonElement>('[data-cam]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const preset = btn.dataset.cam as CameraPreset;
        this.cameraPreset = preset;
        this.callbacks.onCameraPresetChange?.(preset);
        this.renderCameraBar();
      });
    });
  }

  private computeCurrentSubtitle(): { actorTag: string; text: string } {
    const sim = this.simulation;
    const world = this.bootstrap.world;
    if (!sim) {
      return {
        actorTag: '',
        text: pickText(world.arrivalIntro.body, this.locale),
      };
    }
    if (sim.refusedUnrelatedQuestion && sim.refusalMessage) {
      return { actorTag: '', text: pickText(sim.refusalMessage, this.locale) };
    }
    if (this.isMomentFinished()) {
      return { actorTag: '', text: pickText(sim.closingMessage, this.locale) };
    }
    if (this.currentClockSec <= 0.2) {
      return { actorTag: '', text: pickText(sim.incidentSummary, this.locale) };
    }
    const activeSteps = sim.steps.filter(
      (s) => this.currentClockSec >= s.startSec && this.currentClockSec <= s.endSec,
    );
    const chosen =
      activeSteps.find((s) => s.kind === 'resident_action') || activeSteps[activeSteps.length - 1];
    if (chosen) {
      return {
        actorTag: pickText(chosen.actorLabel, this.locale),
        text: pickText(chosen.messageToResident, this.locale),
      };
    }
    return { actorTag: '', text: pickText(sim.incidentSummary, this.locale) };
  }

  private renderSubtitleDeck(): void {
    const t = UI_STRINGS[this.locale];
    const sim = this.simulation;
    const deck = this.root.querySelector<HTMLElement>('#subtitle-deck-slot');
    if (!deck) return;

    const sub = this.computeCurrentSubtitle();
    const maxSec = Math.max(1, sim?.totalElapsedSeconds ?? 1);

    deck.innerHTML = `
      <p class="subtitle-line" id="live-subtitle-el" data-testid="live-subtitle">
        ${sub.actorTag ? `<span class="subtitle-actor-tag">${sub.actorTag}</span>` : ''}${sub.text}
      </p>
      <div class="thin-bar-row">
        <button type="button" class="btn" id="btn-play-pause" data-testid="play-pause-btn" ${!sim || sim.refusedUnrelatedQuestion ? 'disabled' : ''}>
          ${this.isPlaying ? t.pauseBtn : t.playBtn}
        </button>
        <button type="button" class="btn" id="btn-restart" data-testid="restart-btn" ${!sim || sim.refusedUnrelatedQuestion ? 'disabled' : ''}>
          ${t.restartBtn}
        </button>
        <input
          type="range"
          class="thin-scrubber"
          id="clock-slider"
          data-testid="clock-slider"
          min="0"
          max="${maxSec}"
          step="0.5"
          value="${this.currentClockSec}"
          aria-label="Timeline"
          ${!sim || sim.refusedUnrelatedQuestion ? 'disabled' : ''}
        />
        <span class="clock-readout" id="clock-readout-text">
          ${formatClockMmSs(this.currentClockSec)} / ${formatClockMmSs(sim?.totalElapsedSeconds ?? 0)}
        </span>
      </div>
    `;

    deck.querySelector('#btn-play-pause')?.addEventListener('click', () => {
      if (!sim) return;
      this.isPlaying = !this.isPlaying;
      if (this.isPlaying && this.currentClockSec >= sim.totalElapsedSeconds) {
        this.setClock(0);
      }
      this.renderSubtitleDeck();
    });
    deck.querySelector('#btn-restart')?.addEventListener('click', () => {
      this.isPlaying = true;
      this.setClock(0);
      this.renderSubtitleDeck();
    });
    deck.querySelector<HTMLInputElement>('#clock-slider')?.addEventListener('input', (e) => {
      this.isPlaying = false;
      this.setClock(Number((e.target as HTMLInputElement).value));
      this.renderSubtitleDeck();
    });
  }

  private renderStepCard(s: SimulationStep, isRedecision: boolean, includeTestIds: boolean): string {
    const t = UI_STRINGS[this.locale];
    const stepDone = !includeTestIds || this.currentClockSec >= s.endSec - 0.05 || this.isMomentFinished();
    const inProgressLabel = this.locale === 'ko' ? '진행 중' : 'In progress';
    return `
      <article class="step-item" data-step-card="${s.stepIndex}">
        <div class="step-item__head">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span class="step-item__actor">${s.stepIndex}. ${pickText(s.actorLabel, this.locale)}</span>
            ${
              isRedecision
                ? `<span class="badge badge--fact" data-testid="redecision-badge">${t.badgeRedecided}</span>`
                : ''
            }
            ${
              s.isSimulatedConnection && s.connectionBadge
                ? `<span class="badge badge--sim" data-testid="simulated-connection-badge">${pickText(s.connectionBadge, this.locale)}</span>`
                : ''
            }
            ${
              s.assumptionBadge
                ? `<span class="badge badge--${s.assumptionBadge}">${basisLabel(s.assumptionBadge, this.locale)}</span>`
                : ''
            }
          </div>
          ${
            stepDone
              ? `<div class="step-item__numbers">
                   <span
                     ${includeTestIds ? `data-testid="step-duration-${s.stepIndex}"` : ''}
                     data-raw-seconds="${s.durationSeconds}"
                   >${formatSeconds(s.durationSeconds, this.locale)}</span>
                   <span>·</span>
                   <span
                     ${includeTestIds ? `data-testid="step-cost-${s.stepIndex}"` : ''}
                     data-raw-krw="${s.costKrw}"
                   >${formatKrw(s.costKrw, this.locale)}</span>
                 </div>`
              : `<span class="badge badge--fact">${inProgressLabel}</span>`
          }
        </div>
        <div class="step-item__window">
          ${stepDone ? `[${s.startSec.toFixed(1)}s → ${s.endSec.toFixed(1)}s] · ` : ''}${pickText(s.actionLabel, this.locale)}
        </div>
        <p class="step-item__speech">“${pickText(s.messageToResident, this.locale)}”</p>
      </article>
    `;
  }

  private renderLivedProgressSlot(): string {
    const t = UI_STRINGS[this.locale];
    const sim = this.simulation;
    const { world } = this.bootstrap;
    if (!sim) return '';

    if (sim.refusedUnrelatedQuestion && sim.refusalMessage) {
      return `
        <div class="step-item" data-testid="unrelated-refusal-card">
          <p class="step-item__speech" style="margin:0;">${pickText(sim.refusalMessage, this.locale)}</p>
        </div>
      `;
    }

    const visibleSteps = this.revealedSteps();
    const finished = this.isMomentFinished();
    this.lastRenderedStepCount = visibleSteps.length;
    this.lastRenderedFinished = finished;

    const nextMap: Partial<Record<MomentId, MomentId>> = {
      morning: 'afternoon',
      afternoon: 'evening',
      evening: 'night',
    };
    const nextMomentId = nextMap[this.activeMomentId];

    return `
      ${
        this.activeMomentId === 'night'
          ? `<div style="font-size:12px;color:var(--muted-foreground);">${t.noDiagnosisNotice}</div>`
          : ''
      }
      <div class="panel-section">
        <h2 class="section-title">${t.happeningNowHeader}</h2>
        <div class="step-list" data-testid="lived-steps-list">
          ${visibleSteps.map((s) => this.renderStepCard(s, false, true)).join('')}
        </div>
      </div>

      ${
        finished
          ? `<div class="panel-section" data-testid="moment-complete-card">
               <h2 class="section-title">${t.momentFinishedHeader}</h2>
               <div class="summary-metrics">
                 <div class="metric-box">
                   <div class="metric-box__label">${t.totalElapsedLabel}</div>
                   <div
                     class="metric-box__value"
                     data-testid="total-elapsed-seconds"
                     data-raw-seconds="${sim.totalElapsedSeconds}"
                   >${formatSeconds(sim.totalElapsedSeconds, this.locale)}</div>
                 </div>
                 <div class="metric-box">
                   <div class="metric-box__label">${t.totalCostLabel}</div>
                   <div
                     class="metric-box__value"
                     data-testid="total-cost-krw"
                     data-raw-krw="${sim.totalCostKrw}"
                   >${formatKrw(sim.totalCostKrw, this.locale)}</div>
                 </div>
                 <div class="metric-box">
                   <div class="metric-box__label">${t.cumulativeElapsedLabel}</div>
                   <div
                     class="metric-box__value"
                     data-testid="cumulative-elapsed-seconds"
                     data-raw-seconds="${sim.cumulativeElapsedSeconds ?? sim.totalElapsedSeconds}"
                   >${formatSeconds(sim.cumulativeElapsedSeconds ?? sim.totalElapsedSeconds, this.locale)}</div>
                 </div>
                 <div class="metric-box">
                   <div class="metric-box__label">${t.cumulativeCostLabel}</div>
                   <div
                     class="metric-box__value"
                     data-testid="cumulative-cost-krw"
                     data-raw-krw="${sim.cumulativeCostKrw ?? sim.totalCostKrw}"
                   >${formatKrw(sim.cumulativeCostKrw ?? sim.totalCostKrw, this.locale)}</div>
                 </div>
               </div>
               <p style="margin:4px 0 0;font-size:13px;color:var(--accent-strong);font-weight:500;" data-testid="closing-message">
                 ${pickText(sim.closingMessage, this.locale)}
               </p>
               ${
                 nextMomentId
                   ? `<button
                        type="button"
                        class="btn btn--primary"
                        style="width:100%;margin-top:6px;"
                        data-next-moment="${nextMomentId}"
                        data-testid="next-moment-btn"
                        ${this.isBusy ? 'disabled' : ''}
                      >${t.nextMomentBtn[this.activeMomentId as 'morning' | 'afternoon' | 'evening']}</button>`
                   : `<div class="day-complete-box" data-testid="day-complete-card">
                        <h3 style="margin:0;font-size:13.5px;font-weight:600;color:var(--foreground);">
                          ${t.dayCompleteHeader}
                        </h3>
                        <div class="summary-metrics">
                          <div class="metric-box">
                            <div class="metric-box__label">${t.fullDayTimeLabel}</div>
                            <div
                              class="metric-box__value"
                              data-testid="full-day-total-seconds"
                              data-raw-seconds="${sim.cumulativeElapsedSeconds ?? sim.totalElapsedSeconds}"
                            >${formatSeconds(sim.cumulativeElapsedSeconds ?? sim.totalElapsedSeconds, this.locale)}</div>
                          </div>
                          <div class="metric-box">
                            <div class="metric-box__label">${t.fullDayCostLabel}</div>
                            <div
                              class="metric-box__value"
                              data-testid="full-day-total-cost-krw"
                              data-raw-krw="${sim.cumulativeCostKrw ?? sim.totalCostKrw}"
                            >${formatKrw(sim.cumulativeCostKrw ?? sim.totalCostKrw, this.locale)}</div>
                          </div>
                        </div>
                        <div class="metric-box">
                          <div class="metric-box__label">${t.monthlyLivingLabel}</div>
                          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:2px;">
                            <span
                              class="metric-box__value"
                              style="margin:0;"
                              data-testid="full-day-monthly-living-krw"
                              data-raw-krw="${world.monthlyLivingCost.amountKrw}"
                            >${formatKrw(world.monthlyLivingCost.amountKrw, this.locale)}</span>
                            <span class="badge badge--${world.monthlyLivingCost.basis}">
                              ${basisLabel(world.monthlyLivingCost.basis, this.locale)}
                            </span>
                          </div>
                          <p style="margin:4px 0 0;font-size:11.5px;color:var(--muted-foreground);">
                            ${pickText(world.monthlyLivingCost.note, this.locale)}
                          </p>
                        </div>
                      </div>`
               }
             </div>`
          : `<div class="step-item" style="font-size:12.5px;color:var(--muted-foreground);" data-testid="moment-unfolding-note">
               ${t.unfoldingByMoment[this.activeMomentId]}
             </div>`
      }
    `;
  }

  private bindLivedProgressActions(): void {
    const slot = this.root.querySelector<HTMLElement>('#lived-progress-slot');
    if (!slot) return;
    slot.querySelector<HTMLButtonElement>('[data-next-moment]')?.addEventListener('click', (e) => {
      const target = (e.currentTarget as HTMLButtonElement).dataset.nextMoment as MomentId;
      if (target) void this.callbacks.onSelectMoment(target);
    });
  }

  private renderChronologicalAiLog(sim: SimulationResponse): string {
    const t = UI_STRINGS[this.locale];
    const stepByIdx = new Map<number, SimulationStep>(sim.steps.map((s) => [s.stepIndex, s]));
    const renderedStepIndices = new Set<number>();
    const cards: string[] = [];

    for (const entry of sim.decisionLog) {
      if (entry.entryType === 'rejected') {
        cards.push(`
          <article class="step-item step-item--rejected" data-testid="decision-rejected-${entry.seq}">
            <div class="step-item__head">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <span class="badge badge--rejected">${t.badgeRejected}</span>
                <span class="step-item__actor">${pickText(entry.summary, this.locale)}</span>
              </div>
              <span class="step-item__window">Turn ${entry.turn} · t=${entry.commonClockSec.toFixed(1)}s</span>
            </div>
            <p class="step-item__reason">${entry.detail}</p>
          </article>
        `);
      } else if (entry.entryType === 'estimate') {
        cards.push(`
          <article class="step-item" data-testid="decision-estimate-${entry.seq}">
            <div class="step-item__head">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <span class="badge badge--plan">${t.badgeEstimate}</span>
                <span>${pickText(entry.summary, this.locale)}</span>
              </div>
              <span class="step-item__window">Turn ${entry.turn}</span>
            </div>
            ${entry.detail ? `<p class="step-item__reason">${entry.detail}</p>` : ''}
          </article>
        `);
      } else if (entry.entryType === 'accepted') {
        if (entry.linkedStepIndex !== null && entry.linkedStepIndex !== undefined) {
          const linked = stepByIdx.get(entry.linkedStepIndex);
          if (linked && !renderedStepIndices.has(linked.stepIndex)) {
            renderedStepIndices.add(linked.stepIndex);
            cards.push(this.renderStepCard(linked, entry.isRedecisionAfterRejection, false));
            continue;
          }
        }
        cards.push(`
          <article class="step-item" data-testid="decision-accepted-meta-${entry.seq}">
            <div class="step-item__head">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                ${entry.isRedecisionAfterRejection ? `<span class="badge badge--fact" data-testid="redecision-badge">${t.badgeRedecided}</span>` : ''}
                <span class="step-item__actor">${pickText(entry.summary, this.locale)}</span>
              </div>
              <span class="step-item__window">Turn ${entry.turn}</span>
            </div>
          </article>
        `);
      }
    }

    for (const s of sim.steps) {
      if (!renderedStepIndices.has(s.stepIndex)) {
        renderedStepIndices.add(s.stepIndex);
        cards.push(this.renderStepCard(s, false, false));
      }
    }
    return cards.join('');
  }

  private renderChoicesMarkup(moment: DayMomentConfig, activeChoiceId: string | undefined): string {
    const t = UI_STRINGS[this.locale];
    const sim = this.simulation;

    if (moment.momentId === 'night') {
      const defaultChoice = moment.choices.find((c) => c.isDefault) || moment.choices[0];
      const otherChoices = moment.choices.filter((c) => c.choiceId !== defaultChoice.choiceId);
      return `
        <div class="choice-list">
          <button
            type="button"
            class="btn choice-btn ${!sim?.userQuestion && activeChoiceId === defaultChoice.choiceId ? 'btn--active' : ''}"
            data-choice-id="${defaultChoice.choiceId}"
            data-testid="choice-btn-${defaultChoice.choiceId}"
            ${this.isBusy ? 'disabled' : ''}
          >
            ${pickText(defaultChoice.label, this.locale)}
          </button>

          <button
            type="button"
            class="btn"
            style="align-self:flex-start;"
            id="btn-toggle-other-conditions"
            data-testid="toggle-other-conditions-btn"
            ${this.isBusy ? 'disabled' : ''}
          >
            ${this.showOtherNightConditions ? t.otherConditionsToggleHide : t.otherConditionsToggleShow}
          </button>

          ${
            this.showOtherNightConditions
              ? otherChoices
                  .map(
                    (ch) => `
                    <button
                      type="button"
                      class="btn choice-btn ${!sim?.userQuestion && activeChoiceId === ch.choiceId ? 'btn--active' : ''}"
                      data-choice-id="${ch.choiceId}"
                      data-testid="choice-btn-${ch.choiceId}"
                      ${this.isBusy ? 'disabled' : ''}
                    >
                      ${pickText(ch.label, this.locale)}
                    </button>
                  `,
                  )
                  .join('')
              : ''
          }
        </div>
      `;
    }

    return `
      <div class="choice-list">
        ${moment.choices
          .map(
            (ch) => `
            <button
              type="button"
              class="btn choice-btn ${!sim?.userQuestion && activeChoiceId === ch.choiceId ? 'btn--active' : ''}"
              data-choice-id="${ch.choiceId}"
              data-testid="choice-btn-${ch.choiceId}"
              ${this.isBusy ? 'disabled' : ''}
            >
              ${pickText(ch.label, this.locale)}
            </button>
          `,
          )
          .join('')}
      </div>
    `;
  }

  private renderTabBody(): void {
    const t = UI_STRINGS[this.locale];
    const { world, region } = this.bootstrap;
    const sim = this.simulation;
    const moment = this.getCurrentMomentConfig();
    const body = this.root.querySelector<HTMLElement>('#tab-body-slot');
    if (!body) return;

    if (this.activeTab === 'my-day') {
      const activeChoiceId =
        sim?.choiceId ||
        (moment.momentId === 'night' ? sim?.scenarioId : undefined) ||
        moment.choices.find((c) => c.isDefault)?.choiceId;

      body.innerHTML = `
        <section class="panel-section">
          <h2 class="section-title">${t.chooseActionByMoment[moment.momentId]}</h2>
          <p style="margin:0;font-size:13px;color:var(--muted-foreground);">${pickText(moment.prompt, this.locale)}</p>
          ${this.renderChoicesMarkup(moment, activeChoiceId)}

          <label class="section-title" for="question-input-el" style="margin-top:6px;">${t.askQuestionLabel}</label>
          <form class="question-form" id="question-form-el">
            <input
              id="question-input-el"
              type="text"
              class="question-input"
              data-testid="question-input"
              placeholder="${pickText(moment.questionPlaceholder, this.locale)}"
              value="${this.questionDraft.replace(/"/g, '&quot;')}"
              ${this.isBusy ? 'disabled' : ''}
            />
            <button type="submit" class="btn btn--primary" data-testid="question-submit-btn" ${this.isBusy ? 'disabled' : ''}>
              ${this.isBusy ? t.runningStatus : t.askSubmitBtn}
            </button>
          </form>

          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:2px;">
            <button type="button" class="btn" id="btn-run-live-gemini" data-testid="run-gemini-btn" ${this.isBusy ? 'disabled' : ''}>
              ${this.isBusy ? t.runningStatus : t.rerunGeminiBtn}
            </button>
          </div>
        </section>

        <div id="lived-progress-slot">${this.renderLivedProgressSlot()}</div>
      `;

      body.querySelector('#btn-toggle-other-conditions')?.addEventListener('click', () => {
        this.showOtherNightConditions = !this.showOtherNightConditions;
        this.renderTabBody();
      });

      body.querySelectorAll<HTMLButtonElement>('[data-choice-id]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const cid = btn.dataset.choiceId;
          if (cid) void this.callbacks.onSelectChoice(this.activeMomentId, cid);
        });
      });

      const qInput = body.querySelector<HTMLInputElement>('#question-input-el');
      qInput?.addEventListener('input', () => {
        this.questionDraft = qInput.value;
      });
      body.querySelector('#question-form-el')?.addEventListener('submit', (e) => {
        e.preventDefault();
        const q = (qInput?.value || '').trim();
        if (!q) return;
        this.questionDraft = '';
        void this.callbacks.onAskQuestion(this.activeMomentId, q);
      });
      body.querySelector('#btn-run-live-gemini')?.addEventListener('click', () => {
        void this.callbacks.onRunLiveGemini(this.activeMomentId);
      });
      this.bindLivedProgressActions();
      return;
    }

    if (this.activeTab === 'tech-cost') {
      body.innerHTML = `
        <section class="panel-section">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
            <span class="badge badge--assumption" data-testid="world-temp-badge">
              ${pickText(world.worldDataBadge, this.locale)}
            </span>
          </div>
          <p style="margin:0;font-size:12px;color:var(--muted-foreground);">${pickText(world.worldDataNote, this.locale)}</p>

          <div class="metric-box">
            <div class="metric-box__label">${t.monthlyLivingLabel}</div>
            <div class="metric-box__value" style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <span>${formatKrw(world.monthlyLivingCost.amountKrw, this.locale)}</span>
              <span class="badge badge--${world.monthlyLivingCost.basis}">${basisLabel(world.monthlyLivingCost.basis, this.locale)}</span>
            </div>
            <p style="margin:4px 0 0;font-size:11.5px;color:var(--muted-foreground);">${pickText(world.monthlyLivingCost.note, this.locale)}</p>
          </div>
        </section>

        <section class="panel-section">
          <h2 class="section-title">${t.alreadyStartedHeader}</h2>
          <div class="product-list">
            ${region.alreadyStarted
              .map(
                (item) => `
                <div class="product-row">
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                    <a href="${item.url}" target="_blank" rel="noopener noreferrer">${pickText(item.label, this.locale)}</a>
                    <span class="badge badge--${item.basis}">${basisLabel(item.basis, this.locale)}</span>
                  </div>
                </div>
              `,
              )
              .join('')}
          </div>
        </section>

        <section class="panel-section">
          <h2 class="section-title">${t.worldFacilitiesHeader}</h2>
          <div class="product-list">
            ${world.facilities
              .map(
                (fac) => `
                <div class="product-row" data-testid="facility-card-${fac.id}">
                  <div class="product-row__head">
                    <span>${pickText(fac.name, this.locale)}</span>
                    <span class="badge badge--${fac.basis}">${basisLabel(fac.basis, this.locale)}</span>
                  </div>
                  <div class="product-row__meta">
                    <div>${pickText(fac.note, this.locale)}</div>
                  </div>
                </div>
              `,
              )
              .join('')}
          </div>
        </section>

        <section class="panel-section">
          <h2 class="section-title">${t.productsHeader}</h2>
          <div class="product-list">
            ${world.products
              .map((p) => {
                const costSpec = p.costPolicy[world.versionMode] || p.costPolicy['ideal'];
                const canDoStr = p.canDo.map((c) => pickText(c.label, this.locale)).join(', ');
                const cannotDoStr = p.cannotDo.map((c) => pickText(c.label, this.locale)).join(', ');
                const srcLinks =
                  p.availability.sources.length > 0
                    ? p.availability.sources
                        .map(
                          (src) =>
                            `<a href="${src.url}" target="_blank" rel="noopener noreferrer">${pickText(src.title, this.locale)}</a>`,
                        )
                        .join(' · ')
                    : `<span>${t.noSourceAssumption}</span>`;

                return `
                  <div class="product-row" data-testid="product-card-${p.id}">
                    <div class="product-row__head">
                      <span>${pickText(p.name, this.locale)}</span>
                      <span class="badge badge--${p.availability.yearBasis}">
                        ${p.availability.availableFromYear} · ${basisLabel(p.availability.yearBasis, this.locale)}
                      </span>
                    </div>
                    <div class="product-row__meta">
                      <div><strong>${t.canDoLabel}:</strong> ${canDoStr}</div>
                      <div><strong>${t.cannotDoLabel}:</strong> ${cannotDoStr}</div>
                      <div>
                        <strong>${t.speedLabel}:</strong> ${p.speedKmh.value} km/h
                        <span class="badge badge--${p.speedKmh.basis}">${basisLabel(p.speedKmh.basis, this.locale)}</span>
                      </div>
                      <div>
                        <strong>${t.costLabel}:</strong> ${pickText(costSpec.monthlyReferenceNote, this.locale)}
                        <span class="badge badge--${costSpec.basis}">${basisLabel(costSpec.basis, this.locale)}</span>
                      </div>
                      <div>
                        <strong>${t.regionalAvailLabel}:</strong> ${pickText(p.availability.regionalNote, this.locale)}
                        <span class="badge badge--${p.availability.regionalBasis}">${basisLabel(p.availability.regionalBasis, this.locale)}</span>
                      </div>
                      <div><strong>${t.sourcesLabel}:</strong> ${srcLinks}</div>
                    </div>
                  </div>
                `;
              })
              .join('')}
          </div>
        </section>
      `;
      return;
    }

    // Tab 3 ONLY: AI Judgment Log, Common-Clock Gantt Schedule, Tokens, and OSM Verification Table!
    const totalSec = Math.max(1, sim?.totalElapsedSeconds ?? 1);
    body.innerHTML = `
      ${
        sim
          ? `<section class="panel-section">
               <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                 <span class="badge ${sim.qaSummary.allPassed ? 'badge--fact' : 'badge--rejected'}" data-testid="qa-status-badge">
                   ${sim.qaSummary.allPassed ? t.qaBadgePassed : t.qaBadgeFailed}
                 </span>
                 <span class="badge badge--plan" data-testid="execution-source-badge">
                   ${this.renderExecutionSourceBadge(sim)}
                 </span>
               </div>
               ${
                 sim.tokenUsage && sim.tokenUsage.totalTokens > 0
                   ? `<div style="padding:6px 10px;border:1px solid var(--border);border-radius:var(--radius-md);font-size:11.5px;color:var(--muted-foreground);display:flex;justify-content:space-between;">
                        <span>${t.tokensUsedLabel} (${sim.tokenUsage.turnCount} turns)</span>
                        <span style="font-family:var(--font-mono);color:var(--foreground);" data-testid="token-usage-readout">
                          ${sim.tokenUsage.totalTokens.toLocaleString()} tok
                        </span>
                      </div>`
                   : ''
               }
             </section>

             <section class="panel-section">
               <h2 class="section-title">${t.scheduleHeader}</h2>
               <div class="gantt-tracks" data-testid="gantt-schedule">
                 ${sim.steps
                   .map((s) => {
                     const leftPct = ((s.startSec / totalSec) * 100).toFixed(2);
                     const widthPct = Math.max(2, ((s.endSec - s.startSec) / totalSec) * 100).toFixed(2);
                     return `
                       <div class="gantt-row">
                         <span class="gantt-row__label">${s.stepIndex}. ${pickText(s.actorLabel, this.locale)}</span>
                         <div class="gantt-row__lane">
                           <div class="gantt-bar" style="left:${leftPct}%;width:${widthPct}%"></div>
                         </div>
                       </div>
                     `;
                   })
                   .join('')}
               </div>
             </section>

             <section class="panel-section">
               <h2 class="section-title">${t.aiLogHeader}</h2>
               <div class="step-list" data-testid="chronological-log">
                 ${this.renderChronologicalAiLog(sim)}
               </div>
             </section>`
          : ''
      }

      <section class="panel-section">
        <h2 class="section-title">${t.osmVerifyHeader}</h2>
        <table class="osm-table" data-testid="osm-verification-table">
          <thead>
            <tr>
              <th>${this.locale === 'ko' ? '분류' : 'Category'}</th>
              <th>${this.locale === 'ko' ? '자료 내용' : 'OpenStreetMap Status'}</th>
            </tr>
          </thead>
          <tbody>
            ${region.osmFacilityVerification
              .map(
                (row) => `
                <tr>
                  <td><strong>${pickText(row.category, this.locale)}</strong></td>
                  <td>${pickText(row.summary, this.locale)}</td>
                </tr>
              `,
              )
              .join('')}
          </tbody>
        </table>
      </section>
    `;
  }

  private renderMomentStepper(): void {
    const stepper = this.root.querySelector<HTMLElement>('#moment-stepper-slot');
    if (!stepper) return;
    const { world } = this.bootstrap;
    const sim = this.simulation;

    const carrySec = sim?.carryOverElapsedSeconds ?? 0;
    const carryCost = sim?.carryOverCostKrw ?? 0;
    const showCarry = carrySec > 0 || carryCost > 0;

    stepper.innerHTML = `
      <div class="moment-stepper__pills" role="navigation" aria-label="Moments of the day">
        ${world.moments
          .map((m) => {
            const active = m.momentId === this.activeMomentId;
            return `
              <button
                type="button"
                class="btn moment-step-btn ${active ? 'btn--active' : ''}"
                data-moment-btn="${m.momentId}"
                data-testid="moment-step-${m.momentId}"
                ${this.isBusy ? 'disabled' : ''}
              >
                ${MOMENT_SHORT_LABELS[m.momentId][this.locale]} · ${m.localClockLabel}
              </button>
            `;
          })
          .join('')}
      </div>
      ${
        showCarry
          ? `<div class="moment-stepper__cumulative" data-testid="carry-over-readout">
               ${
                 this.locale === 'ko'
                   ? `이전 순간까지 누적: ${formatSeconds(carrySec, 'ko')} · ${formatKrw(carryCost, 'ko')}`
                   : `Carried over today: ${formatSeconds(carrySec, 'en')} · ${formatKrw(carryCost, 'en')}`
               }
             </div>`
          : ''
      }
    `;

    stepper.querySelectorAll<HTMLButtonElement>('[data-moment-btn]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const mid = btn.dataset.momentBtn as MomentId;
        if (mid && mid !== this.activeMomentId) {
          void this.callbacks.onSelectMoment(mid);
        }
      });
    });
  }

  private updateDynamicContent(): void {
    const t = UI_STRINGS[this.locale];
    const { world, map } = this.bootstrap;
    const moment = this.getCurrentMomentConfig();

    // Toggle nocturnal UI theme ONLY at Night ("어두운 화면은 밤에만 나온다")
    if (this.shellEl) {
      this.shellEl.classList.toggle('day-shell--night', this.activeMomentId === 'night');
    }

    const headerHeadline =
      moment.momentId === 'morning'
        ? pickText(world.arrivalIntro.headline, this.locale)
        : t.arrivalHeadlineByMoment[moment.momentId];
    const headerBody =
      moment.momentId === 'morning'
        ? pickText(world.arrivalIntro.body, this.locale)
        : t.arrivalBodyByMoment[moment.momentId];

    const header = this.root.querySelector<HTMLElement>('#header-slot')!;
    header.innerHTML = `
      <div class="arrival-header__intro">
        <span class="eyebrow">${t.eyebrow}</span>
        <div class="arrival-title-row">
          <h1 class="arrival-title" data-testid="arrival-headline">${headerHeadline}</h1>
        </div>
        <p class="arrival-subtitle" data-testid="arrival-body">${headerBody}</p>
      </div>
      <div class="arrival-header__actions">
        ${
          world.isPost2027Prediction
            ? `<button type="button" class="btn btn--warm-pill" id="btn-prediction-why" data-testid="prediction-banner-btn">
                 <span>${pickText(world.predictionBanner, this.locale)}</span>
                 <span>· ${t.whyPredictionBtn}</span>
               </button>`
            : ''
        }
        <button type="button" class="btn" id="btn-lang-toggle" data-testid="lang-toggle">
          ${t.langToggleLabel}
        </button>
      </div>
    `;
    header.querySelector('#btn-prediction-why')?.addEventListener('click', this.openPredictionDialog);
    header.querySelector('#btn-lang-toggle')?.addEventListener('click', () => {
      this.setLocale(this.locale === 'en' ? 'ko' : 'en');
    });

    this.renderMomentStepper();
    this.renderCameraBar();

    const momentPill = this.root.querySelector<HTMLElement>('#moment-pill-slot')!;
    momentPill.textContent = `${moment.localClockLabel} · ${pickText(moment.title, this.locale)}`;

    const legendSlot = this.root.querySelector<HTMLElement>('#map-legend-slot')!;
    legendSlot.innerHTML = `<span data-testid="house-model-legend">${t.houseLegendBadge}</span>`;

    this.renderSubtitleDeck();

    const tabStrip = this.root.querySelector<HTMLElement>('#tab-strip-slot')!;
    const tabs: { id: InspectorTab; label: string }[] = [
      { id: 'my-day', label: t.tabMyDay },
      { id: 'tech-cost', label: t.tabTechCost },
      { id: 'ai-sources', label: t.tabAiSources },
    ];
    tabStrip.innerHTML = tabs
      .map(
        (tb) => `
        <button
          type="button"
          role="tab"
          aria-selected="${this.activeTab === tb.id}"
          class="tab-btn ${this.activeTab === tb.id ? 'tab-btn--active' : ''}"
          data-tab="${tb.id}"
          data-testid="tab-${tb.id}"
        >${tb.label}</button>
      `,
      )
      .join('');
    tabStrip.querySelectorAll<HTMLButtonElement>('[data-tab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.setActiveTab(btn.dataset.tab as InspectorTab);
      });
    });

    this.renderTabBody();

    const footer = this.root.querySelector<HTMLElement>('#footer-slot')!;
    footer.innerHTML = `
      <div data-testid="map-attributions">
        <span>${t.footerRoadsLabel} <a href="${map.sources.roadsAndPois.url}" target="_blank" rel="noopener noreferrer">${map.sources.roadsAndPois.attribution}</a></span>
        <span> · </span>
        <span>${t.footerTerrainLabel} <a href="${map.sources.terrain.url}" target="_blank" rel="noopener noreferrer">${map.sources.terrain.attribution}</a></span>
        <span> · </span>
        <span>${pickText(map.sources.houses.note, this.locale)}</span>
      </div>
      <div>${t.securityClearedNote}</div>
    `;

    const dlgBody = this.root.querySelector<HTMLElement>('#prediction-dialog-body')!;
    dlgBody.innerHTML = `
      <h1 id="prediction-dialog-title">${pickText(world.predictionReasons.headline, this.locale)}</h1>
      <ul>
        ${world.predictionReasons.points.map((pt) => `<li>${pickText(pt, this.locale)}</li>`).join('')}
      </ul>
      <form method="dialog" style="display:flex;justify-content:flex-end;">
        <button type="submit" class="btn btn--primary" autofocus>${t.closeDialogBtn}</button>
      </form>
    `;

    this.updateClockDependentDom();
  }

  private updateClockDependentDom(): void {
    const sim = this.simulation;
    if (!sim) return;

    const subEl = this.root.querySelector<HTMLElement>('#live-subtitle-el');
    if (subEl) {
      const sub = this.computeCurrentSubtitle();
      subEl.innerHTML = `${sub.actorTag ? `<span class="subtitle-actor-tag">${sub.actorTag}</span>` : ''}${sub.text}`;
    }

    const readout = this.root.querySelector<HTMLElement>('#clock-readout-text');
    if (readout) {
      readout.textContent = `${formatClockMmSs(this.currentClockSec)} / ${formatClockMmSs(sim.totalElapsedSeconds)}`;
    }

    const slider = this.root.querySelector<HTMLInputElement>('#clock-slider');
    if (slider && document.activeElement !== slider) {
      slider.value = String(this.currentClockSec);
    }

    if (this.activeTab === 'my-day') {
      const revCount = this.revealedSteps().length;
      const fin = this.isMomentFinished();
      if (revCount !== this.lastRenderedStepCount || fin !== this.lastRenderedFinished) {
        const slot = this.root.querySelector<HTMLElement>('#lived-progress-slot');
        if (slot) {
          slot.innerHTML = this.renderLivedProgressSlot();
          this.bindLivedProgressActions();
        }
      }
    }

    for (const step of sim.steps) {
      const card = this.root.querySelector<HTMLElement>(`[data-step-card="${step.stepIndex}"]`);
      if (!card) continue;
      const active = this.currentClockSec >= step.startSec && this.currentClockSec <= step.endSec;
      card.classList.toggle('step-item--active', active);
    }
  }

  private startPlaybackLoop(): void {
    this.lastTickMs = performance.now();
    const tick = (now: number) => {
      this.playbackRaf = requestAnimationFrame(tick);
      const dtSec = Math.min(0.1, (now - this.lastTickMs) / 1000);
      this.lastTickMs = now;
      if (!this.isPlaying || !this.simulation || this.simulation.refusedUnrelatedQuestion) return;

      const next = this.currentClockSec + dtSec * this.speedMultiplier;
      if (next >= this.simulation.totalElapsedSeconds) {
        this.currentClockSec = this.simulation.totalElapsedSeconds;
        this.isPlaying = false;
        this.renderSubtitleDeck();
      } else {
        this.currentClockSec = next;
      }
      this.callbacks.onClockChange?.(this.currentClockSec);
      this.updateClockDependentDom();
    };
    this.playbackRaf = requestAnimationFrame(tick);
  }

  public dispose(): void {
    cancelAnimationFrame(this.playbackRaf);
  }
}
