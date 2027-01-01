import type { components } from '../types';
import {
  UI_STRINGS,
  basisLabel,
  formatClockMmSs,
  formatKrw,
  formatSeconds,
  pickText,
  type Locale,
} from '../i18n/messages';
import type { CameraPreset } from '../scene/VillageScene';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type SimulationResponse = components['schemas']['SimulationResponse'];
type SimulationStep = components['schemas']['SimulationStep'];

export interface AppViewCallbacks {
  onSelectScenario: (scenarioId: string) => Promise<void>;
  onRunLiveGemini: () => Promise<void>;
  onReplaySaved: () => Promise<void>;
  onLocaleChange?: (locale: Locale) => void;
  onClockChange?: (clockSec: number) => void;
  onCameraPresetChange?: (preset: CameraPreset) => void;
}

export class AppView {
  private readonly root: HTMLElement;
  private bootstrap: BootstrapResponse;
  private simulation: SimulationResponse | null;
  private readonly callbacks: AppViewCallbacks;

  private locale: Locale = 'en';
  private isBusy = false;
  private isPlaying = true;
  private speedMultiplier = 10;
  private currentClockSec = 0;
  private cameraPreset: CameraPreset = 'overview';
  private playbackRaf = 0;
  private lastTickMs = 0;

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
    this.simulation = initialSimulation;
    this.callbacks = callbacks;

