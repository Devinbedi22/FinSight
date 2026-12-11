"use client";

import { useEffect, useMemo, useRef, useState } from "react";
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
import {
  createSpeechRecognition,
  encodeWavFile,
  mergeFloat32Chunks,
  type BrowserSpeechRecognition,
} from "@/lib/audio-recorder";
import { Icon, Panel, PanelHeading, StatusBadge } from "@/components/ui";

const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

export type VoiceSegment = {
  speaker: string;
  role: string;
  start: number;
  end: number;
  transcript: string;
  confidence: number;
  stress: number;
  sentiment: string;
  valence: number;
  tone: string;
};

export type TimelineSlice = {
  start: number;
  end: number;
  confidence: number;
  stress: number;
  valence: number;
  sentiment: string;
  tone: string;
  energy: number;
};

export type VoiceCall = {
  id: number;
  title: string;
  call_date: string;
  overall_sentiment: string;
  confidence_score: number;
  stress_score: number;
  valence?: number;
  arousal?: number;
  multimodal_score: number;
  tone_mismatch: boolean;
  mismatch_warning?: string | null;
  duration_seconds: number;
  segments_count?: number;
};

export type VoiceResponse = {
  ticker: string;
  status: string;
  calls_count: number;
  latest_call: VoiceCall | null;
  calls: VoiceCall[];
};

