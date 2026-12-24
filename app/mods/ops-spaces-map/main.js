import { View, div, svg, image } from "gpui-kit";
import { v_flex, h_flex, ScrollHandle } from "gpui-base";
import {
  spaces,
  agents,
  panes,
  terminals,
  exec,
  run,
  theme,
  home,
  props,
  openOverlay,
  closeOverlay,
  checking,
  window,
  shared,
  setShared,
  layouts,
} from "herdr";

const STATUS_RANK = { blocked: 0, error: 0, working: 1, done: 2, idle: 3, unknown: 4 };

const cleanTitle = (s) =>
  String(s ?? "")
    .replace(/^[^\p{L}\p{N}\p{Ps}\p{Pi}]+/u, "")
    .replace(/^\[ [!.] \] /, "")
    .trim();

function statusColor(t, status) {
  if (status === "blocked" || status === "error") return t.blocked ?? t.ansi1 ?? t.accent;
  if (status === "working") return t.working ?? t.accent;
  if (status === "done") return t.done ?? t.ansi2 ?? t.accent;
  if (status === "idle") return t.idle ?? t.dim ?? t.muted;
  return t.border ?? t.dim;
}

function statusLabel(status) {
  if (status === "blocked") return "Needs you";
  if (status === "working") return "Working";
  if (status === "done") return "Done";
  if (status === "idle") return "Idle";
  if (status === "error") return "Error";
  return "Shell";
}

function prColor(t, pr) {
  if (!pr) return t.muted;
  if (pr.status === "Conflict" || pr.status === "CI failed") return t.blocked ?? t.ansi1 ?? t.accent;
  if (pr.status === "Review threads" || pr.status === "Changes requested") return t.working ?? t.accent;
  if (pr.status === "Ready to ship" || pr.status === "Approved") return t.done ?? t.ansi2 ?? t.accent;
  if (pr.status === "Verifying") return t.working ?? t.accent;
  return t.muted;
}

function formatDuration(sinceMs) {
  if (!sinceMs || typeof sinceMs !== "number") return "";
  const secs = Math.max(0, Math.floor((Date.now() - sinceMs) / 1000));
  if (secs < 60) return `${secs}s`;
  const mins = Math.floor(secs / 60);
  if (mins < 60) return `${mins}m`;
  return `${Math.floor(mins / 60)}h${String(mins % 60).padStart(2, "0")}`;
}

function formatCache(secs) {
  if (!secs || secs <= 0) return "";
  if (secs >= 60) return `${Math.floor(secs / 60)}m${String(secs % 60).padStart(2, "0")}s`;
  return `${secs}s`;
}

function normPath(p) {
  return String(p || "").replace(/\/+$/, "");
}

function matchTree(folder, candidates, treeIndex) {
  const paths = [folder, ...candidates].map(normPath).filter(Boolean);
  for (const p of paths) {
    if (treeIndex.has(p)) return treeIndex.get(p);
  }
  for (const p of paths) {
    let best = null;
    for (const [tp, entry] of treeIndex.entries()) {
      if (tp && p.startsWith(tp + "/") && (!best || tp.length > best.path.length)) {
        best = entry;
      }
    }
    if (best) return best;
  }
  return null;
}

function worstStatus(statuses) {
  let best = null;
  let bestRank = 99;
  for (const st of statuses) {
    if (!st) continue;
    const rank = STATUS_RANK[st] ?? 5;
    if (rank < bestRank) {
      best = st;
      bestRank = rank;
    }
  }
  return best;
}