    this.renderShell();
    this.startPlaybackLoop();
  }

  public getViewportElement(): HTMLElement {
    if (!this.viewportSlot) {
      throw new Error('Viewport element not mounted');
    }
    return this.viewportSlot;
  }

  public getLocale(): Locale {
    return this.locale;
  }

  public setLocale(locale: Locale): void {
    this.locale = locale;
    document.documentElement.lang = locale;
    this.callbacks.onLocaleChange?.(locale);
    this.updateDynamicContent();
  }

  public setBootstrapAndSimulation(bootstrap: BootstrapResponse, sim: SimulationResponse | null): void {
    this.bootstrap = bootstrap;
    this.simulation = sim;
    this.currentClockSec = 0;
    this.isPlaying = Boolean(sim);
    this.callbacks.onClockChange?.(0);
    this.updateDynamicContent();
  }

  public setSimulation(sim: SimulationResponse | null, resetClock = true): void {
    this.simulation = sim;
    if (resetClock) {
      this.currentClockSec = 0;
      this.isPlaying = Boolean(sim);
      this.callbacks.onClockChange?.(0);
    }
    this.updateDynamicContent();
  }

  public setBusy(busy: boolean): void {
    this.isBusy = busy;
    this.updateDynamicContent();
  }

  public setClock(sec: number): void {
    const maxSec = this.simulation?.totalElapsedSeconds ?? 0;
    this.currentClockSec = Math.max(0, Math.min(maxSec, sec));
    this.callbacks.onClockChange?.(this.currentClockSec);
    this.updateClockDependentDom();
  }

  private renderShell(): void {
    this.root.innerHTML = `
      <div class="observatory">
        <header class="topbar" id="topbar-slot"></header>
        <nav class="scenario-bar" id="scenario-bar-slot" aria-label="Scenario Condition Selector"></nav>

        <main class="workspace">
          <section class="stage-col">
            <div class="viewport-wrap" id="village-viewport">
              <div class="camera-bar" id="camera-bar-slot"></div>
              <div class="map-legend-overlay" id="map-legend-slot"></div>
            </div>
            <div class="clock-deck" id="clock-deck-slot"></div>
          </section>

          <aside class="inspector-col" id="inspector-slot"></aside>
        </main>

        <footer class="attribution-footer" id="footer-slot"></footer>

        <dialog id="prediction-dialog" class="prediction-dialog" closedby="any" aria-labelledby="prediction-dialog-title">
          <div id="prediction-dialog-body"></div>
        </dialog>
      </div>
    `;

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

  private renderChronologicalTimeline(sim: SimulationResponse): string {
    const t = UI_STRINGS[this.locale];
    const stepByIdx = new Map<number, SimulationStep>(sim.steps.map((s) => [s.stepIndex, s]));
    const renderedStepIndices = new Set<number>();

    // Always show initial Step 1 (Health Watch alert at 0s -> 5s) first if not linked in decisionLog
    const cards: string[] = [];
    const watchStep = sim.steps[0];
    if (watchStep && !sim.decisionLog.some((d) => d.linkedStepIndex === watchStep.stepIndex)) {
      renderedStepIndices.add(watchStep.stepIndex);
      cards.push(this.renderStepCard(watchStep, false));
    }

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
            <p class="step-item__reason" style="color:var(--accent-coral);">${entry.detail}</p>
          </article>
        `);
      } else if (entry.entryType === 'estimate') {
        cards.push(`
          <article class="step-item step-item--estimate" data-testid="decision-estimate-${entry.seq}">
            <div class="step-item__head">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <span class="badge badge--plan">${t.badgeEstimate}</span>
                <span>${pickText(entry.summary, this.locale)}</span>
              </div>
              <span class="step-item__window">Turn ${entry.turn} · t=${entry.commonClockSec.toFixed(1)}s</span>
            </div>
            ${entry.detail ? `<p class="step-item__reason">${entry.detail}</p>` : ''}
          </article>
        `);
      } else if (entry.entryType === 'accepted') {
        if (entry.linkedStepIndex !== null && entry.linkedStepIndex !== undefined) {
          const linked = stepByIdx.get(entry.linkedStepIndex);
          if (linked && !renderedStepIndices.has(linked.stepIndex)) {
            renderedStepIndices.add(linked.stepIndex);
            cards.push(this.renderStepCard(linked, entry.isRedecisionAfterRejection));

            // If 119 also spawned ambulance_dispatch steps right after it, render them immediately in order
            if (linked.kind === 'medical_contact' && linked.actionId === '119') {
              for (const s of sim.steps) {
                if (s.kind === 'ambulance_dispatch' && !renderedStepIndices.has(s.stepIndex)) {
                  renderedStepIndices.add(s.stepIndex);
                  cards.push(this.renderStepCard(s, false));
                }
              }
            }
            continue;
          }
        }
        // Non-step accepted entry (e.g., report_incident_scene)
        cards.push(`
          <article class="step-item step-item--estimate" data-testid="decision-accepted-meta-${entry.seq}">
            <div class="step-item__head">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                ${entry.isRedecisionAfterRejection ? `<span class="badge badge--fact" data-testid="redecision-badge">${t.badgeRedecided}</span>` : ''}
                <span class="step-item__actor">${pickText(entry.summary, this.locale)}</span>
              </div>
              <span class="step-item__window">Turn ${entry.turn} · t=${entry.commonClockSec.toFixed(1)}s</span>
            </div>
          </article>
        `);
      }
    }

    // Ensure any remaining server steps (e.g. if decisionLog was empty in a minimal test fixture) are rendered
    for (const s of sim.steps) {
      if (!renderedStepIndices.has(s.stepIndex)) {
        renderedStepIndices.add(s.stepIndex);
        cards.push(this.renderStepCard(s, false));
      }
    }

    return cards.join('');
  }

  private renderStepCard(s: SimulationStep, isRedecision: boolean): string {
    const t = UI_STRINGS[this.locale];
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
          <div class="step-item__numbers">
            <span
              data-testid="step-duration-${s.stepIndex}"
              data-raw-seconds="${s.durationSeconds}"
            >${formatSeconds(s.durationSeconds, this.locale)}</span>
            <span>·</span>
            <span
              data-testid="step-cost-${s.stepIndex}"
              data-raw-krw="${s.costKrw}"
            >${formatKrw(s.costKrw, this.locale)}</span>
          </div>
        </div>
        <div class="step-item__window">
          [${s.startSec.toFixed(1)}s → ${s.endSec.toFixed(1)}s] · ${pickText(s.actionLabel, this.locale)} · ${pickText(s.fromLabel, this.locale)} → ${pickText(s.toLabel, this.locale)}
        </div>
        <p class="step-item__speech">“${pickText(s.messageToResident, this.locale)}”</p>
        <p class="step-item__reason">${pickText(s.reason, this.locale)}</p>
      </article>
    `;
  }

  private updateDynamicContent(): void {
    const t = UI_STRINGS[this.locale];
    const { scenario, availableScenarios, region, products, map } = this.bootstrap;
    const sim = this.simulation;

    // 1. Topbar
    const topbar = this.root.querySelector<HTMLElement>('#topbar-slot')!;
    topbar.innerHTML = `
      <div class="topbar__identity">
        <span class="eyebrow">${t.eyebrow}</span>
        <div class="topbar__title-row">
          <h1 class="display-title" data-testid="scene-title">${pickText(scenario.title, this.locale)}</h1>
          <span class="badge badge--sim">${scenario.localClockLabel}</span>
          <span class="badge badge--assumption" data-testid="active-condition-badge">${pickText(scenario.conditionBadge, this.locale)}</span>
        </div>
      </div>
      <div class="topbar__controls">
        ${
          scenario.isPost2027Prediction
            ? `<button type="button" class="btn prediction-pill" id="btn-prediction-why" data-testid="prediction-banner-btn">
                 <span>${pickText(scenario.predictionBanner, this.locale)}</span>
                 <span>· ${t.whyPredictionBtn}</span>
               </button>`
            : ''
        }
        <button type="button" class="btn btn--primary" id="btn-run-gemini" data-testid="run-gemini-btn" ${this.isBusy ? 'disabled' : ''}>
          ${this.isBusy ? t.runningStatus : t.runGeminiBtn}
        </button>
        <button type="button" class="btn" id="btn-replay-saved" data-testid="replay-saved-btn" ${this.isBusy || !this.bootstrap.savedReplay ? 'disabled' : ''}>
          ${t.replaySavedBtn}
        </button>
        <button type="button" class="btn" id="btn-lang-toggle" data-testid="lang-toggle">
          ${t.langToggleLabel}
        </button>
      </div>
    `;

    topbar.querySelector('#btn-prediction-why')?.addEventListener('click', this.openPredictionDialog);
    topbar.querySelector('#btn-run-gemini')?.addEventListener('click', () => {
      void this.callbacks.onRunLiveGemini();
    });
    topbar.querySelector('#btn-replay-saved')?.addEventListener('click', () => {
      void this.callbacks.onReplaySaved();
    });
    topbar.querySelector('#btn-lang-toggle')?.addEventListener('click', () => {
      this.setLocale(this.locale === 'en' ? 'ko' : 'en');
    });

    // 2. Scenario A / B / C selector bar
    const scenarioBar = this.root.querySelector<HTMLElement>('#scenario-bar-slot')!;
    scenarioBar.innerHTML = `
      <div class="scenario-tabs">
        <strong style="margin-right:4px;">${t.scenarioSelectorLabel}:</strong>
        ${availableScenarios
          .map(
            (item) => `
            <button
              type="button"
              class="btn ${item.scenarioId === scenario.scenarioId ? 'btn--active' : ''}"
              data-scenario-select="${item.scenarioId}"
              data-testid="scenario-tab-${item.conditionCode}"
              ${this.isBusy ? 'disabled' : ''}
            >
              ${pickText(item.conditionBadge, this.locale)}
            </button>
          `,
          )
          .join('')}
      </div>
      <div class="scenario-conditions">
        <span><strong>${t.conditionMobilityLabel}:</strong> ${pickText(scenario.conditions.mobilitySummary, this.locale)}</span>
        <span><strong>${t.conditionWeatherLabel}:</strong> ${pickText(scenario.conditions.weatherSummary, this.locale)}</span>
        <span><strong>${t.conditionStandbyLabel}:</strong> ${pickText(scenario.conditions.carStandby.label, this.locale)}</span>
      </div>
    `;
    scenarioBar.querySelectorAll<HTMLButtonElement>('[data-scenario-select]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextId = btn.dataset.scenarioSelect;
        if (nextId && nextId !== scenario.scenarioId) {
          void this.callbacks.onSelectScenario(nextId);
        }
      });
    });

    // 3. Camera Bar & Map Legend Overlay
    const camBar = this.root.querySelector<HTMLElement>('#camera-bar-slot')!;
    const presets: { id: CameraPreset; label: string }[] = [
      { id: 'overview', label: t.camOverview },
      { id: 'resident', label: t.camResident },
      { id: 'hospital', label: t.camHospital },
      { id: 'follow', label: t.camFollow },
    ];
    camBar.innerHTML = presets
      .map(
        (p) =>
          `<button type="button" class="btn ${this.cameraPreset === p.id ? 'btn--active' : ''}" data-cam="${p.id}">${p.label}</button>`,
      )
      .join('');
    camBar.querySelectorAll<HTMLButtonElement>('[data-cam]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const preset = btn.dataset.cam as CameraPreset;
        this.cameraPreset = preset;
        this.callbacks.onCameraPresetChange?.(preset);
        this.updateDynamicContent();
      });
    });

    const legendSlot = this.root.querySelector<HTMLElement>('#map-legend-slot')!;
    legendSlot.innerHTML = `
      <span data-testid="house-model-legend">${t.houseLegendBadge}</span>
      <span>·</span>
      <span>${t.securityClearedNote}</span>
    `;

    // 4. Common Simulation Clock Deck
    const clockDeck = this.root.querySelector<HTMLElement>('#clock-deck-slot')!;
    const totalSec = Math.max(1, sim?.totalElapsedSeconds ?? 1);
    clockDeck.innerHTML = sim
      ? `
        <div class="clock-deck__header">
          <div>
            <strong>${t.commonClockTitle}</strong>
            <div style="font-size:11px;color:var(--fg-soft)">${t.commonClockHint}</div>
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span class="clock-readout" id="clock-readout-text"></span>
            <button type="button" class="btn" id="btn-play-pause">${this.isPlaying ? t.pauseBtn : t.playBtn}</button>
            <button type="button" class="btn" id="btn-restart">${t.restartBtn}</button>
            ${[1, 4, 10, 25]
              .map(
                (spd) =>
                  `<button type="button" class="btn ${this.speedMultiplier === spd ? 'btn--active' : ''}" data-spd="${spd}">${spd}×</button>`,
              )
              .join('')}
          </div>
        </div>
        <input
          type="range"
          class="clock-scrubber"
          id="clock-slider"
          min="0"
          max="${sim.totalElapsedSeconds}"
          step="0.5"
          value="${this.currentClockSec}"
          aria-label="${t.commonClockTitle}"
        />
        <div class="gantt-tracks">
          ${sim.steps
            .map((s) => {
              const leftPct = ((s.startSec / totalSec) * 100).toFixed(2);
              const widthPct = Math.max(1.2, ((s.endSec - s.startSec) / totalSec) * 100).toFixed(2);
              const barMod =
                s.kind === 'medical_contact'
                  ? 'gantt-bar--medical'
                  : s.kind === 'ambulance_dispatch'
                    ? 'gantt-bar--ambulance'
                    : s.kind === 'hospital_handover'
                      ? 'gantt-bar--handover'
                      : s.actorId === 'home_robot'
                        ? 'gantt-bar--robot'
                        : s.actorId === 'delivery_drone'
                          ? 'gantt-bar--drone'
                          : s.actorId === 'health_watch'
                            ? 'gantt-bar--watch'
                            : '';
              return `
                <div class="gantt-row">
                  <span class="gantt-row__label">${s.stepIndex}. ${pickText(s.actorLabel, this.locale)}</span>
                  <div class="gantt-row__lane" data-gantt-lane>
                    <div class="gantt-bar ${barMod}" style="left:${leftPct}%;width:${widthPct}%"></div>
                    <div class="gantt-playhead" data-playhead></div>
                  </div>
                </div>
              `;
            })
            .join('')}
        </div>
      `
      : `<div style="font-size:13px;color:var(--fg-muted);">${t.noSavedResultTitle} ${t.noSavedResultHint}</div>`;

    clockDeck.querySelector('#btn-play-pause')?.addEventListener('click', () => {
      if (!sim) return;
      this.isPlaying = !this.isPlaying;
      if (this.isPlaying && this.currentClockSec >= sim.totalElapsedSeconds) {
        this.currentClockSec = 0;
      }
      this.updateDynamicContent();
    });
    clockDeck.querySelector('#btn-restart')?.addEventListener('click', () => {
      this.currentClockSec = 0;
      this.isPlaying = true;
      this.callbacks.onClockChange?.(0);
      this.updateDynamicContent();
    });
    clockDeck.querySelectorAll<HTMLButtonElement>('[data-spd]').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.speedMultiplier = Number(btn.dataset.spd || '10');
        this.updateDynamicContent();
      });
    });
    clockDeck.querySelector<HTMLInputElement>('#clock-slider')?.addEventListener('input', (e) => {
      this.isPlaying = false;
      const val = Number((e.target as HTMLInputElement).value);
      this.setClock(val);
    });

    // 5. Right Inspector Column
    const monthlyLiving = region.monthlyLivingCostEstimateKrw[String(scenario.year)]?.[scenario.versionMode];
    const inspector = this.root.querySelector<HTMLElement>('#inspector-slot')!;
    inspector.innerHTML = `
      ${
        sim
          ? `<section class="section-block">
               <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
                 <span class="badge ${sim.qaSummary.allPassed ? 'badge--fact' : 'badge--rejected'}" data-testid="qa-status-badge">
                   ${sim.qaSummary.allPassed ? t.qaBadgePassed : t.qaBadgeFailed}
                 </span>
                 <span class="badge badge--plan" data-testid="execution-source-badge">
                   ${this.renderExecutionSourceBadge(sim)}
                 </span>
               </div>
               <h2 class="section-title">${t.incidentHeader}</h2>
               <p style="margin:0 0 6px;color:var(--fg-primary)" data-testid="incident-summary">
                 ${pickText(sim.incidentSummary, this.locale)}
               </p>
               <p style="margin:0;font-size:12px;color:var(--fg-soft)">${t.noDiagnosisNotice}</p>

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
               </div>

               ${
                 sim.tokenUsage && sim.tokenUsage.totalTokens > 0
                   ? `<div style="margin-top:8px;padding:6px 10px;border:1px solid var(--border);border-radius:var(--radius-md);font-size:11px;color:var(--fg-muted);display:flex;justify-content:space-between;">
                        <span>${t.tokensUsedLabel} (${sim.tokenUsage.turnCount} turns)</span>
                        <span style="font-family:var(--font-mono);color:var(--fg-primary);" data-testid="token-usage-readout">
                          ${sim.tokenUsage.totalTokens.toLocaleString()} tok (in ${sim.tokenUsage.inputTokens.toLocaleString()} · out ${sim.tokenUsage.outputTokens.toLocaleString()})
                        </span>
                      </div>`
                   : ''
               }

               ${
                 monthlyLiving
                   ? `<div style="margin-top:8px;padding:8px 10px;border:1px solid var(--border);border-radius:var(--radius-md);font-size:12px;display:flex;justify-content:space-between;align-items:center;gap:8px;">
                        <span style="color:var(--fg-muted)">${t.monthlyLivingLabel}</span>
                        <span style="font-family:var(--font-mono);font-weight:600;">
                          ${formatKrw(monthlyLiving.amountKrw, this.locale)}
                          <span class="badge badge--${monthlyLiving.basis}">${basisLabel(monthlyLiving.basis, this.locale)}</span>
                        </span>
                      </div>`
                   : ''
               }

               <p style="margin:8px 0 0;font-size:12px;color:var(--accent-mint)" data-testid="closing-message">
                 ${pickText(sim.closingMessage, this.locale)}
               </p>
             </section>

             <section class="section-block">
               <h2 class="section-title">${t.stepsHeader}</h2>
               <div class="step-list" id="step-list-slot" data-testid="chronological-log">
                 ${this.renderChronologicalTimeline(sim)}
               </div>
             </section>`
          : `<section class="section-block" data-testid="no-saved-replay-banner">
               <h2 class="section-title">${t.noSavedResultTitle}</h2>
               <p style="margin:0;color:var(--fg-muted);font-size:13px;">${t.noSavedResultHint}</p>
             </section>`
      }

      <section class="section-block">
        <h2 class="section-title">${t.productsHeader}</h2>
        <div class="product-list">
          ${products
            .map((p) => {
              const costSpec = p.costPolicy[scenario.versionMode] || p.costPolicy['ideal'];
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
                      <strong>${t.yearAvailLabel}:</strong> ${pickText(p.availability.yearNote, this.locale)}
                      <span class="badge badge--${p.availability.yearBasis}">${basisLabel(p.availability.yearBasis, this.locale)}</span>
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

      <section class="section-block">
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

    // 6. Attribution Footer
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

    // 7. Prediction Rationale Dialog
    const dlgBody = this.root.querySelector<HTMLElement>('#prediction-dialog-body')!;
    dlgBody.innerHTML = `
      <h1 id="prediction-dialog-title">${pickText(scenario.predictionReasons.headline, this.locale)}</h1>
      <ul>
        ${scenario.predictionReasons.points.map((pt) => `<li>${pickText(pt, this.locale)}</li>`).join('')}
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
    const total = Math.max(1, sim.totalElapsedSeconds);
    const pct = Math.min(100, (this.currentClockSec / total) * 100);

    const readout = this.root.querySelector<HTMLElement>('#clock-readout-text');
    if (readout) {
      readout.textContent = `${formatClockMmSs(this.currentClockSec)} / ${formatClockMmSs(sim.totalElapsedSeconds)} (${this.currentClockSec.toFixed(1)}s)`;
    }

    const slider = this.root.querySelector<HTMLInputElement>('#clock-slider');
    if (slider && document.activeElement !== slider) {
      slider.value = String(this.currentClockSec);
    }

    this.root.querySelectorAll<HTMLElement>('[data-playhead]').forEach((ph) => {
      ph.style.left = `${pct.toFixed(2)}%`;
    });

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
      if (!this.isPlaying || !this.simulation) return;

      const next = this.currentClockSec + dtSec * this.speedMultiplier;
      if (next >= this.simulation.totalElapsedSeconds) {
        this.currentClockSec = this.simulation.totalElapsedSeconds;
        this.isPlaying = false;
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
