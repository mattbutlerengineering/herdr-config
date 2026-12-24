import { View, div } from "gpui-kit";
import { v_flex } from "gpui-base";
import { theme } from "herdr";

export default class OpsGithubLink extends View {
  render(_cx) {
    const t = theme();
    return v_flex()
      .size_full()
      .bg(t.surface)
      .p(8)
      .text_size(12)
      .child(div().text_color(t.muted).child("GitHub link handler active (ops-config.json filter)."));
  }
}
