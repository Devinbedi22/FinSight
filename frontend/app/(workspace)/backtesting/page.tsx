"use client";

import { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CompanySearch, type CompanyOption } from "@/components/company-search";
import { EmptyState, PageHeader, Panel, PanelHeading, StatusBadge } from "@/components/ui";

const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";
const periods = ["6mo", "1y", "5y"] as const;
type Period = typeof periods[number];
const quickTickers = ["NVDA", "AAPL", "MSFT", "TSLA", "AMZN", "GOOGL"] as const;

type Gate = { gate: string; status: string; detail: string };
type SignalData = {
  ticker: string;
  company: string;
  sector: string;
  decision: "TRADE" | "WATCH" | "ABSTAIN";
  conviction_score: number;
  gates: Gate[];
  evaluated_at: string;
  disclaimer: string;
};

type PerfMetrics = {
  total_return: number;
  cagr: number;
  annualized_volatility: number;
  sharpe_ratio: number;
  max_drawdown: number;
  exposure?: number;
  win_rate?: number;
  trade_count?: number;
};

type BacktestSeriesPoint = {
  date: string;
  strategy_equity: number;
  buy_hold_equity: number;
  benchmark_equity: number;
  strategy_drawdown: number;
  buy_hold_drawdown: number;
};

type BacktestData = {
  ticker?: string;
  tickers?: string[];
  company?: string;
  period: string;
  sessions_evaluated: number;
  start_date: string | null;
  end_date: string | null;
  config: {
    fee_bps: number;
    use_news_gate: boolean;
    use_voice_veto: boolean;
    execution_convention?: string;
    allocation?: string;
  };
  metrics: { strategy: PerfMetrics; buy_and_hold: PerfMetrics; benchmark_spy: PerfMetrics };
  series: BacktestSeriesPoint[];
  recent_trades?: Array<{ date: string; action: string; execution_price: number; reason: string }>;
  constituents?: Array<{
    ticker: string;
    company: string;
    strategy_return: number;
    buy_hold_return: number;
    max_drawdown: number;
    exposure: number;
  }>;
  limitations: string[];
};

const legacyNotes = [
  {
    title: "Legacy notebook audit",
    detail: "The older main.ipynb shifted rolling averages into the future (look-ahead bias) and relied on missing local CSVs.",
  },
  {
    title: "Point-in-time upgrade",
    detail: "This engine evaluates technicals, news polarity, and voice prosody strictly after close[t], entering at open[t+1] with explicit fee slippage.",
  },
];

function pct(val: number | undefined | null) {
  if (val == null || !Number.isFinite(val)) return "Unavailable";
  return `${val >= 0 ? "+" : ""}${(val * 100).toFixed(2)}%`;
}

