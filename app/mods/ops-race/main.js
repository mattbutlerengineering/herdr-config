import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, theme, home, props, closeOverlay, checking } from "herdr";

export default class OpsRace extends View {
  init(_props, cx) {
    this.output = "Loading...";
    this.confirming = false;
    this.busy = false;
    this.handle = cx.focus_handle();
    if (!checking()) this.run(cx, []);
  }

  script() {
    return `${home()}/.config/herdr/scripts/ops_race_cli.py`;
  }

  // Runs one control command (if any), then re-reads the local status.
  run(cx, args) {
    if (this.busy) return;
    this.busy = true;
    this.confirming = false;
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        let note = "";
        if (args.length) {
          const res = await exec("python3", ["-B", this.script(), ...args], { timeout: 60000 });
          note = `${(res.stdout || res.stderr || "").trim()}\n\n`;
        }
        const status = await exec("python3", ["-B", this.script(), "status"], { timeout: 8000 });
        this.output = note + (status.stdout || status.stderr || "").trim();
      } catch (err) {
        this.output = String(err?.message || err);
      } finally {
        this.busy = false;
      }
      cx.notify();
    });
  }

  close() {
    const id = props()?.overlay;
    if (id) closeOverlay(id);
  }

  btn(t, id, label, primary, onClick) {
    return h_flex()
      .id(id)
      .h(32)
      .px(12)
      .items_center()
      .rounded(7)
      .border_1()
      .border_color(primary ? t.accent : t.border)
      .bg(primary ? t.accent : t.raised)
      .text_color(primary ? t.background : t.foreground)
      .text_size(12)
      .cursor_pointer()
      .on_click(onClick)
      .child(label);
  }

  render(_cx) {
    const t = theme();
    const start = this.confirming
      ? this.btn(t, "race-confirm", "Confirm: run unattended", true, (_e, cx) => this.run(cx, ["start", "--yes"]))
      : this.btn(t, "race-start", "Start race", true, (_e, cx) => {
          this.confirming = true;
          cx.notify();
        });

    return v_flex()
      .id("ops-race")
      .track_focus(this.handle)
      .on_key_down((e) => e.key === "escape" && this.close())
      .size_full()
      .p(16)
      .gap(10)
      .bg(t.popover ?? t.surface)
      .text_color(t.foreground)
      .child(div().text_size(14.5).font_semibold().child("AUTONOMOUS RACE"))
      .child(div().flex_1().min_h(0).text_size(12).child(this.busy ? "Working..." : this.output))
      .when(this.confirming, (el) =>
        el.child(
          div()
            .text_size(11.5)
            .text_color(t.muted)
            .child("Agents will claim issues, open pull requests and run merge jobs without asking.")
        )
      )
      .child(
        h_flex()
          .gap(8)
          .justify_end()
          .child(this.btn(t, "race-refresh", "Refresh", false, (_e, cx) => this.run(cx, [])))
          .child(this.btn(t, "race-drain", "Stop", false, (_e, cx) => this.run(cx, ["stop"])))
          .child(this.btn(t, "race-kill", "Stop now", false, (_e, cx) => this.run(cx, ["stop", "--now"])))
          .child(start)
      );
  }
}
