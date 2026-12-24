import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, theme, home, props, closeOverlay, checking } from "herdr";

export default class OpsBriefing extends View {
  init(_props, cx) {
    this.summary = null;
    this.status = "";
    if (!checking()) {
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
          this.status = "";
        }
      } catch (err) {
        this.status = `Failed to load briefing: ${String(err?.message || err)}`;
      }
      cx.notify();
    });
  }

  markCaughtUp(cx) {
    cx.spawn(async (cx) => {
      try {
        const script = `${home()}/.config/herdr/scripts/ops_briefing.py`;
        await exec("python3", ["-B", script, "--ack"], { timeout: 4000 });
        this.status = "Marked caught up";
        this.refresh(cx);
      } catch (err) {
        this.status = `Ack failed: ${String(err?.message || err)}`;
        cx.notify();
      }
    });
  }

  render(_cx) {
    const t = theme();
    const s = this.summary;
    const top = s?.top ?? [];
    const timeline = s?.timeline ?? [];

    return v_flex()
      .size_full()
      .bg(t.surface)
      .p(12)
      .gap(8)
      .text_size(13)
      .child(
        h_flex()
          .justify_between()
          .items_center()
          .child(div().font_semibold().text_color(t.foreground).child(s?.header ?? "Return-to-Desk Catch-Up Briefing"))
          .child(
            h_flex()
              .gap(6)
              .child(
                div()
                  .id("ack-briefing")
                  .px(8)
                  .py(3)
                  .rounded(4)
                  .bg(t.raised)
                  .text_color(t.accent)
                  .on_click((_ev, cx) => this.markCaughtUp(cx))
                  .child("Mark caught up")
              )
              .child(
                div()
                  .id("close-briefing")
                  .px(8)
                  .py(3)
                  .rounded(4)
                  .bg(t.raised)
                  .text_color(t.muted)
                  .on_click(() => {
                    const id = props()?.overlay;
                    if (id) closeOverlay(id);
                  })
                  .child("Close")
              )
          )
      )
      .when(Boolean(this.status), (el) =>
        el.child(div().text_color(t.muted).child(this.status))
      )
      .when(top.length > 0, (el) =>
        el
          .child(div().font_semibold().text_color(t.muted).child("Top actions"))
          .children(
            top.map((item, idx) =>
              div()
                .id(`brief-top-${idx}`)
                .px(8)
                .py(3)
                .rounded(4)
                .bg(t.raised)
                .text_color(t.foreground)
                .child(String(item.label || ""))
            )
          )
      )
      .child(div().font_semibold().text_color(t.muted).child("Timeline"))
      .when(timeline.length === 0, (el) =>
        el.child(div().text_color(t.muted).child("No transitions recorded since last catch-up."))
      )
      .children(
        timeline.slice(0, 20).map((ev, idx) => {
          const arrow = ev.from ? `${ev.from} -> ${ev.to}` : String(ev.to || "");
          const flaps = ev.flaps > 1 ? ` (${ev.flaps}x)` : "";
          return div()
            .id(`brief-ev-${idx}`)
            .text_color(t.foreground)
            .child(`${ev.label} · ${arrow}${flaps}`);
        })
      );
  }
}
