import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, theme, home, openOverlay, checking } from "herdr";

export default class OpsInbox extends View {
  init(_props, cx) {
    this.summary = null;
    this.error = "";
    if (!checking()) {
      cx.timer.every(5000, (cx) => this.refresh(cx));
      this.refresh(cx);
    }
  }

  refresh(cx) {
    cx.spawn(async (cx) => {
      try {
        const script = `${home()}/.config/herdr/scripts/ops_briefing.py`;
        const res = await exec("python3", ["-B", script, "--summary-json"], { timeout: 4000 });
        if (res.stdout && res.stdout.trim()) {
          this.summary = JSON.parse(res.stdout);
          this.error = "";
        }
      } catch (err) {
        this.error = String(err?.message || err);
      }
      cx.notify();
    });
  }

  openBriefing() {
    openOverlay({ mod: "ops-briefing", kind: "dialog", title: "Catch-Up Briefing" });
  }

  render(_cx) {
    const t = theme();
    const s = this.summary;
    const collisions = s?.collisions ?? [];
    const counts = s?.counts ?? { finished: 0, blocked: 0, ready: 0, ci_regressed: 0 };
    const top = s?.top ?? [];

    return v_flex()
      .size_full()
      .bg(t.surface)
      .p(10)
      .gap(6)
      .text_size(12)
      .child(
        h_flex()
          .justify_between()
          .items_center()
          .child(div().font_semibold().text_color(t.foreground).child("HERDR OPS INBOX"))
          .child(
            div()
              .id("open-briefing")
              .px(6)
              .py(2)
              .rounded(4)
              .bg(t.raised)
              .text_color(t.accent)
              .on_click(() => this.openBriefing())
              .child(s?.should_banner ? "Briefing *" : "Briefing")
          )
      )
      .when(Boolean(this.error), (el) =>
        el.child(div().text_color(t.danger ?? t.muted).child(`Cache unavailable: ${this.error}`))
      )
      .when(!s && !this.error, (el) =>
        el.child(div().text_color(t.muted).child("Waiting for local ops snapshot…"))
      )
      .when(Boolean(s), (el) =>
        el
          .child(
            h_flex()
              .gap(8)
              .child(div().text_color(counts.blocked ? t.danger ?? t.accent : t.muted).child(`${counts.blocked} blocked`))
              .child(div().text_color(counts.ci_regressed ? t.danger ?? t.accent : t.muted).child(`${counts.ci_regressed} CI`))
              .child(div().text_color(t.muted).child(`${counts.ready} ready`))
              .child(div().text_color(t.muted).child(`${counts.finished} done`))
          )
          .when(collisions.length > 0, (colEl) =>
            colEl.child(
              div()
                .px(6)
                .py(3)
                .rounded(4)
                .bg(t.raised)
                .text_color(t.danger ?? t.accent)
                .child(`Overlap radar: ${collisions.length} collision(s)`)
            )
          )
          .children(
            top.slice(0, 5).map((item, idx) =>
              div()
                .id(`ops-top-${idx}`)
                .px(6)
                .py(3)
                .rounded(4)
                .bg(t.raised)
                .text_color(t.foreground)
                .child(String(item.label || ""))
            )
          )
      );
  }
}