export default function BacktestingPage() {
  const [mode, setMode] = useState<"single" | "portfolio">("single");
  const [ticker, setTicker] = useState("NVDA");
  const [portfolioTickers, setPortfolioTickers] = useState<string[]>(["NVDA", "AAPL", "MSFT", "TSLA"]);
  const [period, setPeriod] = useState<Period>("1y");
  const [feeBps, setFeeBps] = useState(10);
  const [useNewsGate, setUseNewsGate] = useState(true);
  const [useVoiceVeto, setUseVoiceVeto] = useState(true);

  const [signal, setSignal] = useState<SignalData | null>(null);
  const [signalLoading, setSignalLoading] = useState(true);
  const [signalError, setSignalError] = useState("");

  const [backtest, setBacktest] = useState<BacktestData | null>(null);
  const [btLoading, setBtLoading] = useState(true);
  const [btError, setBtError] = useState("");

  useEffect(() => {
    if (mode !== "single") return;
    let active = true;
    setSignalLoading(true);
    setSignalError("");

    fetch(`${API}/strategy/signal/${encodeURIComponent(ticker)}`, { cache: "no-store" })
      .then(async (res) => {
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail ?? `Signal returned ${res.status}`);
        return data as SignalData;
      })
      .then((data) => { if (active) setSignal(data); })
      .catch((err) => { if (active) setSignalError(err instanceof Error ? err.message : "Decision gate unavailable."); })
      .finally(() => { if (active) setSignalLoading(false); });

    return () => { active = false; };
  }, [mode, ticker]);

  useEffect(() => {
    if (mode === "portfolio" && portfolioTickers.length < 2) {
      setBacktest(null);
      setBtError("Select at least 2 tickers for portfolio backtesting.");
      setBtLoading(false);
      return;
    }
    let active = true;
    setBtLoading(true);
    setBtError("");

    const params = new URLSearchParams({
      period,
      fee_bps: String(feeBps),
      use_news_gate: String(useNewsGate),
      use_voice_veto: String(useVoiceVeto),
    });

    const url =
      mode === "single"
        ? `${API}/strategy/backtest/${encodeURIComponent(ticker)}?${params}`
        : `${API}/strategy/portfolio-backtest?tickers=${encodeURIComponent(portfolioTickers.join(","))}&${params}`;

    fetch(url, { cache: "no-store" })
      .then(async (res) => {
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail ?? `Backtest returned ${res.status}`);
        return data as BacktestData;
      })
      .then((data) => { if (active) setBacktest(data); })
      .catch((err) => { if (active) { setBacktest(null); setBtError(err instanceof Error ? err.message : "Backtest unavailable."); } })
      .finally(() => { if (active) setBtLoading(false); });

    return () => { active = false; };
  }, [mode, ticker, portfolioTickers.join(","), period, feeBps, useNewsGate, useVoiceVeto]);

  const togglePortfolioTicker = (sym: string) => {
    setPortfolioTickers((prev) => {
      if (prev.includes(sym)) {
        return prev.length > 2 ? prev.filter((item) => item !== sym) : prev;
      }
      if (prev.length >= 6) return prev;
      return [...prev, sym];
    });
  };

  const decisionTone =
    signal?.decision === "TRADE" ? "green" : signal?.decision === "WATCH" ? "amber" : "red";

  const activeLabel = mode === "single" ? ticker : `${portfolioTickers.length}-Stock Basket`;

  return (
    <>
      <PageHeader
        eyebrow="Decision-Support Strategy & Simulation"
        title="Strategy & Backtesting"
        description="Integrate FinSight's technical regimes, FinBERT news sentiment, 30-day forecasts, and Voice Prosody vetoes into a point-in-time TRADE / WATCH / ABSTAIN gate and walk-forward simulation."
        action={
          <div className="flex flex-wrap items-center gap-2">
            {mode === "single" && (
              <a
                href={`${API}/companies/${encodeURIComponent(ticker)}/tear-sheet.pdf`}
                download={`FinSight_${ticker}_Research_Brief.pdf`}
                className="inline-flex min-h-8 items-center rounded-lg border border-accent/40 bg-accent/15 px-3 text-xs font-semibold text-accent-strong hover:bg-accent/25"
              >
                Export PDF Brief ↗
              </a>
            )}
            <StatusBadge tone={btError ? "red" : btLoading ? "muted" : "blue"}>
              {btError ? "Provider unavailable" : btLoading ? "Simulating…" : `${backtest?.sessions_evaluated ?? 0} sessions`}
            </StatusBadge>
          </div>
        }
      />

      {/* Mode Switch + Strategy Controls */}
      <Panel className="mb-5 p-4 sm:p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--line-soft)] pb-3">
          <div className="flex gap-2">
            <button
              onClick={() => setMode("single")}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold ${
                mode === "single" ? "bg-accent text-[#241f32]" : "border border-[var(--line)] text-[var(--muted)] hover:text-white"
              }`}
            >
              Single Stock Backtest
            </button>
            <button
              onClick={() => setMode("portfolio")}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold ${
                mode === "portfolio" ? "bg-accent text-[#241f32]" : "border border-[var(--line)] text-[var(--muted)] hover:text-white"
              }`}
            >
              Multi-Stock Portfolio (2–6 Tickers)
            </button>
          </div>
          <span className="text-[11px] text-[var(--subtle)]">
            {mode === "single" ? `Single-asset simulation for ${ticker}` : `Equal-slot basket: ${portfolioTickers.join(", ")}`}
          </span>
        </div>

        <div className="grid gap-5 lg:grid-cols-[1.1fr_0.9fr]">
          <div>
            <p className="mb-2 text-xs font-semibold text-[var(--text)]">
              {mode === "single" ? "Target company" : "Portfolio basket (click to toggle 2–6 stocks)"}
            </p>
            <div className="mb-3 flex flex-wrap gap-1.5">
              {quickTickers.map((item) => {
                const selected = mode === "single" ? ticker === item : portfolioTickers.includes(item);
                return (
                  <button
                    key={item}
                    onClick={() => (mode === "single" ? setTicker(item) : togglePortfolioTicker(item))}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                      selected
                        ? "border-accent bg-accent/20 text-accent-strong"
                        : "border-[var(--line)] bg-[var(--panel-soft)] text-[var(--muted)] hover:text-white"
                    }`}
                  >
                    {item}
                  </button>
                );
              })}
            </div>
            <CompanySearch
              selectedTickers={mode === "single" ? [ticker] : portfolioTickers}
              onSelect={(company: CompanyOption) => {
                if (mode === "single") setTicker(company.ticker);
                else togglePortfolioTicker(company.ticker);
              }}
              actionLabel={mode === "single" ? "Backtest ticker" : "Add to basket"}
              selectedLabel={mode === "single" ? "Active" : "In basket"}
              disabled={mode === "portfolio" && portfolioTickers.length >= 6}
            />
          </div>

          <div className="space-y-4 rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[var(--text)]">Simulation horizon</span>
              <div className="flex gap-1.5">
                {periods.map((p) => (
                  <button
                    key={p}
                    onClick={() => setPeriod(p)}
                    className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                      period === p ? "bg-accent text-[#241f32]" : "border border-[var(--line)] text-[var(--muted)] hover:text-white"
                    }`}
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <label htmlFor="fee-bps" className="text-xs font-semibold text-[var(--text)]">
                Slippage &amp; fee (bps per trade)
              </label>
              <input
                id="fee-bps"
                type="number"
                min={0}
                max={100}
                step={5}
                value={feeBps}
                onChange={(e) => setFeeBps(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
                className="w-24 rounded-md border border-[var(--line)] bg-[var(--panel)] px-2.5 py-1 text-right text-xs text-[var(--text)]"
              />
            </div>

            <div className="flex flex-wrap gap-4 pt-1 text-xs text-[var(--muted)]">
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={useNewsGate}
                  onChange={(e) => setUseNewsGate(e.target.checked)}
                  className="accent-[var(--accent)]"
                />
                Enable FinBERT News Gate
              </label>
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={useVoiceVeto}
                  onChange={(e) => setUseVoiceVeto(e.target.checked)}
                  className="accent-[var(--accent)]"
                />
                Enable Voice Prosody Veto
              </label>
            </div>
          </div>
        </div>
      </Panel>

      {/* Live Multi-Factor Decision Support Gate (Single Stock Mode) */}
      {mode === "single" && (
        <Panel className="mb-5 overflow-hidden">
          <PanelHeading
            title={`Live Decision-Support Gate · ${ticker}`}
            detail="Combines Technical Regime, FinBERT News Polarity, FinancialBERT 30d Forecast, and Voice Prosody Veto"
            action={
              signal ? (
                <StatusBadge tone={decisionTone}>
                  {signal.decision} · Conviction {signal.conviction_score}/100
                </StatusBadge>
              ) : undefined
            }
          />
          {signalLoading ? (
            <p className="p-5 text-xs text-[var(--muted)]" role="status">Evaluating decision-support gates…</p>
          ) : signalError || !signal ? (
            <EmptyState title="Decision gate unavailable" description={signalError || "Could not evaluate decision gates."} />
          ) : (
            <div className="p-4 sm:p-5">
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {signal.gates.map((g) => (
                  <div key={g.gate} className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-[var(--text)]">{g.gate}</span>
                      <StatusBadge
                        tone={
                          g.status === "pass"
                            ? "green"
                            : g.status === "veto"
                            ? "red"
                            : g.status === "warn"
                            ? "amber"
                            : "muted"
                        }
                      >
                        {g.status}
                      </StatusBadge>
                    </div>
                    <p className="mt-2 text-[11px] leading-5 text-[var(--muted)]">{g.detail}</p>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[10px] text-[var(--subtle)]">{signal.disclaimer}</p>
            </div>
          )}
        </Panel>
      )}

      {/* Performance Summary & Equity Curve */}
      {btLoading ? (
        <Panel className="mb-5 p-8 text-center text-xs text-[var(--muted)]">
          Running walk-forward simulation for {activeLabel}…
        </Panel>
      ) : btError || !backtest ? (
        <Panel className="mb-5 p-6">
          <EmptyState title="Backtest unavailable" description={btError || "Price history unavailable."} />
        </Panel>
      ) : (
        <>
          <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel)] p-4">
              <p className="text-[10px] uppercase tracking-wider text-[var(--subtle)]">Strategy Return</p>
              <p className={`mt-2 text-2xl font-bold tabular-nums ${backtest.metrics.strategy.total_return >= 0 ? "text-positive" : "text-negative"}`}>
                {pct(backtest.metrics.strategy.total_return)}
              </p>
              <p className="mt-1 text-[10px] text-[var(--muted)]">Buy &amp; Hold: {pct(backtest.metrics.buy_and_hold.total_return)}</p>
            </div>
            <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel)] p-4">
              <p className="text-[10px] uppercase tracking-wider text-[var(--subtle)]">Strategy Sharpe</p>
              <p className="mt-2 text-2xl font-bold tabular-nums text-[var(--text)]">
                {backtest.metrics.strategy.sharpe_ratio.toFixed(2)}
              </p>
              <p className="mt-1 text-[10px] text-[var(--muted)]">Buy &amp; Hold: {backtest.metrics.buy_and_hold.sharpe_ratio.toFixed(2)}</p>
            </div>
            <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel)] p-4">
              <p className="text-[10px] uppercase tracking-wider text-[var(--subtle)]">Max Drawdown</p>
              <p className="mt-2 text-2xl font-bold tabular-nums text-negative">
                {pct(backtest.metrics.strategy.max_drawdown)}
              </p>
              <p className="mt-1 text-[10px] text-[var(--muted)]">Buy &amp; Hold: {pct(backtest.metrics.buy_and_hold.max_drawdown)}</p>
            </div>
            <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel)] p-4">
              <p className="text-[10px] uppercase tracking-wider text-[var(--subtle)]">Market Exposure</p>
              <p className="mt-2 text-2xl font-bold tabular-nums text-[var(--accent-strong)]">
                {((backtest.metrics.strategy.exposure ?? 0) * 100).toFixed(1)}%
              </p>
              <p className="mt-1 text-[10px] text-[var(--muted)]">{backtest.metrics.strategy.trade_count} signal transitions</p>
            </div>
            <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel)] p-4">
              <p className="text-[10px] uppercase tracking-wider text-[var(--subtle)]">Active Win Rate</p>
              <p className="mt-2 text-2xl font-bold tabular-nums text-[var(--text)]">
                {((backtest.metrics.strategy.win_rate ?? 0) * 100).toFixed(1)}%
              </p>
              <p className="mt-1 text-[10px] text-[var(--muted)]">S&amp;P 500 (SPY): {pct(backtest.metrics.benchmark_spy.total_return)}</p>
            </div>
          </div>

          <div className="mb-5 grid gap-5 xl:grid-cols-2">
            <Panel className="min-w-0 overflow-hidden">
              <PanelHeading
                title="Normalized Equity Curve (Base = 100)"
                detail={`${backtest.start_date} to ${backtest.end_date} · ${backtest.config.allocation ?? backtest.config.execution_convention}`}
              />
              <div className="h-72 p-4">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={backtest.series}>
                    <CartesianGrid stroke="var(--line-soft)" strokeDasharray="3 3" />
                    <XAxis dataKey="date" tick={{ fill: "var(--subtle)", fontSize: 10 }} minTickGap={30} />
                    <YAxis tick={{ fill: "var(--subtle)", fontSize: 10 }} domain={["auto", "auto"]} />
                    <Tooltip
                      contentStyle={{ background: "var(--panel-raised)", border: "1px solid var(--line)", borderRadius: 8, fontSize: 11 }}
                    />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line type="monotone" dataKey="strategy_equity" name="FinSight Strategy" stroke="var(--accent-strong)" strokeWidth={2.2} dot={false} />
                    <Line type="monotone" dataKey="buy_hold_equity" name={`${activeLabel} Buy & Hold`} stroke="var(--positive)" strokeWidth={1.6} dot={false} />
                    <Line type="monotone" dataKey="benchmark_equity" name="S&P 500 (SPY)" stroke="var(--muted)" strokeDasharray="4 4" strokeWidth={1.4} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Panel>

            <Panel className="min-w-0 overflow-hidden">
              <PanelHeading
                title="Underwater Drawdown (%)"
                detail="Compares capital preservation during risk-off / ABSTAIN periods"
              />
              <div className="h-72 p-4">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={backtest.series}>
                    <CartesianGrid stroke="var(--line-soft)" strokeDasharray="3 3" />
                    <XAxis dataKey="date" tick={{ fill: "var(--subtle)", fontSize: 10 }} minTickGap={30} />
                    <YAxis tick={{ fill: "var(--subtle)", fontSize: 10 }} />
                    <Tooltip
                      contentStyle={{ background: "var(--panel-raised)", border: "1px solid var(--line)", borderRadius: 8, fontSize: 11 }}
                    />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Area type="monotone" dataKey="buy_hold_drawdown" name={`${activeLabel} Drawdown %`} stroke="var(--negative)" fill="var(--negative)" fillOpacity={0.14} />
                    <Area type="monotone" dataKey="strategy_drawdown" name="Strategy Drawdown %" stroke="var(--accent-strong)" fill="var(--accent-strong)" fillOpacity={0.22} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Panel>
          </div>

          {mode === "portfolio" && backtest.constituents ? (
            <Panel className="mb-5 overflow-hidden">
              <PanelHeading
                title="Portfolio Constituent Attribution"
                detail="Individual strategy performance across overlapping trading sessions"
              />
              <div className="overflow-x-auto">
                <table className="w-full min-w-[580px] text-left text-xs">
                  <thead className="bg-[var(--panel-soft)] text-[10px] uppercase tracking-wide text-[var(--subtle)]">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Ticker</th>
                      <th className="px-4 py-2.5 font-medium">Company</th>
                      <th className="px-4 py-2.5 text-right font-medium">Strategy Return</th>
                      <th className="px-4 py-2.5 text-right font-medium">Buy &amp; Hold</th>
                      <th className="px-4 py-2.5 text-right font-medium">Max Drawdown</th>
                      <th className="px-4 py-2.5 text-right font-medium">Exposure</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--line-soft)]">
                    {backtest.constituents.map((c) => (
                      <tr key={c.ticker} className="hover:bg-[var(--panel-soft)]">
                        <td className="px-4 py-2.5 font-semibold text-[var(--accent-strong)]">{c.ticker}</td>
                        <td className="px-4 py-2.5 text-[var(--text)]">{c.company}</td>
                        <td className={`px-4 py-2.5 text-right tabular-nums ${c.strategy_return >= 0 ? "text-positive" : "text-negative"}`}>{pct(c.strategy_return)}</td>
                        <td className="px-4 py-2.5 text-right tabular-nums text-[var(--muted)]">{pct(c.buy_hold_return)}</td>
                        <td className="px-4 py-2.5 text-right tabular-nums text-negative">{pct(c.max_drawdown)}</td>
                        <td className="px-4 py-2.5 text-right tabular-nums text-[var(--muted)]">{(c.exposure * 100).toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          ) : (
            <Panel className="mb-5 overflow-hidden">
              <PanelHeading
                title="Recent Signal Transitions"
                detail="Execution at next-session open after signal close"
              />
              {!backtest.recent_trades?.length ? (
                <p className="p-5 text-xs text-[var(--muted)]">No position transitions occurred during this period.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[580px] text-left text-xs">
                    <thead className="bg-[var(--panel-soft)] text-[10px] uppercase tracking-wide text-[var(--subtle)]">
                      <tr>
                        <th className="px-4 py-2.5 font-medium">Execution Date</th>
                        <th className="px-4 py-2.5 font-medium">Action</th>
                        <th className="px-4 py-2.5 text-right font-medium">Open Fill</th>
                        <th className="px-4 py-2.5 font-medium">Gate Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--line-soft)]">
                      {backtest.recent_trades.map((trade, idx) => (
                        <tr key={`${trade.date}-${idx}`} className="hover:bg-[var(--panel-soft)]">
                          <td className="px-4 py-2.5 tabular-nums text-[var(--muted)]">{trade.date}</td>
                          <td className="px-4 py-2.5">
                            <StatusBadge tone={trade.action.startsWith("ENTER") ? "green" : "amber"}>{trade.action}</StatusBadge>
                          </td>
                          <td className="px-4 py-2.5 text-right tabular-nums text-[var(--text)]">${trade.execution_price.toFixed(2)}</td>
                          <td className="px-4 py-2.5 text-[var(--muted)]">{trade.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          )}
        </>
      )}

      {/* Methodology & Legacy Transparency */}
      <Panel>
        <PanelHeading
          title="Simulation Methodology & Limitations"
          detail="Point-in-time design contrasted with legacy main.ipynb artifacts"
        />
        <div className="grid gap-px bg-[var(--line-soft)] sm:grid-cols-2">
          {legacyNotes.map((item, index) => (
            <article key={item.title} className="bg-[var(--panel)] p-5">
              <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--accent-strong)]">
                0{index + 1} · {item.title}
              </p>
              <p className="mt-2 text-xs leading-5 text-[var(--muted)]">{item.detail}</p>
            </article>
          ))}
        </div>
        {backtest?.limitations && (
          <ul className="list-disc space-y-1 border-t border-[var(--line-soft)] px-8 py-4 text-[10px] leading-4 text-[var(--subtle)]">
            {backtest.limitations.map((lim) => <li key={lim}>{lim}</li>)}
          </ul>
        )}
      </Panel>
    </>
  );
}
