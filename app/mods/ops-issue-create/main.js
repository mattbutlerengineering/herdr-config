import { View, div } from "gpui-kit";
import { v_flex, h_flex, InputState, Input, TextareaState, Textarea, ScrollHandle } from "gpui-base";
import { spaces, panes, exec, theme, home, props, closeOverlay, checking } from "herdr";

const FALLBACK_LABELS = ["enhancement", "bug", "documentation", "ready"];

function activeSpaceCwd() {
  const space = spaces().find((s) => s.active);
  if (!space) return "";
  const tabIds = new Set((space.tabs ?? []).map((t) => t.id));
  const allPanes = panes();
  const activeTab = (space.tabs ?? []).find((t) => t.active);
  const focusedPane = activeTab ? allPanes.find((p) => p.tab === activeTab.id && p.focused && p.cwd) : null;
  const firstPane = allPanes.find((p) => tabIds.has(p.tab) && p.cwd);
  return focusedPane?.cwd || firstPane?.cwd || space.folder || "";
}

function tintAlpha(hex, alphaHex) {
  if (typeof hex === "string" && /^#[0-9a-fA-F]{6}$/.test(hex)) return `${hex}${alphaHex}`;
  return hex;
}

export default class OpsIssueCreate extends View {
  init(_props, cx) {
    this.repos = [];
    this.repo = String(props()?.repo || "");
    this.title = "";
    this.body = "";
    this.availableLabels = [...FALLBACK_LABELS];
    this.selectedLabels = ["enhancement"];
    this.confirming = false;
    this.submitting = false;
    this.loadingLabels = false;
    this.error = "";
    this.created = null;
    this.titleFocused = true;
    this.bodyFocused = false;
    this.scroll = ScrollHandle.new();
    this.handle = cx.focus_handle();

    this.titleInput = InputState.new({ placeholder: "Short, descriptive issue title" });
    this.titleInput.on("change", (_e, cx) => {
      this.title = this.titleInput.value();
      this.error = "";
      cx.notify();
    });
    this.titleInput.on("submit", (_e, cx) => {
      this.beginReview(cx);
    });
    this.titleInput.on("focus", (_e, cx) => {
      this.titleFocused = true;
      cx.notify();
    });
    this.titleInput.on("blur", (_e, cx) => {
      this.titleFocused = false;
      cx.notify();
    });

    this.bodyInput = TextareaState.new({
      placeholder: "Context, reproduction steps, or acceptance criteria (optional)",
      rows: 6,
    });
    this.bodyInput.on("change", (_e, cx) => {
      this.body = this.bodyInput.value();
      cx.notify();
    });
    this.bodyInput.on("focus", (_e, cx) => {
      this.bodyFocused = true;
      cx.notify();
    });
    this.bodyInput.on("blur", (_e, cx) => {
      this.bodyFocused = false;
      cx.notify();
    });

    if (!checking()) {
      this.titleInput.focus();
      this.loadRepos(cx);
    }
  }

  scriptPath() {
    return `${home()}/.config/herdr/scripts/ops_issue_create.py`;
  }

  loadRepos(cx) {
    const cwd = activeSpaceCwd();
    cx.spawn(async (cx) => {
      try {
        const args = ["-B", this.scriptPath(), "--repos-json"];
        if (cwd) args.push(cwd);
        const res = await exec("python3", args, { timeout: 4000 });
        if (res.stdout && res.stdout.trim()) {
          const data = JSON.parse(res.stdout);
          this.repos = Array.isArray(data.repos) ? data.repos : [];
          if (Array.isArray(data.default_labels) && data.default_labels.length > 0) {
            this.availableLabels = data.default_labels;
          }
          if (!this.repo && data.default_repo) {
            this.repo = data.default_repo;
          }
        }
      } catch (err) {
        this.error = `Failed to load ops-config repos: ${String(err?.message || err)}`;
      }
      cx.notify();
    });
  }

  loadLabels(cx) {
    if (!this.repo || this.loadingLabels) return;
    this.loadingLabels = true;
    this.error = "";
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const res = await exec("python3", ["-B", this.scriptPath(), "--labels-json", this.repo], { timeout: 10000 });
        if (res.stdout && res.stdout.trim()) {
          const data = JSON.parse(res.stdout);
          const names = (data.labels ?? []).map((l) => l.name).filter(Boolean);
          if (names.length > 0) this.availableLabels = names;
        }
      } catch (err) {
        this.error = `Could not fetch labels: ${String(err?.message || err)}`;
      } finally {
        this.loadingLabels = false;
      }
      cx.notify();
    });
  }

  toggleLabel(name) {
    if (this.selectedLabels.includes(name)) {
      this.selectedLabels = this.selectedLabels.filter((l) => l !== name);
    } else {
      this.selectedLabels = [...this.selectedLabels, name];
    }
  }

  beginReview(cx) {
    if (!this.repo.trim()) {
      this.error = "Select a repository first.";
      cx.notify();
      return;
    }
    if (!this.title.trim()) {
      this.error = "Issue title is required.";
      cx.notify();
      return;
    }
    this.error = "";
    this.confirming = true;
    cx.notify();
  }

  submitCreate(cx) {
    if (this.submitting) return;
    this.submitting = true;
    this.error = "";
    cx.notify();
    const payload = JSON.stringify({
      repo: this.repo,
      title: this.title,
      body: this.body,
      labels: this.selectedLabels,
    });
    cx.spawn(async (cx) => {
      try {
        const res = await exec("python3", ["-B", this.scriptPath(), "--create-json-arg", payload], { timeout: 25000 });
        const raw = (res.stdout || "").trim();
        const data = raw ? JSON.parse(raw) : { ok: false, error: res.stderr || "Unknown error" };
        if (data.ok) {
          this.created = data;
          this.confirming = false;
        } else {
          this.error = data.error || "Failed to create issue.";
          this.confirming = false;
        }
      } catch (err) {
        this.error = String(err?.message || err);
        this.confirming = false;
      } finally {
        this.submitting = false;
      }
      cx.notify();
    });
  }

  openCreated() {
    if (!this.created?.url) return;
    exec("bash", [`${home()}/.config/herdr/plugins/herdr-ops/action-preview-link.sh`, this.created.url], { timeout: 8000 });
  }

  resetForm() {
    this.title = "";
    this.body = "";
    this.titleInput.set_value("");
    this.bodyInput.set_value("");
    this.created = null;
    this.confirming = false;
    this.error = "";
    this.titleInput.focus();
  }

  close() {
    const id = props()?.overlay;
    if (id) closeOverlay(id);
  }

  onKey(e, cx) {
    if (e.key === "escape") {
      if (this.confirming) {
        this.confirming = false;
        cx.notify();
      } else {
        this.close();
      }
      cx.stop_propagation();
    }
  }

  chip(t, id, label, active, onClick) {
    return div()
      .id(id)
      .flex_none()
      .px(8)
      .py(3)
      .rounded(999)
      .border_1()
      .border_color(active ? t.accent : t.border)
      .bg(active ? tintAlpha(t.accent, "24") : t.raised)
      .text_size(11.5)
      .text_color(active ? t.accent : t.foreground)
      .cursor_pointer()
      .hover((s) => s.bg(t.hover))
      .on_click(onClick)
      .child(label);
  }

  btn(t, id, label, primary, onClick) {
    return h_flex()
      .id(id)
      .h(32)
      .px(12)
      .items_center()
      .rounded(7)
      .border_1()
      .border_color(primary ? t.solid ?? t.accent : t.border)
      .bg(primary ? t.solid ?? t.accent : t.raised)
      .text_size(12)
      .font_medium()
      .text_color(primary ? t.solid_foreground ?? t.background : t.foreground)
      .cursor_pointer()
      .hover((s) => s.opacity(0.88))
      .on_click(onClick)
      .child(label);
  }

  render(_cx) {
    const t = theme();
    const okColor = t.done ?? t.ansi2 ?? t.accent;
    const errColor = t.blocked ?? t.ansi1 ?? t.accent;

    return v_flex()
      .id("ops-issue-create")
      .track_focus(this.handle)
      .on_key_down((e, cx) => this.onKey(e, cx))
      .size_full()
      .min_h(0)
      .p(16)
      .gap(10)
      .bg(t.popover ?? t.surface)
      .text_color(t.foreground)
      .child(
        h_flex()
          .justify_between()
          .items_center()
          .child(div().text_size(14.5).font_semibold().child("CREATE GITHUB ISSUE"))
          .child(
            div()
              .id("ic-close")
              .px(7)
              .py(2)
              .rounded(5)
              .text_size(11)
              .text_color(t.dim)
              .cursor_pointer()
              .hover((s) => s.bg(t.hover))
              .on_click(() => this.close())
              .child("Esc")
          )
      )
      .when(Boolean(this.error), (el) =>
        el.child(
          div()
            .px(10)
            .py(6)
            .rounded(6)
            .bg(tintAlpha(errColor, "1f"))
            .text_size(11.5)
            .text_color(errColor)
            .child(this.error)
        )
      )
      .when(Boolean(this.created), (el) =>
        el.child(
          v_flex()
            .gap(12)
            .p(12)
            .rounded(8)
            .bg(tintAlpha(okColor, "18"))
            .border_1()
            .border_color(tintAlpha(okColor, "55"))
            .child(
              div()
                .text_size(13)
                .font_semibold()
                .text_color(okColor)
                .child(`Created ${this.created.repo} #${this.created.number ?? ""}`)
            )
            .child(div().text_size(12).text_color(t.foreground).child(this.created.title))
            .child(div().text_size(11.5).text_color(t.muted).child(this.created.url))
            .child(
              h_flex()
                .gap(8)
                .justify_end()
                .child(this.btn(t, "ic-new", "New Issue", false, () => this.resetForm()))
                .child(this.btn(t, "ic-open", "Open Issue", false, () => this.openCreated()))
                .child(this.btn(t, "ic-done", "Done", true, () => this.close()))
            )
        )
      )
      .when(!this.created, (el) =>
        el
          .child(
            v_flex()
              .flex_1()
              .min_h(0)
              .gap(10)
              .overflow_y_scrollbar()
              .mode("hover")
              .track_scroll(this.scroll)
              .child(
                v_flex()
                  .gap(5)
                  .child(div().text_size(11.5).text_color(t.dim).child("Repository"))
                  .when(this.repos.length > 0, (rEl) =>
                    rEl.child(
                      h_flex()
                        .gap(6)
                        .flex_wrap()
                        .children(
                          this.repos.map((r) =>
                            this.chip(t, `repo-${r.key}`, r.alias, this.repo === r.key, (_e, cx) => {
                              this.repo = r.key;
                              this.confirming = false;
                              cx.notify();
                            })
                          )
                        )
                    )
                  )
                  .when(this.repos.length === 0, (rEl) =>
                    rEl.child(div().text_size(11.5).text_color(t.muted).child("No repositories configured in ops-config.json"))
                  )
              )
              .child(
                v_flex()
                  .gap(5)
                  .child(div().text_size(11.5).text_color(t.dim).child("Title"))
                  .child(
                    Input.new(this.titleInput)
                      .h(36)
                      .px(10)
                      .rounded(8)
                      .border_1()
                      .border_color(this.titleFocused ? t.accent : t.input ?? t.border)
                      .bg(t.background)
                      .text_size(12.5)
                      .text_color(t.foreground)
                  )
              )
              .child(
                v_flex()
                  .gap(5)
                  .child(div().text_size(11.5).text_color(t.dim).child("Body (optional)"))
                  .child(
                    Textarea.new(this.bodyInput)
                      .px(10)
                      .py(8)
                      .rounded(8)
                      .border_1()
                      .border_color(this.bodyFocused ? t.accent : t.input ?? t.border)
                      .bg(t.background)
                      .text_size(12)
                      .text_color(t.foreground)
                  )
              )
              .child(
                v_flex()
                  .gap(5)
                  .child(
                    h_flex()
                      .justify_between()
                      .items_center()
                      .child(div().text_size(11.5).text_color(t.dim).child("Labels"))
                      .child(
                        div()
                          .id("ic-load-labels")
                          .text_size(11)
                          .text_color(t.accent)
                          .cursor_pointer()
                          .on_click((_e, cx) => this.loadLabels(cx))
                          .child(this.loadingLabels ? "Loading…" : "Load Repo Labels")
                      )
                  )
                  .child(
                    h_flex()
                      .gap(6)
                      .flex_wrap()
                      .children(
                        this.availableLabels.map((lbl) =>
                          this.chip(t, `lbl-${lbl}`, lbl, this.selectedLabels.includes(lbl), (_e, cx) => {
                            this.toggleLabel(lbl);
                            cx.notify();
                          })
                        )
                      )
                  )
              )
              .when(this.confirming, (cEl) =>
                cEl.child(
                  v_flex()
                    .p(10)
                    .gap(4)
                    .rounded(8)
                    .bg(tintAlpha(t.accent, "18"))
                    .border_1()
                    .border_color(tintAlpha(t.accent, "66"))
                    .child(div().text_size(12).font_semibold().text_color(t.accent).child(`Confirm creating issue in ${this.repo}?`))
                    .child(div().text_size(12).text_color(t.foreground).child(this.title))
                    .child(
                      div()
                        .text_size(11)
                        .text_color(t.muted)
                        .child(`Labels: ${this.selectedLabels.length > 0 ? this.selectedLabels.join(", ") : "(none)"}`)
                    )
                )
              )
          )
          .child(
            h_flex()
              .pt(6)
              .gap(8)
              .justify_end()
              .when(!this.confirming, (fEl) =>
                fEl
                  .child(this.btn(t, "ic-cancel", "Cancel", false, () => this.close()))
                  .child(this.btn(t, "ic-review", "Review & Create", true, (_e, cx) => this.beginReview(cx)))
              )
              .when(this.confirming, (fEl) =>
                fEl
                  .child(this.btn(t, "ic-edit", "Edit", false, (_e, cx) => {
                    this.confirming = false;
                    cx.notify();
                  }))
                  .child(this.btn(t, "ic-confirm", this.submitting ? "Creating…" : "Confirm Create", true, (_e, cx) => this.submitCreate(cx)))
              )
          )
      );
  }
}