export function VoiceSentimentCard({ ticker }: { ticker: string }) {
  const [data, setData] = useState<VoiceResponse | null>(null);
  const [selectedCallId, setSelectedCallId] = useState<number | null>(null);
  const [callDetail, setCallDetail] = useState<{ segments: VoiceSegment[]; timeline?: TimelineSlice[] } | null>(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");

  // Audio upload / Live Mic modal state
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadTranscript, setUploadTranscript] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");

  // Live microphone capture state
  const [recording, setRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const chunksRef = useRef<Float32Array[]>([]);
  const speechRef = useRef<BrowserSpeechRecognition | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");

    fetch(`${API}/voice/companies/${encodeURIComponent(ticker)}`, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(`Voice API returned ${res.status}`);
        return res.json() as Promise<VoiceResponse>;
      })
      .then((resData) => {
        if (!active) return;
        setData(resData);
        if (resData.latest_call) {
          setSelectedCallId(resData.latest_call.id);
        } else {
          setSelectedCallId(null);
          setCallDetail(null);
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Voice sentiment unavailable.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [ticker]);

  useEffect(() => {
    if (!selectedCallId) return;
    let active = true;
    setDetailLoading(true);

    fetch(`${API}/voice/${selectedCallId}`, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(`Call details returned ${res.status}`);
        return res.json();
      })
      .then((detail) => {
        if (active) setCallDetail(detail);
      })
      .catch(() => {
        if (active) setCallDetail(null);
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });

    return () => {
      active = false;
    };
  }, [selectedCallId]);

  useEffect(() => {
    if (!uploadFile) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(uploadFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [uploadFile]);

  const stopRecording = () => {
    setRecording(false);
    if (timerRef.current) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (animFrameRef.current) {
      window.cancelAnimationFrame(animFrameRef.current);
      animFrameRef.current = null;
    }
    if (speechRef.current) {
      try {
        speechRef.current.stop();
      } catch {
        // Ignore already-stopped recognition
      }
      speechRef.current = null;
    }
    const sampleRate = audioCtxRef.current?.sampleRate ?? 16000;
    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close();
      audioCtxRef.current = null;
    }

    if (chunksRef.current.length > 0) {
      const merged = mergeFloat32Chunks(chunksRef.current);
      const wavFile = encodeWavFile(merged, sampleRate, `${ticker.toLowerCase()}_mic_clip.wav`);
      setUploadFile(wavFile);
      if (!uploadTitle.trim()) {
        setUploadTitle(`${ticker} Live Microphone Briefing`);
      }
    }
  };

  const startRecording = async () => {
    setUploadError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const audioCtx = new AudioCtx();
      audioCtxRef.current = audioCtx;
      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      const processor = audioCtx.createScriptProcessor(4096, 1, 1);
      processorRef.current = processor;
      chunksRef.current = [];

      processor.onaudioprocess = (event) => {
        const inputData = event.inputBuffer.getChannelData(0);
        chunksRef.current.push(new Float32Array(inputData));
      };

      source.connect(analyser);
      analyser.connect(processor);
      processor.connect(audioCtx.destination);

      // Live browser Speech-to-Text (free Web Speech API when available)
      const speech = createSpeechRecognition();
      if (speech) {
        speech.continuous = true;
        speech.interimResults = true;
        speech.lang = "en-US";
        speech.onresult = (evt) => {
          const text = Array.from(evt.results)
            .map((res) => res[0].transcript)
            .join(" ")
            .trim();
          if (text) setUploadTranscript(text);
        };
        try {
          speech.start();
          speechRef.current = speech;
        } catch {
          // Non-fatal if speech recognition cannot start
        }
      }

      setRecording(true);
      setRecordSeconds(0);
      timerRef.current = window.setInterval(() => {
        setRecordSeconds((prev) => prev + 1);
      }, 1000);

      // Animate live waveform
      const bufferLength = analyser.frequencyBinCount;
      const dataArray = new Uint8Array(bufferLength);
      const drawWaveform = () => {
        const canvas = canvasRef.current;
        if (!canvas) return;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        analyser.getByteTimeDomainData(dataArray);
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = "rgba(18, 14, 35, 0.35)";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.lineWidth = 2;
        ctx.strokeStyle = "#a78bfa";
        ctx.beginPath();
        const sliceWidth = canvas.width / bufferLength;
        let x = 0;
        for (let i = 0; i < bufferLength; i += 1) {
          const v = dataArray[i] / 128.0;
          const y = (v * canvas.height) / 2;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
          x += sliceWidth;
        }
        ctx.lineTo(canvas.width, canvas.height / 2);
        ctx.stroke();
        animFrameRef.current = window.requestAnimationFrame(drawWaveform);
      };
      animFrameRef.current = window.requestAnimationFrame(drawWaveform);
    } catch (err) {
      setUploadError(
        err instanceof Error
          ? `Microphone permission denied or unavailable: ${err.message}`
          : "Could not access microphone.",
      );
    }
  };

  useEffect(() => {
    return () => {
      if (recording) stopRecording();
    };
  }, [recording]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadFile) {
      setUploadError("Please record from your microphone or select a WAV audio file.");
      return;
    }
    setUploading(true);
    setUploadError("");

    try {
      const formData = new FormData();
      formData.append("ticker", ticker);
      formData.append("title", uploadTitle || `${ticker} Custom Audio Clip`);
      formData.append("file", uploadFile);
      if (uploadTranscript.trim()) {
        formData.append("transcript", uploadTranscript.trim());
      }

      const res = await fetch(`${API}/voice/upload`, {
        method: "POST",
        body: formData,
      });
      const result = await res.json();
      if (!res.ok) throw new Error(result.detail ?? "Upload failed.");

      setUploadOpen(false);
      setUploadFile(null);
      setUploadTitle("");
      setUploadTranscript("");

      const refreshRes = await fetch(`${API}/voice/companies/${encodeURIComponent(ticker)}`, { cache: "no-store" });
      if (refreshRes.ok) {
        const refreshed = await refreshRes.json();
        setData(refreshed);
        setSelectedCallId(result.id);
      }
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Failed to analyze audio clip.");
    } finally {
      setUploading(false);
    }
  };

  const trendData = useMemo(() => {
    if (!data?.calls?.length) return [];
    return [...data.calls]
      .sort((a, b) => new Date(a.call_date).getTime() - new Date(b.call_date).getTime())
      .map((c) => ({
        label: c.title.split(" ").slice(0, 2).join(" "),
        date: new Date(c.call_date).toLocaleDateString(),
        confidence: Math.round(c.confidence_score * 100),
        stress: Math.round(c.stress_score * 100),
        multimodal: Math.round(c.multimodal_score * 100),
      }));
  }, [data?.calls]);

  const activeCall = data?.calls.find((c) => c.id === selectedCallId) ?? data?.latest_call ?? null;

  return (
    <Panel className="mb-5 overflow-hidden">
      <PanelHeading
        title="Executive vocal tone & earnings audio"
        detail="Acoustic prosody model analyzing pitch variability, volume dynamics, hesitation pauses, and multimodal tone divergence."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => setUploadOpen(true)}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel-raised)] px-2.5 text-[11px] font-semibold text-[var(--text)] hover:bg-[var(--line-soft)]"
            >
              <Icon name="mic" size={13} />
              Record / Upload Audio
            </button>
            <StatusBadge tone={error ? "red" : loading ? "muted" : activeCall?.tone_mismatch ? "amber" : "green"}>
              {error ? "Unavailable" : loading ? "Loading audio" : activeCall?.tone_mismatch ? "Tone mismatch" : "Acoustic model active"}
            </StatusBadge>
          </div>
        }
      />

      <div className="p-4 sm:p-6">
        {loading ? (
          <div className="space-y-3" role="status">
            <div className="h-4 w-1/3 animate-pulse rounded bg-[var(--panel-raised)]" />
            <div className="h-24 animate-pulse rounded-lg bg-[var(--panel-raised)]" />
          </div>
        ) : error || !data || !activeCall ? (
          <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-6 text-center">
            <p className="text-xs text-[var(--muted)]">{error || `No earnings call voice recordings analyzed for ${ticker} yet.`}</p>
            <button
              onClick={() => setUploadOpen(true)}
              className="mt-3 inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] px-3 text-xs font-semibold text-[var(--accent-strong)] hover:bg-[var(--panel-raised)]"
            >
              <Icon name="mic" size={14} />
              Record or upload audio to analyze
            </button>
          </div>
        ) : (
          <div>
            {activeCall.tone_mismatch && (
              <div role="alert" className="mb-5 rounded-xl border border-warning/40 bg-warning/10 p-4 text-xs leading-5 text-warning">
                <div className="flex items-center gap-2 font-semibold">
                  <Icon name="spark" size={15} />
                  Acoustic Tone Divergence Detected
                </div>
                <p className="mt-1">{activeCall.mismatch_warning ?? "Optimistic phrasing diverges from elevated acoustic vocal stress."}</p>
              </div>
            )}

            {/* Top Score Cards */}
            <div className="grid gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-4">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--subtle)]">Executive confidence</p>
                <p className="mt-2 text-2xl font-bold tabular-nums text-[var(--text)]">
                  {(activeCall.confidence_score * 100).toFixed(0)}%
                </p>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--line)]">
                  <div
                    className="h-full bg-accent transition-all duration-300"
                    style={{ width: `${Math.min(100, Math.max(5, activeCall.confidence_score * 100))}%` }}
                  />
                </div>
                <p className="mt-1 text-[10px] text-[var(--muted)]">Firmness &amp; volume stability</p>
              </div>

              <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-4">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--subtle)]">Stress / Hesitation</p>
                <p className={`mt-2 text-2xl font-bold tabular-nums ${activeCall.stress_score > 0.4 ? "text-negative" : "text-positive"}`}>
                  {(activeCall.stress_score * 100).toFixed(0)}%
                </p>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--line)]">
                  <div
                    className={`h-full transition-all duration-300 ${activeCall.stress_score > 0.4 ? "bg-negative" : "bg-positive"}`}
                    style={{ width: `${Math.min(100, Math.max(5, activeCall.stress_score * 100))}%` }}
                  />
                </div>
                <p className="mt-1 text-[10px] text-[var(--muted)]">Pitch variance &amp; pause frequency</p>
              </div>

              <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-4">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--subtle)]">Multimodal sentiment</p>
                <p className="mt-2 text-2xl font-bold tabular-nums text-[var(--accent-strong)]">
                  {activeCall.multimodal_score > 0 ? `+${(activeCall.multimodal_score * 100).toFixed(0)}` : (activeCall.multimodal_score * 100).toFixed(0)}
                </p>
                <p className="mt-2 text-[10px] text-[var(--muted)]">
                  Classification: <span className="font-semibold uppercase text-[var(--text)]">{activeCall.overall_sentiment}</span>
                </p>
                <p className="text-[10px] text-[var(--subtle)]">Weighted text + vocal affect</p>
              </div>

              <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-4">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--subtle)]">Call recording</p>
                <p className="mt-2 line-clamp-1 text-sm font-semibold text-[var(--text)]">{activeCall.title}</p>
                <p className="mt-1 text-[10px] text-[var(--muted)]">
                  {new Date(activeCall.call_date).toLocaleDateString()} · {activeCall.duration_seconds >= 60 ? `${Math.round(activeCall.duration_seconds / 60)} mins` : `${activeCall.duration_seconds.toFixed(1)}s`}
                </p>
                <p className="mt-2 text-[10px] text-[var(--accent-strong)]">
                  {data.calls_count} recording{data.calls_count === 1 ? "" : "s"} indexed
                </p>
              </div>
            </div>

            {/* Quarter-over-Quarter Executive Tone Trend */}
            {trendData.length > 1 && (
              <div className="mt-6 rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--subtle)]">
                      Quarter-over-Quarter Executive Vocal Trend
                    </h3>
                    <p className="mt-0.5 text-[10px] text-[var(--muted)]">
                      Tracks management confidence vs. vocal stress across consecutive earnings calls
                    </p>
                  </div>
                </div>
                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={trendData}>
                      <CartesianGrid stroke="var(--line-soft)" strokeDasharray="3 3" />
                      <XAxis dataKey="label" tick={{ fill: "var(--subtle)", fontSize: 10 }} />
                      <YAxis domain={[0, 100]} tick={{ fill: "var(--subtle)", fontSize: 10 }} unit="%" />
                      <Tooltip
                        contentStyle={{ background: "var(--panel-raised)", border: "1px solid var(--line)", borderRadius: 8, fontSize: 11 }}
                      />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line type="monotone" dataKey="confidence" name="Confidence %" stroke="var(--positive)" strokeWidth={2.2} />
                      <Line type="monotone" dataKey="stress" name="Stress %" stroke="var(--negative)" strokeWidth={2} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {/* Second-by-Second Acoustic Timeline (for live uploaded/recorded clips) */}
            {callDetail?.timeline && callDetail.timeline.length > 1 && (
              <div className="mt-5 rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-4">
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--subtle)]">
                  Second-by-Second Acoustic Prosody Waveform
                </h3>
                <div className="h-44">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={callDetail.timeline.map((t) => ({ window: `${t.start}s`, confidence: Math.round(t.confidence * 100), stress: Math.round(t.stress * 100) }))}>
                      <CartesianGrid stroke="var(--line-soft)" strokeDasharray="3 3" />
                      <XAxis dataKey="window" tick={{ fill: "var(--subtle)", fontSize: 10 }} />
                      <YAxis domain={[0, 100]} tick={{ fill: "var(--subtle)", fontSize: 10 }} unit="%" />
                      <Tooltip contentStyle={{ background: "var(--panel-raised)", border: "1px solid var(--line)", borderRadius: 8, fontSize: 11 }} />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Area type="monotone" dataKey="confidence" name="Confidence %" stroke="var(--accent-strong)" fill="var(--accent-strong)" fillOpacity={0.2} />
                      <Area type="monotone" dataKey="stress" name="Stress %" stroke="var(--negative)" fill="var(--negative)" fillOpacity={0.18} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {/* Segment Diarization Timeline */}
            <div className="mt-6">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--subtle)]">
                  Speaker Diarization &amp; Audio Timeline
                </h3>
                {data.calls.length > 1 && (
                  <div className="flex flex-wrap gap-1.5">
                    {data.calls.map((c) => (
                      <button
                        key={c.id}
                        onClick={() => setSelectedCallId(c.id)}
                        className={`rounded px-2.5 py-1 text-[10px] font-semibold transition-colors ${
                          selectedCallId === c.id
                            ? "border border-accent/40 bg-accent/20 text-accent-strong"
                            : "bg-[var(--panel-soft)] text-[var(--muted)] hover:text-white"
                        }`}
                      >
                        {c.title.split(" ").slice(0, 2).join(" ")}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {detailLoading ? (
                <div className="p-4 text-xs text-[var(--muted)]">Loading speaker segments…</div>
              ) : callDetail?.segments && callDetail.segments.length > 0 ? (
                <div className="divide-y divide-[var(--line-soft)] rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)]">
                  {callDetail.segments.map((seg, idx) => (
                    <div key={idx} className="p-4 sm:p-5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-accent/20 text-[10px] font-bold text-accent-strong">
                            {seg.speaker.charAt(0)}
                          </span>
                          <span className="text-xs font-semibold text-[var(--text)]">{seg.speaker}</span>
                          <span className="text-[10px] text-[var(--subtle)]">({seg.role})</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-[10px] text-[var(--subtle)]">
                            {Math.floor(seg.start / 60)}:{(seg.start % 60).toFixed(0).padStart(2, "0")} –{" "}
                            {Math.floor(seg.end / 60)}:{(seg.end % 60).toFixed(0).padStart(2, "0")}
                          </span>
                          <span
                            className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                              seg.sentiment === "positive"
                                ? "bg-positive/15 text-positive"
                                : seg.sentiment === "negative"
                                ? "bg-negative/15 text-negative"
                                : "bg-[var(--line)] text-[var(--muted)]"
                            }`}
                          >
                            {seg.tone || seg.sentiment}
                          </span>
                        </div>
                      </div>
                      <p className="mt-3 text-xs italic leading-6 text-[var(--muted)]">
                        “{seg.transcript}”
                      </p>
                      <div className="mt-3 flex flex-wrap gap-4 text-[10px] text-[var(--subtle)]">
                        <span>Confidence: <strong className="text-[var(--text)]">{(seg.confidence * 100).toFixed(0)}%</strong></span>
                        <span>Stress index: <strong className="text-[var(--text)]">{(seg.stress * 100).toFixed(0)}%</strong></span>
                        <span>Valence affect: <strong className="text-[var(--text)]">{seg.valence >= 0 ? `+${seg.valence.toFixed(2)}` : seg.valence.toFixed(2)}</strong></span>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rounded-xl border border-[var(--line-soft)] p-4 text-xs text-[var(--muted)]">
                  No segment timestamps recorded for this call.
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Live Microphone & WAV Upload Modal */}
      {uploadOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-[var(--line-soft)] pb-4">
              <div className="flex items-center gap-2">
                <Icon name="mic" size={18} />
                <h3 className="text-sm font-semibold text-[var(--text)]">Live Voice Capture &amp; Audio Upload ({ticker})</h3>
              </div>
              <button
                type="button"
                onClick={() => {
                  if (recording) stopRecording();
                  setUploadOpen(false);
                }}
                className="text-[var(--muted)] hover:text-white"
              >
                <Icon name="close" size={16} />
              </button>
            </div>

            <form onSubmit={handleUpload} className="mt-4 space-y-4">
              {/* Live Mic Capture Section */}
              <div className="rounded-xl border border-[var(--line-soft)] bg-[var(--panel-soft)] p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold text-[var(--text)]">Live Browser Microphone (16-bit PCM WAV)</p>
                    <p className="text-[10px] text-[var(--subtle)]">Speak an executive statement to test live prosody &amp; tone divergence</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => (recording ? stopRecording() : void startRecording())}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
                      recording
                        ? "bg-negative text-white"
                        : "border border-accent/40 bg-accent/20 text-accent-strong hover:bg-accent/30"
                    }`}
                  >
                    <Icon name="mic" size={13} />
                    {recording ? `Stop (${recordSeconds}s)` : "Record Mic"}
                  </button>
                </div>
                {recording && (
                  <canvas ref={canvasRef} width={420} height={56} className="mt-3 w-full rounded-lg border border-[var(--line)]" />
                )}
                {previewUrl && !recording && (
                  <div className="mt-3">
                    <audio controls src={previewUrl} className="h-8 w-full" />
                  </div>
                )}
              </div>

              <div>
                <label className="block text-xs font-semibold text-[var(--text)]">Title / Occasion</label>
                <input
                  type="text"
                  placeholder="e.g. CEO Analyst Interview or Live Voice Test"
                  value={uploadTitle}
                  onChange={(e) => setUploadTitle(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-[var(--line)] bg-[var(--panel-soft)] px-3 py-2 text-xs text-[var(--text)]"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[var(--text)]">Or Upload WAV Audio File</label>
                <input
                  type="file"
                  accept=".wav,audio/wav"
                  onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                  className="mt-1.5 w-full text-xs text-[var(--muted)] file:mr-3 file:rounded-md file:border-0 file:bg-accent/20 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-accent-strong hover:file:bg-accent/30"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[var(--text)]">
                  Transcript (Auto-filled on Mic when supported, or edit manually)
                </label>
                <textarea
                  rows={3}
                  placeholder="Spoken transcript to fuse FinBERT phrasing with acoustic pitch and stress..."
                  value={uploadTranscript}
                  onChange={(e) => setUploadTranscript(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-[var(--line)] bg-[var(--panel-soft)] px-3 py-2 text-xs text-[var(--text)] placeholder:text-[var(--subtle)]"
                />
              </div>

              {uploadError && (
                <p className="rounded bg-negative/15 p-2 text-xs text-negative">{uploadError}</p>
              )}

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    if (recording) stopRecording();
                    setUploadOpen(false);
                  }}
                  className="rounded-lg border border-[var(--line)] px-4 py-2 text-xs font-semibold text-[var(--muted)] hover:bg-[var(--panel-raised)]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={uploading || recording}
                  className="rounded-lg bg-accent px-4 py-2 text-xs font-semibold text-[#241f32] hover:bg-accent-strong disabled:opacity-40"
                >
                  {uploading ? "Analyzing acoustic prosody…" : "Run Voice Analysis"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </Panel>
  );
}
