"use client";

import { useState, useMemo, useRef, useLayoutEffect, useEffect } from "react";
import gsap from "gsap";
import { ChevronLeft, ChevronRight, Download, Search } from "lucide-react";
import type { PlanPick } from "@/lib/types";
import {
  auditToneClass,
  exportPicksToCsv,
  fmtINRCompact,
  fmtPct,
  fmtViews,
  formatNiche,
  formatToken,
  parsePipeList,
  pickHigh80,
  trendToneClass,
} from "@/lib/format";

interface PortfolioExplorerProps {
  picks: PlanPick[];
  budgetInr: number;
  topUnpickedIds: string[];
  newPickIds: Set<string>;
  onInspect: (creatorId: string) => void;
  onPushback: (message: string) => void;
}

type ViewMode = "deck" | "table";
type FilterKey = "all" | "rising" | "capped" | "flagged";
type SortKey = "cost_desc" | "cost_asc" | "q50_desc" | "q50_asc" | "share_desc" | "utility_desc" | "trust_desc" | "id_asc";

export function PortfolioExplorer({
  picks,
  budgetInr,
  topUnpickedIds,
  newPickIds,
  onInspect,
  onPushback,
}: PortfolioExplorerProps) {
  const [viewMode, setViewMode] = useState<ViewMode>("deck");
  const [query, setQuery] = useState("");
  const [filterKey, setFilterKey] = useState<FilterKey>("all");
  const [sortKey, setSortKey] = useState<SortKey>("cost_desc");
  const [deckIndex, setDeckIndex] = useState(0);

  const deckStackRef = useRef<HTMLDivElement>(null);
  const tableWrapRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<{ startX: number; dx: number; el: HTMLElement | null }>({
    startX: 0,
    dx: 0,
    el: null,
  });

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = picks.filter((p) => {
      if (filterKey === "rising") {
        const s = p.trend_stage.toLowerCase();
        if (!s.includes("ris") && !s.includes("grow") && !s.includes("break") && !s.includes("hot")) return false;
      } else if (filterKey === "capped" && !p.pilot_capped) {
        return false;
      } else if (filterKey === "flagged" && parsePipeList(p.audit_flags).length === 0) {
        return false;
      }
      if (!q) return true;
      const hay = [
        p.creator_id,
        p.primary_niche,
        p.subscriber_tier,
        p.trend_stage,
        p.audit_status,
        parsePipeList(p.audit_flags).join(" "),
        parsePipeList(p.top_topics).join(" "),
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });

    return [...list].sort((a, b) => {
      switch (sortKey) {
        case "cost_desc": return b.total_cost_inr - a.total_cost_inr;
        case "cost_asc": return a.total_cost_inr - b.total_cost_inr;
        case "q50_desc": return b.pred_views_q50 - a.pred_views_q50;
        case "q50_asc": return a.pred_views_q50 - b.pred_views_q50;
        case "share_desc": return b.budget_share_pct - a.budget_share_pct;
        case "utility_desc": return b.utility_score - a.utility_score;
        case "trust_desc": return b.trust_factor - a.trust_factor;
        case "id_asc": return a.creator_id.localeCompare(b.creator_id, undefined, { numeric: true });
      }
    });
  }, [picks, query, filterKey, sortKey]);

  const safeIndex = filtered.length ? Math.min(deckIndex, filtered.length - 1) : 0;
  const maxHigh80 = useMemo(
    () => Math.max(1, ...filtered.map((p) => pickHigh80(p))),
    [filtered]
  );

  // Sync deck card stack height cleanly so controls never overlap
  useEffect(() => {
    if (viewMode !== "deck") return;
    const updateHeight = () => {
      const container = deckStackRef.current;
      if (!container) return;
      const front = container.querySelector<HTMLElement>('[data-deck-rel="0"]');
      if (front) {
        container.style.minHeight = `${Math.max(352, front.offsetHeight) + 46}px`;
      }
    };
    const raf = requestAnimationFrame(updateHeight);
    window.addEventListener("resize", updateHeight);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", updateHeight);
    };
  }, [safeIndex, filtered, viewMode]);

  // GSAP stacked card transitions with proper cleanup & reduced-motion support
  useLayoutEffect(() => {
    const container = deckStackRef.current;
    if (viewMode !== "deck" || !container || !filtered.length) return;

    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      const cards = gsap.utils.toArray<HTMLElement>("[data-deck-card]", container);

      const applyInstant = () => {
        cards.forEach((card) => {
          const idx = Number(card.dataset.deckIdx);
          const rel = idx - safeIndex;
          if (rel < 0) {
            gsap.set(card, { x: -110, y: -8, scale: 0.92, rotation: -5, opacity: 0, pointerEvents: "none", visibility: rel === -1 ? "visible" : "hidden" });
          } else if (rel === 0) {
            gsap.set(card, { x: 0, y: 0, scale: 1, rotation: 0, opacity: 1, zIndex: 30, pointerEvents: "auto", visibility: "visible" });
          } else if (rel <= 3) {
            gsap.set(card, { x: rel * 6, y: rel * 13, scale: 1 - rel * 0.04, rotation: 0, opacity: Math.max(0.28, 1 - rel * 0.24), zIndex: 30 - rel, pointerEvents: "auto", visibility: "visible" });
          } else {
            gsap.set(card, { x: 20, y: 44, scale: 0.84, opacity: 0, zIndex: 1, pointerEvents: "none", visibility: "hidden" });
          }
        });
      };

      mm.add("(prefers-reduced-motion: reduce)", applyInstant);
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        cards.forEach((card) => {
          const idx = Number(card.dataset.deckIdx);
          const rel = idx - safeIndex;
          if (rel < 0) {
            gsap.to(card, {
              x: -120,
              y: -12,
              scale: 0.92,
              rotation: -5,
              opacity: 0,
              duration: 0.42,
              ease: "power3.out",
              onStart: () => {
                card.style.pointerEvents = "none";
                card.style.visibility = rel === -1 ? "visible" : "hidden";
              },
              onComplete: () => {
                if (rel < -1) card.style.visibility = "hidden";
              },
            });
          } else if (rel === 0) {
            card.style.zIndex = "30";
            card.style.pointerEvents = "auto";
            card.style.visibility = "visible";
            gsap.to(card, {
              x: 0,
              y: 0,
              scale: 1,
              rotation: 0,
              opacity: 1,
              duration: 0.46,
              ease: "power3.out",
            });
          } else if (rel <= 3) {
            card.style.zIndex = String(30 - rel);
            card.style.pointerEvents = "auto";
            card.style.visibility = "visible";
            gsap.to(card, {
              x: rel * 6,
              y: rel * 13,
              scale: 1 - rel * 0.04,
              rotation: 0,
              opacity: Math.max(0.28, 1 - rel * 0.24),
              duration: 0.46,
              ease: "power3.out",
            });
          } else {
            card.style.zIndex = "1";
            card.style.pointerEvents = "none";
            gsap.to(card, {
              x: 20,
              y: 44,
              scale: 0.84,
              opacity: 0,
              duration: 0.28,
              ease: "power2.out",
              onComplete: () => {
                card.style.visibility = "hidden";
              },
            });
          }
        });
      });
    }, container);

    return () => ctx.revert();
  }, [safeIndex, filtered, viewMode]);

  // Subtle GSAP entrance for table view toggle
  useLayoutEffect(() => {
    const el = tableWrapRef.current;
    if (viewMode !== "table" || !el) return;
    const ctx = gsap.context(() => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.fromTo(el, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.3, ease: "power3.out" });
      });
    }, el);
    return () => ctx.revert();
  }, [viewMode]);

  const onHeaderSort = (prefix: "id" | "cost" | "share" | "q50" | "trust" | "utility") => {
    setSortKey((prev) => {
      if (prefix === "cost") return prev === "cost_desc" ? "cost_asc" : "cost_desc";
      if (prefix === "q50") return prev === "q50_desc" ? "q50_asc" : "q50_desc";
      if (prefix === "id") return "id_asc";
      return `${prefix}_desc` as SortKey;
    });
  };

  return (
    <div
      id="portfolio"
      className="flex min-w-0 flex-col gap-3.5 rounded-2xl border border-slate-400/14 bg-gradient-to-b from-[#0e1524]/95 to-[#0b101b]/95 p-4 shadow-[0_18px_44px_-26px_rgba(0,0,0,0.85)]"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-[10.5px] font-bold uppercase tracking-widest text-cyan-400">
            Optimal Allocation
          </div>
          <h2 className="flex items-center gap-2 text-[16px] font-semibold tracking-tight text-slate-50">
            <span>Backed Creator Portfolio</span>
            <span className="rounded-full border border-slate-400/18 bg-slate-800/70 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-200 tabular-nums">
              {filtered.length === picks.length ? picks.length : `${filtered.length}/${picks.length}`}
            </span>
          </h2>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl border border-slate-400/15 bg-[#090d16] p-0.5" role="tablist" aria-label="Portfolio view mode">
            {(["deck", "table"] as const).map((m) => (
              <button
                key={m}
                type="button"
                role="tab"
                aria-selected={viewMode === m}
                onClick={() => setViewMode(m)}
                className={`cursor-pointer rounded-lg px-3 py-1 text-[12px] font-semibold capitalize transition-colors ${
                  viewMode === m
                    ? "border border-cyan-400/35 bg-cyan-400/15 text-cyan-100"
                    : "border border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                {m}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={!filtered.length}
            onClick={() => exportPicksToCsv(filtered, budgetInr)}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-400/18 bg-[#090d16] px-2.5 py-1.5 text-[11.5px] font-semibold text-slate-200 hover:border-slate-400/35 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5" />
            <span>CSV</span>
          </button>
        </div>
      </div>

      {/* Filters & Sort */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[175px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setDeckIndex(0);
            }}
            placeholder="Filter ID, niche, topic, flag…"
            className="w-full rounded-lg border border-slate-400/15 bg-[#090d16] py-1.5 pl-8 pr-3 text-[12.5px] text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/45 focus:outline-none"
          />
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {(
            [
              { id: "all", label: "All" },
              { id: "rising", label: "Rising" },
              { id: "capped", label: "Pilot Capped" },
              { id: "flagged", label: "Flagged" },
            ] as const
          ).map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => {
                setFilterKey(f.id);
                setDeckIndex(0);
              }}
              className={`cursor-pointer rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                filterKey === f.id
                  ? "border-cyan-400/40 bg-cyan-400/14 text-cyan-200"
                  : "border-slate-400/15 bg-[#090d16]/75 text-slate-400 hover:text-slate-100"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
        <select
          aria-label="Sort portfolio"
          value={sortKey}
          onChange={(e) => {
            setSortKey(e.target.value as SortKey);
            setDeckIndex(0);
          }}
          className="rounded-lg border border-slate-400/15 bg-[#090d16] px-2.5 py-1.5 text-[12px] text-slate-200 focus:border-cyan-400/45 focus:outline-none"
        >
          <option value="cost_desc">Sort: Cost ↓</option>
          <option value="q50_desc">Sort: Q50 Views ↓</option>
          <option value="share_desc">Sort: Share % ↓</option>
          <option value="utility_desc">Sort: Utility ↓</option>
          <option value="trust_desc">Sort: Trust ↓</option>
          <option value="id_asc">Sort: Creator ID</option>
        </select>
      </div>

      {/* Empty state */}
      {!filtered.length ? (
        <div className="flex h-[260px] items-center justify-center rounded-xl border border-dashed border-slate-400/20 bg-[#090d16]/60 text-[13px] text-slate-500">
          {picks.length ? "No backed creators match the active filter." : "Solve MILP to inspect backed creators."}
        </div>
      ) : viewMode === "deck" ? (
        /* GSAP Stacked Creator Card Deck */
        <div className="flex flex-col gap-3">
          <div
            tabIndex={0}
            aria-label="Creator card deck. Use left and right arrow keys to navigate."
            onKeyDown={(e) => {
              if (e.key === "ArrowRight") {
                e.preventDefault();
                setDeckIndex((i) => Math.min(filtered.length - 1, i + 1));
              } else if (e.key === "ArrowLeft") {
                e.preventDefault();
                setDeckIndex((i) => Math.max(0, i - 1));
              }
            }}
            className="relative px-1 pt-2 outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/50 rounded-2xl"
          >
            <div ref={deckStackRef} className="relative min-h-[395px] w-full">
              {filtered.map((p, idx) => {
                const rel = idx - safeIndex;
                const isFront = rel === 0;
                const isNew = newPickIds.has(p.creator_id);
                const flags = parsePipeList(p.audit_flags);
                const topics = parsePipeList(p.top_topics).slice(0, 4);
                const hi80 = pickHigh80(p);
                const bLeft = Math.max(0, (p.pred_views_low80 / maxHigh80) * 100);
                const bWidth = Math.max(2, ((hi80 - p.pred_views_low80) / maxHigh80) * 100);
                const qLeft = Math.max(0, Math.min(99, (p.pred_views_q50 / maxHigh80) * 100));

                return (
                  <article
                    key={p.creator_id}
                    data-deck-card
                    data-deck-idx={idx}
                    data-deck-rel={rel}
                    onClick={(e) => {
                      if ((e.target as HTMLElement).closest("button")) return;
                      if (idx > safeIndex) setDeckIndex(idx);
                    }}
                    onPointerDown={(e) => {
                      if (!isFront || (e.target as HTMLElement).closest("button") || e.button !== 0) return;
                      dragRef.current = { startX: e.clientX, dx: 0, el: e.currentTarget };
                      e.currentTarget.setPointerCapture(e.pointerId);
                    }}
                    onPointerMove={(e) => {
                      if (!isFront || !dragRef.current.el) return;
                      const dx = e.clientX - dragRef.current.startX;
                      dragRef.current.dx = dx;
                      gsap.set(dragRef.current.el, {
                        x: dx,
                        y: -Math.abs(dx) * 0.03,
                        rotation: dx * 0.035,
                      });
                    }}
                    onPointerUp={() => {
                      if (!dragRef.current.el) return;
                      const dx = dragRef.current.dx;
                      const el = dragRef.current.el;
                      dragRef.current = { startX: 0, dx: 0, el: null };
                      if (dx < -72 && safeIndex < filtered.length - 1) {
                        setDeckIndex(safeIndex + 1);
                      } else if (dx > 72 && safeIndex > 0) {
                        setDeckIndex(safeIndex - 1);
                      } else {
                        gsap.to(el, { x: 0, y: 0, rotation: 0, duration: 0.3, ease: "power3.out" });
                      }
                    }}
                    className={`absolute inset-x-0 top-0 flex min-h-[348px] flex-col justify-between gap-3.5 rounded-2xl border bg-gradient-to-br from-[#162136] via-[#0d1424] to-[#090d16] p-5 shadow-[0_26px_60px_-24px_rgba(0,0,0,0.92),inset_0_1px_0_rgba(255,255,255,0.06)] select-none will-change-transform ${
                      isNew
                        ? "border-emerald-400/60"
                        : isFront
                          ? "cursor-grab border-cyan-400/35 active:cursor-grabbing"
                          : "border-slate-400/18"
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-[19px] font-bold tracking-tight text-white">
                            {p.creator_id}
                          </span>
                          <span className="rounded-full border border-cyan-400/35 bg-cyan-400/12 px-2 py-0.5 font-mono text-[10.5px] font-semibold text-cyan-200 tabular-nums">
                            #{idx + 1} of {filtered.length}
                          </span>
                          {isNew ? (
                            <span className="rounded-full border border-emerald-400/45 bg-emerald-400/15 px-2 py-0.5 text-[10.5px] font-semibold text-emerald-200">
                              Added
                            </span>
                          ) : null}
                          {p.pilot_capped ? (
                            <span className="rounded-full border border-amber-400/40 bg-amber-400/12 px-2 py-0.5 text-[10.5px] font-semibold text-amber-200">
                              Pilot Cap 1
                            </span>
                          ) : null}
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[12.5px] text-slate-300">
                          <span>{formatNiche(p.primary_niche)}</span>
                          <span className="text-slate-600">·</span>
                          <span className="capitalize">{p.subscriber_tier}</span>
                          <span className="rounded-md border border-slate-400/15 bg-slate-800/70 px-1.5 py-0.5 text-[10.5px] text-slate-300">
                            {p.price_label}
                          </span>
                        </div>
                      </div>
                      <div className="text-right">
                        <div className="font-mono text-[21px] font-bold tracking-tight text-white tabular-nums">
                          {fmtINRCompact(p.total_cost_inr)}
                        </div>
                        <div className="font-mono text-[11px] text-slate-400 tabular-nums">
                          {p.posts} post{p.posts === 1 ? "" : "s"} × {fmtINRCompact(p.unit_price_inr)} · {fmtPct(p.budget_share_pct, 1)}
                        </div>
                      </div>
                    </div>

                    {/* 3-metric band */}
                    <div className="grid grid-cols-3 gap-2.5">
                      <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/75 p-2.5">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                          Predicted Q50
                        </div>
                        <div className="mt-0.5 font-mono text-[16px] font-bold text-cyan-100 tabular-nums">
                          {fmtViews(p.pred_views_q50)}
                        </div>
                        <div className="font-mono text-[10px] text-slate-400 tabular-nums">
                          {fmtViews(p.pred_views_low80)}–{fmtViews(hi80)}
                        </div>
                      </div>
                      <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/75 p-2.5">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                          Trust Factor
                        </div>
                        <div
                          className={`mt-0.5 font-mono text-[16px] font-bold tabular-nums ${
                            p.trust_factor >= 0.85
                              ? "text-emerald-300"
                              : p.trust_factor >= 0.7
                                ? "text-cyan-200"
                                : "text-amber-200"
                          }`}
                        >
                          {p.trust_factor.toFixed(2)}
                        </div>
                        <div className="text-[10px] text-slate-400">{formatToken(p.audit_status)}</div>
                      </div>
                      <div className="rounded-xl border border-slate-400/12 bg-[#090d16]/75 p-2.5">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                          Utility Score
                        </div>
                        <div className="mt-0.5 font-mono text-[16px] font-bold text-slate-100 tabular-nums">
                          {p.utility_score.toFixed(1)}
                        </div>
                        <div className="font-mono text-[10px] text-slate-400 tabular-nums">
                          Trend {p.trend_multiplier.toFixed(2)}×
                        </div>
                      </div>
                    </div>

                    {/* Inline 80% CQR bar */}
                    <div className="space-y-1">
                      <div className="relative h-2 rounded-full bg-slate-400/15">
                        <div
                          className="absolute inset-y-0 rounded-full bg-gradient-to-r from-cyan-400/45 to-emerald-400/65"
                          style={{ left: `${bLeft.toFixed(1)}%`, width: `${bWidth.toFixed(1)}%` }}
                        />
                        <div
                          className="absolute -inset-y-0.5 w-0.5 rounded bg-white shadow-[0_0_6px_#22d3ee]"
                          style={{ left: `${qLeft.toFixed(1)}%` }}
                        />
                      </div>
                      <div className="flex justify-between font-mono text-[10px] text-slate-400 tabular-nums">
                        <span>L80 {fmtViews(p.pred_views_low80)}</span>
                        <span>80% CQR Band (deck-scaled)</span>
                        <span>H80 {fmtViews(hi80)}</span>
                      </div>
                    </div>

                    {/* Trend / Audit badges */}
                    <div className="flex flex-wrap gap-1.5">
                      <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${trendToneClass(p.trend_stage)}`}>
                        {formatToken(p.trend_stage)} · {p.trend_multiplier.toFixed(2)}×
                      </span>
                      <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${auditToneClass(p.audit_status, flags)}`}>
                        Audit: {formatToken(p.audit_status)}
                      </span>
                      {flags.map((fl) => (
                        <span
                          key={fl}
                          className="rounded-full border border-rose-500/35 bg-rose-500/12 px-2 py-0.5 text-[10.5px] font-medium text-rose-200"
                        >
                          {formatToken(fl)}
                        </span>
                      ))}
                    </div>

                    {p.conflict_resolution ? (
                      <div className="rounded-lg border border-indigo-400/25 bg-indigo-400/8 px-3 py-1.5 text-[11.5px] text-indigo-100">
                        <strong className="font-semibold text-indigo-200">Resolution: </strong>
                        {p.conflict_resolution}
                      </div>
                    ) : null}

                    {/* Footer actions */}
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-400/12 pt-3">
                      <div className="flex flex-wrap gap-1">
                        {topics.map((t) => (
                          <span
                            key={t}
                            className="rounded-md border border-slate-400/12 bg-slate-800/60 px-2 py-0.5 text-[10.5px] text-slate-300"
                          >
                            {formatToken(t)}
                          </span>
                        ))}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => onPushback(`Drop ${p.creator_id}`)}
                          className="cursor-pointer rounded-lg border border-slate-400/15 px-2.5 py-1 text-[11.5px] font-medium text-slate-300 hover:border-rose-400/40 hover:text-rose-200"
                        >
                          Drop
                        </button>
                        <button
                          type="button"
                          onClick={() => onInspect(p.creator_id)}
                          className="cursor-pointer rounded-lg border border-cyan-400/35 bg-cyan-400/12 px-3 py-1 text-[11.5px] font-semibold text-cyan-100 hover:bg-cyan-400/22"
                        >
                          Inspect
                        </button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          </div>

          {/* Deck Controls */}
          <div className="flex items-center justify-between gap-2 pt-1">
            <button
              type="button"
              disabled={safeIndex <= 0}
              onClick={() => setDeckIndex((i) => Math.max(0, i - 1))}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-400/20 bg-[#101726] px-3 py-1.5 text-[12px] font-semibold text-slate-100 hover:border-slate-400/35 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              <span>Prev</span>
            </button>

            <div className="flex flex-wrap items-center justify-center gap-1.5">
              {filtered.map((p, idx) => (
                <button
                  key={p.creator_id}
                  type="button"
                  aria-label={`Jump to ${p.creator_id}`}
                  title={`${p.creator_id} · ${fmtINRCompact(p.total_cost_inr)}`}
                  onClick={() => setDeckIndex(idx)}
                  className={`h-2 cursor-pointer rounded-full transition-all ${
                    idx === safeIndex ? "w-6 bg-cyan-400" : "w-2 bg-slate-500/40 hover:bg-slate-400/70"
                  }`}
                />
              ))}
              <span className="ml-2 font-mono text-[11.5px] text-slate-400 tabular-nums">
                {safeIndex + 1} / {filtered.length}
              </span>
            </div>

            <button
              type="button"
              disabled={safeIndex >= filtered.length - 1}
              onClick={() => setDeckIndex((i) => Math.min(filtered.length - 1, i + 1))}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-400/20 bg-[#101726] px-3 py-1.5 text-[12px] font-semibold text-slate-100 hover:border-slate-400/35 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <span>Next</span>
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      ) : (
        /* Filterable, Sortable Quant Ledger Table */
        <div ref={tableWrapRef} className="overflow-x-auto rounded-xl border border-slate-400/12 bg-[#090d16]">
          <table className="w-full border-collapse text-[11.5px]">
            <thead>
              <tr className="border-b border-slate-400/15 bg-[#0e1627] text-left text-[10px] font-bold uppercase tracking-wider text-slate-400">
                <th className="cursor-pointer px-2.5 py-2.5 hover:text-white" onClick={() => onHeaderSort("id")}>Creator</th>
                <th className="px-2 py-2.5">Niche / Tier</th>
                <th className="px-2 py-2.5 text-right">Posts</th>
                <th className="cursor-pointer px-2 py-2.5 text-right hover:text-white" onClick={() => onHeaderSort("cost")}>Cost</th>
                <th className="cursor-pointer px-2 py-2.5 text-right hover:text-white" onClick={() => onHeaderSort("share")}>Share</th>
                <th className="cursor-pointer px-2 py-2.5 text-right hover:text-white" onClick={() => onHeaderSort("q50")}>Q50</th>
                <th className="px-2 py-2.5">80% CQR Band</th>
                <th className="px-2 py-2.5">Trend</th>
                <th className="cursor-pointer px-2 py-2.5 text-right hover:text-white" onClick={() => onHeaderSort("trust")}>Trust</th>
                <th className="px-2 py-2.5">Audit</th>
                <th className="cursor-pointer px-2.5 py-2.5 text-right hover:text-white" onClick={() => onHeaderSort("utility")}>Util</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((p) => {
                const hi80 = pickHigh80(p);
                const flags = parsePipeList(p.audit_flags);
                const bLeft = Math.max(0, (p.pred_views_low80 / maxHigh80) * 100);
                const bWidth = Math.max(3, ((hi80 - p.pred_views_low80) / maxHigh80) * 100);
                const qLeft = Math.max(0, Math.min(98, (p.pred_views_q50 / maxHigh80) * 100));
                const isNew = newPickIds.has(p.creator_id);
                return (
                  <tr
                    key={p.creator_id}
                    onClick={() => onInspect(p.creator_id)}
                    className={`cursor-pointer border-b border-slate-400/8 transition-colors last:border-0 hover:bg-cyan-400/6 ${
                      isNew ? "bg-emerald-500/8" : ""
                    }`}
                  >
                    <td className="whitespace-nowrap px-2.5 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono font-bold text-white">{p.creator_id}</span>
                        {p.pilot_capped ? (
                          <span className="rounded bg-amber-400/15 px-1 py-0.5 text-[9px] font-bold text-amber-200">
                            P1
                          </span>
                        ) : null}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2 py-2.5">
                      <div className="text-slate-100">{formatNiche(p.primary_niche)}</div>
                      <div className="text-[10px] capitalize text-slate-500">{p.subscriber_tier}</div>
                    </td>
                    <td className="whitespace-nowrap px-2 py-2.5 text-right font-mono text-slate-200 tabular-nums">
                      {p.posts}
                    </td>
                    <td className="whitespace-nowrap px-2 py-2.5 text-right font-mono font-semibold text-white tabular-nums">
                      {fmtINRCompact(p.total_cost_inr)}
                    </td>
                    <td className="whitespace-nowrap px-2 py-2.5 text-right font-mono text-slate-300 tabular-nums">
                      {fmtPct(p.budget_share_pct, 1)}
                    </td>
                    <td className="whitespace-nowrap px-2 py-2.5 text-right font-mono font-semibold text-cyan-200 tabular-nums">
                      {fmtViews(p.pred_views_q50)}
                    </td>
                    <td className="px-2 py-2.5">
                      <div className="min-w-[92px]">
                        <div className="relative h-1.5 rounded-full bg-slate-400/15">
                          <div
                            className="absolute inset-y-0 rounded-full bg-gradient-to-r from-cyan-400/45 to-emerald-400/65"
                            style={{ left: `${bLeft.toFixed(1)}%`, width: `${bWidth.toFixed(1)}%` }}
                          />
                          <div
                            className="absolute -inset-y-0.5 w-0.5 rounded bg-white"
                            style={{ left: `${qLeft.toFixed(1)}%` }}
                          />
                        </div>
                        <div className="mt-0.5 font-mono text-[9.5px] text-slate-500 tabular-nums">
                          {fmtViews(p.pred_views_low80)}–{fmtViews(hi80)}
                        </div>
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2 py-2.5">
                      <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${trendToneClass(p.trend_stage)}`}>
                        {formatToken(p.trend_stage)}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-2 py-2.5 text-right font-mono text-slate-200 tabular-nums">
                      {p.trust_factor.toFixed(2)}
                    </td>
                    <td className="whitespace-nowrap px-2 py-2.5">
                      <span
                        title={flags.map(formatToken).join(", ")}
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${auditToneClass(p.audit_status, flags)}`}
                      >
                        {flags.length ? `Flag (${flags.length})` : formatToken(p.audit_status)}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2.5 text-right font-mono text-slate-200 tabular-nums">
                      {p.utility_score.toFixed(1)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Top Unpicked Candidates Strip */}
      {topUnpickedIds.length ? (
        <div className="flex flex-wrap items-center gap-2 border-t border-slate-400/12 pt-2.5">
          <span className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-500">
            Top unpicked:
          </span>
          {topUnpickedIds.map((id) => (
            <button
              key={id}
              type="button"
              onClick={() => onPushback(`Why not ${id}?`)}
              className="cursor-pointer rounded-full border border-dashed border-slate-400/30 bg-[#090d16]/70 px-2.5 py-0.5 font-mono text-[11px] text-slate-200 transition-colors hover:border-solid hover:border-cyan-400/50 hover:bg-cyan-400/10 hover:text-cyan-200"
            >
              Why not {id}?
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