function tintAlpha(hex, alphaHex) {
  if (typeof hex === "string" && /^#[0-9a-fA-F]{6}$/.test(hex)) return `${hex}${alphaHex}`;
  return hex;
}

export default class OpsSpacesMap extends View {
  init(_props, cx) {
    this.ops = null;
    this.error = "";
    this.viewMode = String(shared("ops-spaces-map.view") || "repo");
    this.filter = String(shared("ops-spaces-map.filter") || "all");
    this.scroll = ScrollHandle.new();
    this.handle = cx.focus_handle();

    if (!props()?.fullscreen_layout) {
      const cur = shared("layout");
      if (typeof cur === "string" && cur && cur !== "ops-board") {
        setShared("ops-spaces-map.prev_layout", cur);
      }
    }

    if (!checking()) {
      this.refresh(cx);
      cx.timer.every(5000, (cx) => {
        if (window()?.visible === false) return;
        this.refresh(cx);
      });
    }
  }

  refresh(cx) {
    cx.spawn(async (cx) => {
      try {
        const script = `${home()}/.config/herdr/scripts/ops_briefing.py`;
        const res = await exec("python3", ["-B", script, "--spaces-json"], { timeout: 5000 });
        if (res.stdout && res.stdout.trim()) {
          this.ops = JSON.parse(res.stdout);
          this.error = "";
        }
      } catch (err) {
        this.error = String(err?.message || err);
      }
      cx.notify();
    });
  }

  dismiss() {
    const overlayId = props()?.overlay;
    if (overlayId) {
      closeOverlay(overlayId);
      return;
    }
    if (props()?.fullscreen_layout) {
      const prev = shared("ops-spaces-map.prev_layout");
      const all = layouts();
      const target =
        typeof prev === "string" && prev !== "ops-board" && all.includes(prev)
          ? prev
          : all.find((n) => n !== "ops-board") || "main";
      run("layout.switch", { name: target });
    }
  }

  focusSpace(spaceId) {
    run("space.select", { id: spaceId });
    this.dismiss();
  }

  focusTab(spaceId, tabId) {
    run("space.select", { id: spaceId });
    run("tab.select", { id: tabId });
    this.dismiss();
  }

  focusAgent(paneId, terminalAddr) {
    if (paneId) run("pane.focus", { pane: paneId });
    else if (terminalAddr) run("pane.focus", { terminal: terminalAddr });
    this.dismiss();
  }

  openWorktree(folder, name) {
    if (!folder) return;
    run("space.new", { folder, name });
    this.dismiss();
  }

  setView(mode) {
    this.viewMode = mode;
    setShared("ops-spaces-map.view", mode);
  }

  setFilter(flt) {
    this.filter = flt;
    setShared("ops-spaces-map.filter", flt);
  }

  buildModel() {
    const liveSpaces = spaces();
    const liveAgents = agents();
    const livePanes = panes();
    const liveTerms = terminals();
    const ops = this.ops;

    const termByAddr = new Map();
    for (const term of liveTerms) {
      if (term?.address) termByAddr.set(term.address, term);
    }

    const panesByTab = new Map();
    const panesBySpace = new Map();
    const spaceByTab = new Map();
    for (const sp of liveSpaces) {
      for (const tb of sp.tabs ?? []) spaceByTab.set(tb.id, sp.id);
    }
    for (const p of livePanes) {
      if (!panesByTab.has(p.tab)) panesByTab.set(p.tab, []);
      panesByTab.get(p.tab).push(p);
      const spId = spaceByTab.get(p.tab);
      if (spId) {
        if (!panesBySpace.has(spId)) panesBySpace.set(spId, []);
        panesBySpace.get(spId).push(p);
      }
    }

    const agentsBySpace = new Map();
    for (const a of liveAgents) {
      if (!agentsBySpace.has(a.space)) agentsBySpace.set(a.space, []);
      agentsBySpace.get(a.space).push(a);
    }

    const opsRepos = ops?.repos ?? [];
    const treeIndex = new Map();
    const repoMap = new Map();
    const opsPaneById = new Map();
    for (const [k, list] of Object.entries(ops?.panes_by_path ?? {})) {
      for (const item of list) {
        if (item?.pane) opsPaneById.set(item.pane, item);
        if (item?.identity) opsPaneById.set(item.identity, item);
      }
    }

    for (const r of opsRepos) {
      repoMap.set(r.key, {
        ...r,
        spaceCards: [],
        unattachedTrees: [],
      });
      for (const tr of r.trees ?? []) {
        treeIndex.set(normPath(tr.path), { repoKey: r.key, tree: tr, path: normPath(tr.path) });
      }
    }

    const otherSpaces = [];
    const matchedTreePaths = new Set();

    const totals = {
      repos: 0,
      spaces: liveSpaces.length,
      blocked: 0,
      working: 0,
      done: 0,
      idle: 0,
      collisions: (ops?.collisions ?? []).length,
      ciFailing: 0,
      readyToShip: 0,
      openPrs: 0,
    };

    for (const r of opsRepos) {
      for (const pr of r.prs ?? []) {
        totals.openPrs += 1;
        if (pr.status === "CI failed" || pr.status === "Conflict") totals.ciFailing += 1;
        if (pr.status === "Ready to ship") totals.readyToShip += 1;
      }
    }

    for (const sp of liveSpaces) {
      const spPanes = panesBySpace.get(sp.id) ?? [];
      const cwds = spPanes.map((p) => p.cwd).filter(Boolean);
      const match = matchTree(sp.folder, cwds, treeIndex);
      const spAgents = agentsBySpace.get(sp.id) ?? [];
      const opsMetaList = match ? ops?.panes_by_path?.[match.path] ?? [] : [];

      const lanes = spAgents.map((a) => {
        const op =
          opsPaneById.get(a.address) ||
          opsPaneById.get(a.pane) ||
          opsMetaList.find((m) => m.name === a.pane_name || m.kind === a.program?.key) ||
          null;
        const term = termByAddr.get(a.address);
        const rawTitle = op?.task || cleanTitle(a.title) || a.pane_name || a.tab_name || a.program?.name || "Agent";
        const st = a.status || op?.state || "idle";
        if (st === "blocked" || st === "error") totals.blocked += 1;
        else if (st === "working") totals.working += 1;
        else if (st === "done") totals.done += 1;
        else totals.idle += 1;
        return {
          key: a.pane || a.address,
          pane: a.pane,
          address: a.address,
          spaceId: sp.id,
          spaceName: sp.name,
          repoKey: match?.repoKey || "",
          repoAlias: match ? repoMap.get(match.repoKey)?.alias || match.repoKey : "Other",
          branch: sp.branch || match?.tree?.branch || "",
          status: st,
          program: a.program,
          title: rawTitle,
          phase: op?.phase || statusLabel(st),
          elapsed: op?.duration || formatDuration(a.since),
          ctxPct: typeof op?.ctx_pct === "number" ? Math.round(op.ctx_pct) : null,
          highContext: Boolean(op?.high_context),
          cacheRemaining: op?.cache_remaining ?? null,
          cacheExpiring: Boolean(op?.cache_expiring),
          ports: op?.ports ?? [],
          tabName: a.tab_name,
          machine: sp.machine || term?.machine || null,
          focused: Boolean(a.focused),
        };
      });

      lanes.sort((x, y) => (STATUS_RANK[x.status] ?? 5) - (STATUS_RANK[y.status] ?? 5));

      const tree = match?.tree || null;
      if (match) matchedTreePaths.add(match.path);

      const repoBucket = match ? repoMap.get(match.repoKey) : null;
      const linkedPrs =
        repoBucket && tree?.prs?.length
          ? (repoBucket.prs ?? []).filter((p) => tree.prs.includes(p.number))
          : [];

      const card = {
        space: sp,
        tree,
        repoKey: match?.repoKey || "",
        repoAlias: repoBucket?.alias || "",
        branch: sp.branch || tree?.branch || (tree?.sha ? tree.sha.slice(0, 7) : ""),
        dirty: typeof tree?.dirty === "number" ? tree.dirty : null,
        collisions: tree?.collisions ?? [],
        linkedPrs,
        linkedIssues: tree?.issues ?? [],
        task: tree?.task || "",
        status: worstStatus([sp.status, ...lanes.map((l) => l.status)]),
        lanes,
        tabs: (sp.tabs ?? []).map((tb) => ({
          id: tb.id,
          name: tb.name,
          active: tb.active,
          status: tb.status,
          panes: tb.panes,
        })),
      };

      if (repoBucket) repoBucket.spaceCards.push(card);
      else otherSpaces.push(card);
    }

    for (const r of repoMap.values()) {
      for (const tr of r.trees ?? []) {
        if (!matchedTreePaths.has(normPath(tr.path))) {
          r.unattachedTrees.push(tr);
        }
      }
      r.spaceCards.sort((a, b) => {
        const ra = a.status ? STATUS_RANK[a.status] ?? 5 : 9;
        const rb = b.status ? STATUS_RANK[b.status] ?? 5 : 9;
        if (ra !== rb) return ra - rb;
        if (a.space.active !== b.space.active) return a.space.active ? -1 : 1;
        return a.space.name.localeCompare(b.space.name);
      });
    }

    const repos = Array.from(repoMap.values()).filter(
      (r) => r.spaceCards.length > 0 || r.unattachedTrees.length > 0 || r.prs.length > 0 || r.ready_issues.length > 0
    );
    if (otherSpaces.length > 0) {
      repos.push({
        key: "__other__",
        alias: "Other Spaces",
        local_path: "",
        stale: false,
        prs: [],
        ready_issues: [],
        recent_merged: [],
        trees: [],
        spaceCards: otherSpaces,
        unattachedTrees: [],
      });
    }
    totals.repos = repos.filter((r) => r.key !== "__other__").length;

    return { repos, totals, collisions: ops?.collisions ?? [], ops };
  }

  matchesFilter(card) {
    if (this.filter === "all") return true;
    if (this.filter === "blocked") return card.status === "blocked" || card.status === "error";
    if (this.filter === "working") return card.status === "working" || card.lanes.some((l) => l.status === "working");
    if (this.filter === "dirty") return (card.dirty ?? 0) > 0 || card.linkedPrs.length > 0;
    if (this.filter === "collisions") return card.collisions.length > 0;
    return true;
  }

  pill(t, id, text, color, bg = null) {
    return div()
      .id(id)
      .flex_none()
      .px(7)
      .py(2)
      .rounded(999)
      .bg(bg ?? tintAlpha(color, "1f"))
      .text_size(11)
      .text_color(color)
      .child(text);
  }

  button(t, id, label, onClick, active = false) {
    return div()
      .id(id)
      .flex_none()
      .px(9)
      .py(4)
      .rounded(6)
      .border_1()
      .border_color(active ? t.accent : t.border)
      .bg(active ? tintAlpha(t.accent, "24") : t.raised)
      .text_size(11.5)
      .font_medium()
      .text_color(active ? t.accent : t.foreground)
      .hover((s) => s.bg(t.hover))
      .on_click(onClick)
      .child(label);
  }

  renderHeader(t, model) {
    const { totals, ops } = model;
    const totalAgents = totals.blocked + totals.working + totals.done + totals.idle;
    const isOverlay = Boolean(props()?.overlay);
    const isLayout = Boolean(props()?.fullscreen_layout);

    return v_flex()
      .flex_none()
      .gap(10)
      .pb(10)
      .border_b_1()
      .border_color(t.border)
      .child(
        h_flex()
          .justify_between()
          .items_center()
          .gap(12)
          .flex_wrap()
          .child(
            h_flex()
              .items_center()
              .gap(10)
              .flex_wrap()
              .child(div().text_size(15).font_semibold().text_color(t.foreground).child("REPO SPACES · WORK MAP"))
              .child(this.pill(t, "kpi-repos", `${totals.repos} repos`, t.foreground, t.raised))
              .child(this.pill(t, "kpi-spaces", `${totals.spaces} spaces`, t.muted, t.raised))
              .when(totals.blocked > 0, (el) => el.child(this.pill(t, "kpi-blk", `${totals.blocked} blocked`, statusColor(t, "blocked"))))
              .when(totals.working > 0, (el) => el.child(this.pill(t, "kpi-wrk", `${totals.working} working`, statusColor(t, "working"))))
              .when(totals.done > 0, (el) => el.child(this.pill(t, "kpi-dn", `${totals.done} done`, statusColor(t, "done"))))
              .when(totals.idle > 0, (el) => el.child(this.pill(t, "kpi-idl", `${totals.idle} idle`, t.muted, t.raised)))
              .when(totals.collisions > 0, (el) => el.child(this.pill(t, "kpi-col", `${totals.collisions} collision(s)`, statusColor(t, "blocked"))))
              .when(totals.ciFailing > 0, (el) => el.child(this.pill(t, "kpi-ci", `${totals.ciFailing} CI fail`, statusColor(t, "blocked"))))
              .when(totals.readyToShip > 0, (el) => el.child(this.pill(t, "kpi-rts", `${totals.readyToShip} ready`, statusColor(t, "done"))))
              .when(Boolean(ops?.keep_awake_active), (el) => el.child(this.pill(t, "kpi-awake", "awake", t.accent)))
          )
          .child(
            h_flex()
              .items_center()
              .gap(6)
              .child(
                this.button(t, "btn-refresh", "Refresh", (_e, cx) => this.refresh(cx))
              )
              .child(
                this.button(
                  t,
                  "btn-briefing",
                  ops?.briefing?.should_banner ? "Briefing *" : "Briefing",
                  () => openOverlay({ mod: "ops-briefing", kind: "dialog", width: 0.72, height: 0.72 })
                )
              )
              .when(isOverlay || isLayout, (el) =>
                el.child(
                  this.button(t, "btn-close", isOverlay ? "Close" : "Workspace", () => this.dismiss(), true)
                )
              )
          )
      )
      .child(
        // Proportional status distribution bar
        h_flex()
          .w_full()
          .h(6)
          .rounded(999)
          .overflow_hidden()
          .bg(t.raised)
          .gap(totalAgents > 0 ? 2 : 0)
          .when(totalAgents > 0, (el) =>
            el
              .when(totals.blocked > 0, (b) => b.child(div().h_full().flex_grow(totals.blocked).bg(statusColor(t, "blocked"))))
              .when(totals.working > 0, (b) => b.child(div().h_full().flex_grow(totals.working).bg(statusColor(t, "working"))))
              .when(totals.done > 0, (b) => b.child(div().h_full().flex_grow(totals.done).bg(statusColor(t, "done"))))
              .when(totals.idle > 0, (b) => b.child(div().h_full().flex_grow(totals.idle).bg(statusColor(t, "idle"))))
          )
      )
      .child(
        h_flex()
          .justify_between()
          .items_center()
          .gap(8)
          .flex_wrap()
          .child(
            h_flex()
              .gap(6)
              .child(this.button(t, "mode-repo", "By Repo", () => this.setView("repo"), this.viewMode === "repo"))
              .child(this.button(t, "mode-status", "By Status", () => this.setView("status"), this.viewMode === "status"))
              .child(this.button(t, "mode-radar", "PRs & Radar", () => this.setView("radar"), this.viewMode === "radar"))
          )
          .when(this.viewMode !== "radar", (el) =>
            el.child(
              h_flex()
                .gap(5)
                .flex_wrap()
                .child(this.button(t, "flt-all", "All", () => this.setFilter("all"), this.filter === "all"))
                .child(this.button(t, "flt-blk", "Needs You", () => this.setFilter("blocked"), this.filter === "blocked"))
                .child(this.button(t, "flt-wrk", "Working", () => this.setFilter("working"), this.filter === "working"))
                .child(this.button(t, "flt-drt", "Dirty / PRs", () => this.setFilter("dirty"), this.filter === "dirty"))
                .child(this.button(t, "flt-col", "Collisions", () => this.setFilter("collisions"), this.filter === "collisions"))
            )
          )
      );
  }

  renderLaneRow(t, lane, idx) {
    const color = statusColor(t, lane.status);
    const prog = lane.program;
    return h_flex()
      .id(`lane-${lane.key}-${idx}`)
      .w_full()
      .items_center()
      .gap(8)
      .px(8)
      .py(5)
      .rounded(6)
      .bg(lane.focused ? tintAlpha(t.accent, "18") : t.surface)
      .border_1()
      .border_color(lane.focused ? tintAlpha(t.accent, "66") : t.border)
      .hover((s) => s.bg(t.hover))
      .on_click(() => this.focusAgent(lane.pane, lane.address))
      .child(div().size(8).flex_none().rounded(999).bg(color))
      .when(Boolean(prog?.icon), (el) =>
        el.child(
          prog.tint
            ? svg(prog.icon).size(13).flex_none().text_color(t.foreground)
            : image(prog.icon).size(13).flex_none()
        )
      )
      .child(
        v_flex()
          .flex_1()
          .min_w(0)
          .gap(1)
          .child(
            div()
              .text_size(12)
              .font_medium()
              .text_color(t.foreground)
              .truncate()
              .child(lane.title)
          )
          .child(
            h_flex()
              .gap(6)
              .items_center()
              .child(div().text_size(10.5).text_color(color).child(lane.phase))
              .when(Boolean(lane.elapsed), (el) => el.child(div().text_size(10.5).text_color(t.dim).child(lane.elapsed)))
              .when(Boolean(prog?.name), (el) => el.child(div().text_size(10.5).text_color(t.muted).child(prog.name)))
          )
      )
      .when(lane.cacheRemaining !== null && lane.cacheRemaining > 0, (el) =>
        el.child(
          this.pill(
            t,
            `cache-${lane.key}`,
            `cache ${formatCache(lane.cacheRemaining)}`,
            lane.cacheExpiring ? statusColor(t, "working") : t.muted
          )
        )
      )
      .when(lane.ctxPct !== null, (el) =>
        el.child(
          v_flex()
            .flex_none()
            .w(54)
            .gap(2)
            .items_end()
            .child(
              div()
                .text_size(10)
                .text_color(lane.highContext ? statusColor(t, "blocked") : t.muted)
                .child(`ctx ${lane.ctxPct}%`)
            )
            .child(
              h_flex()
                .w(54)
                .h(4)
                .rounded(999)
                .overflow_hidden()
                .bg(t.raised)
                .child(
                  div()
                    .h_full()
                    .w(`${Math.max(4, Math.min(100, lane.ctxPct))}%`)
                    .bg(lane.highContext ? statusColor(t, "blocked") : lane.ctxPct >= 60 ? statusColor(t, "working") : statusColor(t, "done"))
                )
            )
        )
      );
  }

  renderSpaceCard(t, card) {
    const accent = statusColor(t, card.status);
    const sp = card.space;
    return v_flex()
      .id(`spcard-${sp.id}`)
      .flex_1()
      .min_w(300)
      .bg(t.raised)
      .rounded(8)
      .border_1()
      .border_color(sp.active ? t.accent : t.border)
      .border_l_4()
      .border_color(accent)
      .p(10)
      .gap(8)
      .child(
        // Space header (click to jump)
        h_flex()
          .id(`sphdr-${sp.id}`)
          .justify_between()
          .items_center()
          .gap(8)
          .rounded(6)
          .px(4)
          .py(2)
          .hover((s) => s.bg(t.hover))
          .on_click(() => this.focusSpace(sp.id))
          .child(
            h_flex()
              .items_center()
              .gap(6)
              .min_w(0)
              .child(div().text_size(13).font_semibold().text_color(t.foreground).truncate().child(sp.name))
              .when(sp.active, (el) => el.child(this.pill(t, `act-${sp.id}`, "ACTIVE", t.accent)))
              .when(Boolean(sp.machine), (el) => el.child(this.pill(t, `mac-${sp.id}`, sp.machine, t.muted, t.surface)))
          )
          .child(
            h_flex()
              .items_center()
              .gap(5)
              .flex_none()
              .when(Boolean(card.branch), (el) => el.child(this.pill(t, `br-${sp.id}`, card.branch, t.muted, t.surface)))
              .when(card.dirty !== null, (el) =>
                el.child(
                  this.pill(
                    t,
                    `drt-${sp.id}`,
                    card.dirty > 0 ? `${card.dirty} dirty` : "clean",
                    card.dirty > 0 ? statusColor(t, "working") : statusColor(t, "done")
                  )
                )
              )
              .when(card.collisions.length > 0, (el) =>
                el.child(this.pill(t, `col-${sp.id}`, `overlap (${card.collisions.reduce((s, c) => s + (c.count || 0), 0)})`, statusColor(t, "blocked")))
              )
          )
      )
      .when(card.linkedPrs.length > 0 || card.linkedIssues.length > 0 || Boolean(card.task), (el) =>
        el.child(
          h_flex()
            .gap(6)
            .flex_wrap()
            .items_center()
            .children(card.linkedIssues.map((n) => this.pill(t, `iss-${sp.id}-${n}`, `#${n}`, t.muted, t.surface)))
            .children(
              card.linkedPrs.map((pr) =>
                this.pill(t, `pr-${sp.id}-${pr.number}`, `#${pr.number} ${pr.status}`, prColor(t, pr))
              )
            )
            .when(Boolean(card.task), (taskEl) =>
              taskEl.child(div().text_size(11).text_color(t.muted).truncate().child(card.task))
            )
        )
      )
      .when(card.lanes.length > 0, (el) =>
        el.child(v_flex().gap(5).children(card.lanes.map((lane, idx) => this.renderLaneRow(t, lane, idx))))
      )
      .when(card.lanes.length === 0, (el) =>
        el.child(
          h_flex()
            .gap(5)
            .flex_wrap()
            .children(
              card.tabs.map((tb) =>
                div()
                  .id(`tab-${sp.id}-${tb.id}`)
                  .px(7)
                  .py(3)
                  .rounded(5)
                  .bg(t.surface)
                  .border_1()
                  .border_color(tb.active ? t.accent : t.border)
                  .text_size(11)
                  .text_color(tb.active ? t.foreground : t.muted)
                  .hover((s) => s.bg(t.hover))
                  .on_click(() => this.focusTab(sp.id, tb.id))
                  .child(tb.name || "Terminal")
              )
            )
        )
      );
  }

  renderRepoView(t, model) {
    const sections = [];
    for (const repo of model.repos) {
      const visibleCards = repo.spaceCards.filter((c) => this.matchesFilter(c));
      const showUnattached = this.filter === "all" || this.filter === "dirty";
      const unattached = showUnattached
        ? repo.unattachedTrees.filter((tr) => this.filter !== "dirty" || (tr.dirty ?? 0) > 0 || (tr.prs?.length ?? 0) > 0)
        : [];
      if (visibleCards.length === 0 && unattached.length === 0 && this.filter !== "all") continue;

      const failing = (repo.prs ?? []).filter((p) => p.status === "CI failed" || p.status === "Conflict").length;
      const ready = (repo.prs ?? []).filter((p) => p.status === "Ready to ship").length;
      const repoCols = model.collisions.filter((c) => c.repo === repo.key).length;

      sections.push(
        v_flex()
          .id(`repo-${repo.key}`)
          .w_full()
          .bg(t.surface)
          .rounded(10)
          .border_1()
          .border_color(repoCols > 0 ? tintAlpha(statusColor(t, "blocked"), "66") : t.border)
          .p(12)
          .gap(10)
          .child(
            h_flex()
              .justify_between()
              .items_center()
              .gap(8)
              .flex_wrap()
              .child(
                h_flex()
                  .items_center()
                  .gap(8)
                  .flex_wrap()
                  .child(div().text_size(14).font_semibold().text_color(t.foreground).child(repo.alias))
                  .when(repo.key !== "__other__", (el) =>
                    el.child(div().text_size(11.5).text_color(t.dim).child(repo.key))
                  )
                  .child(this.pill(t, `rc-${repo.key}`, `${repo.spaceCards.length} space(s)`, t.muted, t.raised))
                  .when(repo.prs.length > 0, (el) =>
                    el.child(this.pill(t, `rpr-${repo.key}`, `${repo.prs.length} PRs`, t.foreground, t.raised))
                  )
                  .when(failing > 0, (el) =>
                    el.child(this.pill(t, `rfail-${repo.key}`, `${failing} failing`, statusColor(t, "blocked")))
                  )
                  .when(ready > 0, (el) =>
                    el.child(this.pill(t, `rrdy-${repo.key}`, `${ready} ready to ship`, statusColor(t, "done")))
                  )
                  .when(repo.ready_issues.length > 0, (el) =>
                    el.child(this.pill(t, `riss-${repo.key}`, `${repo.ready_issues.length} ready issues`, t.accent))
                  )
                  .when(repoCols > 0, (el) =>
                    el.child(this.pill(t, `rcol-${repo.key}`, `${repoCols} collision(s)`, statusColor(t, "blocked")))
                  )
                  .when(repo.stale && repo.key !== "__other__", (el) =>
                    el.child(this.pill(t, `rstale-${repo.key}`, "stale", t.dim, t.raised))
                  )
              )
              .when(repo.key !== "__other__", (el) =>
                el.child(
                  h_flex()
                    .gap(6)
                    .child(
                      this.button(t, `newiss-${repo.key}`, "+ Issue", () =>
                        openOverlay({
                          mod: "ops-issue-create",
                          kind: "dialog",
                          width: 640,
                          height: 600,
                          props: { repo: repo.key },
                        })
                      )
                    )
                    .when(Boolean(repo.local_path), (b) =>
                      b.child(
                        this.button(t, `newsp-${repo.key}`, "+ Space", () => this.openWorktree(repo.local_path, repo.alias))
                      )
                    )
                )
              )
          )
          .when(visibleCards.length > 0, (el) =>
            el.child(h_flex().gap(10).flex_wrap().items_start().children(visibleCards.map((c) => this.renderSpaceCard(t, c))))
          )
          .when(visibleCards.length === 0 && repo.key !== "__other__", (el) =>
            el.child(div().text_size(11.5).text_color(t.dim).child("No open spaces for this repo."))
          )
          .when(unattached.length > 0, (el) =>
            el.child(
              v_flex()
                .gap(6)
                .pt(6)
                .border_t_1()
                .border_color(t.border)
                .child(div().text_size(11).font_medium().text_color(t.dim).child("Unattached Worktrees on Disk"))
                .child(
                  h_flex()
                    .gap(6)
                    .flex_wrap()
                    .children(
                      unattached.map((tr) =>
                        h_flex()
                          .id(`wt-${tr.path}`)
                          .items_center()
                          .gap(6)
                          .px(8)
                          .py(4)
                          .rounded(6)
                          .bg(t.raised)
                          .border_1()
                          .border_color(t.border)
                          .hover((s) => s.bg(t.hover))
                          .on_click(() => this.openWorktree(tr.path, tr.name))
                          .child(div().text_size(11.5).font_medium().text_color(t.foreground).child(tr.name))
                          .when(Boolean(tr.branch), (b) => b.child(div().text_size(10.5).text_color(t.muted).child(tr.branch)))
                          .when(typeof tr.dirty === "number" && tr.dirty > 0, (b) =>
                            b.child(div().text_size(10.5).text_color(statusColor(t, "working")).child(`${tr.dirty}d`))
                          )
                          .child(div().text_size(10.5).text_color(t.accent).child("Open"))
                      )
                    )
                )
            )
          )
      );
    }

    if (sections.length === 0) {
      return v_flex()
        .p(20)
        .items_center()
        .child(div().text_size(13).text_color(t.muted).child("No spaces match the active filter."));
    }
    return v_flex().gap(12).w_full().children(sections);
  }

  renderStatusView(t, model) {
    const cols = [
      { key: "blocked", title: "Needs You", color: statusColor(t, "blocked"), items: [] },
      { key: "working", title: "Working", color: statusColor(t, "working"), items: [] },
      { key: "done", title: "Done / Ready", color: statusColor(t, "done"), items: [] },
      { key: "idle", title: "Idle", color: statusColor(t, "idle"), items: [] },
    ];
    const bucketMap = { blocked: cols[0], error: cols[0], working: cols[1], done: cols[2], idle: cols[3], unknown: cols[3] };

    for (const repo of model.repos) {
      for (const card of repo.spaceCards) {
        if (!this.matchesFilter(card)) continue;
        if (card.lanes.length > 0) {
          for (const lane of card.lanes) {
            (bucketMap[lane.status] || cols[3]).items.push({ kind: "lane", lane, card });
          }
        } else {
          cols[3].items.push({ kind: "space", card });
        }
      }
    }

    return h_flex()
      .w_full()
      .gap(10)
      .items_start()
      .children(
        cols.map((col) =>
          v_flex()
            .id(`kcol-${col.key}`)
            .flex_1()
            .min_w(220)
            .bg(t.surface)
            .rounded(10)
            .border_1()
            .border_color(t.border)
            .p(10)
            .gap(8)
            .child(
              h_flex()
                .justify_between()
                .items_center()
                .pb(4)
                .border_b_1()
                .border_color(t.border)
                .child(
                  h_flex()
                    .items_center()
                    .gap(6)
                    .child(div().size(8).rounded(999).bg(col.color))
                    .child(div().text_size(12.5).font_semibold().text_color(t.foreground).child(col.title))
                )
                .child(this.pill(t, `kc-${col.key}`, String(col.items.length), col.color))
            )
            .when(col.items.length === 0, (el) =>
              el.child(div().text_size(11.5).text_color(t.dim).py(8).child("Empty"))
            )
            .children(
              col.items.map((item, idx) => {
                if (item.kind === "lane") {
                  return v_flex()
                    .gap(4)
                    .child(
                      h_flex()
                        .justify_between()
                        .items_center()
                        .px(2)
                        .child(div().text_size(10.5).text_color(t.muted).child(`${item.lane.repoAlias} · ${item.lane.spaceName}`))
                        .when(Boolean(item.lane.branch), (b) => b.child(div().text_size(10).text_color(t.dim).child(item.lane.branch)))
                    )
                    .child(this.renderLaneRow(t, item.lane, idx));
                }
                const c = item.card;
                return h_flex()
                  .id(`kspace-${c.space.id}`)
                  .px(8)
                  .py(6)
                  .rounded(6)
                  .bg(t.raised)
                  .border_1()
                  .border_color(t.border)
                  .justify_between()
                  .items_center()
                  .hover((s) => s.bg(t.hover))
                  .on_click(() => this.focusSpace(c.space.id))
                  .child(
                    v_flex()
                      .gap(1)
                      .min_w(0)
                      .child(div().text_size(12).font_medium().text_color(t.foreground).truncate().child(c.space.name))
                      .child(div().text_size(10.5).text_color(t.dim).truncate().child(c.repoAlias || c.branch || "Shell"))
                  )
                  .child(div().text_size(10.5).text_color(t.muted).child(`${c.tabs.length} tab(s)`));
              })
            )
        )
      );
  }

  renderRadarView(t, model) {
    const collisions = model.collisions;
    const prs = [];
    for (const r of model.repos) {
      if (r.key === "__other__") continue;
      for (const pr of r.prs ?? []) {
        prs.push({ repo: r.alias, repoKey: r.key, ...pr });
      }
    }
    prs.sort((a, b) => (a.priority ?? 3) - (b.priority ?? 3));

    return v_flex()
      .w_full()
      .gap(12)
      .child(
        v_flex()
          .w_full()
          .bg(t.surface)
          .rounded(10)
          .border_1()
          .border_color(collisions.length > 0 ? tintAlpha(statusColor(t, "blocked"), "66") : t.border)
          .p(12)
          .gap(8)
          .child(div().text_size(13.5).font_semibold().text_color(t.foreground).child(`Collision Radar (${collisions.length})`))
          .when(collisions.length === 0, (el) =>
            el.child(div().text_size(12).text_color(t.muted).child("No active cross-worktree overlaps detected."))
          )
          .children(
            collisions.map((col, idx) =>
              v_flex()
                .id(`rad-col-${idx}`)
                .bg(t.raised)
                .rounded(8)
                .border_1()
                .border_color(tintAlpha(statusColor(t, "blocked"), "66"))
                .p(10)
                .gap(4)
                .child(
                  h_flex()
                    .justify_between()
                    .items_center()
                    .child(div().text_size(12.5).font_semibold().text_color(statusColor(t, "blocked")).child(`${col.repo} · ${(col.branches ?? []).join(" <-> ")}`))
                    .child(this.pill(t, `rad-cnt-${idx}`, `${col.count} shared`, statusColor(t, "blocked")))
                )
                .child(
                  div()
                    .text_size(11)
                    .text_color(t.muted)
                    .child([...(col.zones ?? []), ...(col.files ?? [])].slice(0, 8).join(", "))
                )
            )
          )
      )
      .child(
        v_flex()
          .w_full()
          .bg(t.surface)
          .rounded(10)
          .border_1()
          .border_color(t.border)
          .p(12)
          .gap(8)
          .child(div().text_size(13.5).font_semibold().text_color(t.foreground).child(`Open Pull Requests (${prs.length})`))
          .when(prs.length === 0, (el) =>
            el.child(div().text_size(12).text_color(t.muted).child("No open PRs in local Ops cache."))
          )
          .children(
            prs.map((pr, idx) =>
              h_flex()
                .id(`rad-pr-${idx}`)
                .justify_between()
                .items_center()
                .gap(10)
                .px(10)
                .py(7)
                .rounded(6)
                .bg(t.raised)
                .border_1()
                .border_color(t.border)
                .hover((s) => s.bg(t.hover))
                .on_click(() =>
                  exec(
                    "bash",
                    [`${home()}/.config/herdr/plugins/herdr-ops/action-preview-link.sh`, `https://github.com/${pr.repoKey}/pull/${pr.number}`],
                    { timeout: 8000 }
                  )
                )
                .child(
                  h_flex()
                    .items_center()
                    .gap(8)
                    .min_w(0)
                    .child(this.pill(t, `rad-st-${idx}`, pr.status, prColor(t, pr)))
                    .child(div().text_size(12).font_semibold().text_color(t.foreground).flex_none().child(`${pr.repo} #${pr.number}`))
                    .child(div().text_size(12).text_color(t.muted).truncate().child(pr.title))
                )
                .child(
                  h_flex()
                    .items_center()
                    .gap(6)
                    .flex_none()
                    .when(pr.threads > 0 || pr.more_threads, (el) =>
                      el.child(this.pill(t, `rad-th-${idx}`, `${pr.threads}${pr.more_threads ? "+" : ""} threads`, statusColor(t, "working")))
                    )
                    .child(div().text_size(11).text_color(t.dim).child(pr.headRefName || ""))
                )
            )
          )
      );
  }

  render(_cx) {
    const t = theme();
    const model = this.buildModel();
    const body =
      this.viewMode === "status"
        ? this.renderStatusView(t, model)
        : this.viewMode === "radar"
          ? this.renderRadarView(t, model)
          : this.renderRepoView(t, model);

    return v_flex()
      .size_full()
      .bg(t.canvas ?? t.background)
      .p(16)
      .gap(12)
      .text_size(12)
      .child(this.renderHeader(t, model))
      .when(Boolean(this.error), (el) =>
        el.child(div().px(10).py(6).rounded(6).bg(tintAlpha(statusColor(t, "blocked"), "1f")).text_size(11.5).text_color(statusColor(t, "blocked")).child(`Ops cache warning: ${this.error} (showing live Herdr spaces)`))
      )
      .child(
        v_flex()
          .id("spaces-map-scroll")
          .flex_1()
          .min_h(0)
          .overflow_y_scrollbar()
          .mode("hover")
          .track_scroll(this.scroll)
          .pb(12)
          .child(body)
      );
  }
}
