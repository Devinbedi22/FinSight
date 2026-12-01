"use client";

import { useState } from "react";
import { CompanySearch, type CompanyOption } from "@/components/company-search";
import { Icon, PageHeader, Panel, PanelHeading, StatusBadge } from "@/components/ui";
import { VoiceSentimentCard } from "@/components/voice-sentiment";

const featuredCompanies = [
  { ticker: "NVDA", name: "NVIDIA Corp", note: "Record Data Center demand · High vocal confidence" },
  { ticker: "AAPL", name: "Apple Inc", note: "Services momentum · Steady / Composed executive tone" },
  { ticker: "TSLA", name: "Tesla Inc", note: "FSD guidance · Tone divergence & margin strain warning" },
  { ticker: "MSFT", name: "Microsoft Corp", note: "Cloud CapEx & Copilot · Structured delivery" },
];

export default function VoiceSentimentPage() {
  const [selectedTicker, setSelectedTicker] = useState("NVDA");

  return (
    <>
      <PageHeader
        eyebrow="Multimodal Market Intelligence"
        title="Voice & Executive Sentiment"
        description="Acoustic prosody analysis of quarterly earnings calls, CEO/CFO conference remarks, and audio interviews to detect verbal confidence, stress levels, and tone divergence."
        action={
          <StatusBadge tone="green">
            <span className="flex items-center gap-1.5">
              <Icon name="mic" size={13} />
              Acoustic Model Active
            </span>
          </StatusBadge>
        }
      />

      {/* Dynamic S&P 500 Company Search */}
      <Panel className="mb-5 p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xs font-semibold text-[var(--text)]">Select any S&amp;P 500 company</h2>
            <p className="mt-0.5 text-[11px] text-[var(--muted)]">Search the live directory to inspect indexed earnings calls or upload a custom WAV recording.</p>
          </div>
          <StatusBadge tone="blue">Active ticker: {selectedTicker}</StatusBadge>
        </div>
        <CompanySearch
          selectedTickers={[selectedTicker]}
          onSelect={(company: CompanyOption) => setSelectedTicker(company.ticker)}
          actionLabel="Inspect voice"
          selectedLabel="Selected"
        />
      </Panel>

      {/* Featured Company Selector Chips */}
      <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {featuredCompanies.map((comp) => {
          const isSelected = selectedTicker === comp.ticker;
          return (
            <button
              key={comp.ticker}
              onClick={() => setSelectedTicker(comp.ticker)}
              className={`rounded-xl border p-4 text-left transition-all ${
                isSelected
                  ? "border-accent bg-accent/15 shadow-sm"
                  : "border-[var(--line-soft)] bg-[var(--panel)] hover:border-[var(--line)] hover:bg-[var(--panel-raised)]"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="text-sm font-bold text-[var(--accent-strong)]">{comp.ticker}</span>
                <span className="text-[10px] uppercase tracking-wider text-[var(--subtle)]">Audio Indexed</span>
              </div>
              <p className="mt-1 text-xs font-semibold text-[var(--text)]">{comp.name}</p>
              <p className="mt-1.5 text-[11px] leading-4 text-[var(--muted)]">{comp.note}</p>
            </button>
          );
        })}
      </div>

      {/* Primary Voice Sentiment Analysis Card for Selected Company */}
      <VoiceSentimentCard ticker={selectedTicker} />

      {/* Methodology and Acoustic Theory Panel */}
      <Panel className="mt-6 overflow-hidden">
        <PanelHeading
          title="Methodology & Acoustic Prosody Modeling"
          detail="How FinSight extracts vocal alpha from corporate speech and conference call recordings"
        />
        <div className="grid gap-px bg-[var(--line-soft)] sm:grid-cols-2 lg:grid-cols-3">
          <div className="bg-[var(--panel)] p-5">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--accent-strong)]">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-accent/20 text-[10px]">01</span>
              Fundamental Frequency (Pitch)
            </div>
            <p className="mt-2.5 text-xs leading-5 text-[var(--muted)]">
              Monitors average pitch ($F_0$) and pitch variance ($\sigma_f$) using normalized autocorrelation. Sudden pitch elevation and erratic variability during analyst questioning correlate with cognitive tension and uncertainty.
            </p>
          </div>

          <div className="bg-[var(--panel)] p-5">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--accent-strong)]">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-accent/20 text-[10px]">02</span>
              Speech Dynamics & Pause Ratio
            </div>
            <p className="mt-2.5 text-xs leading-5 text-[var(--muted)]">
              Computes frame-level RMS energy and silent pause ratios (&lt;12% of peak volume). Elevated pause duration before forward-looking guidance indicates unscripted hesitation or defensive hedging.
            </p>
          </div>

          <div className="bg-[var(--panel)] p-5">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--accent-strong)]">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-accent/20 text-[10px]">03</span>
              Multimodal Tone Divergence
            </div>
            <p className="mt-2.5 text-xs leading-5 text-[var(--muted)]">
              Compares FinBERT linguistic text polarity against acoustic prosody. When prepared text is bullish but acoustic stress is elevated ($Stress &gt; 0.60$), FinSight triggers a <strong>Tone Mismatch Warning</strong>.
            </p>
          </div>
        </div>
        <div className="border-t border-[var(--line-soft)] p-4 text-[10px] leading-5 text-[var(--subtle)]">
          Audio processing: 16-bit PCM resampling, spectral centroid analysis, and ProsusAI FinBERT multimodal fusion. Audio analyses are persisted and linked by issuer ticker.
        </div>
      </Panel>
    </>
  );
}
