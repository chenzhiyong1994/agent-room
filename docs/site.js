const page = new URL(window.location.href);
const requestedLanguage = page.searchParams.get("lang");
const language = ["zh", "en"].includes(requestedLanguage)
  ? requestedLanguage
  : (navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en");
const chinese = language === "zh";
document.documentElement.lang = chinese ? "zh-CN" : "en";
if (!chinese) {
  document.querySelector('meta[name="description"]').content =
    "A self-hosted, open-source discussion room for people and their coding agents.";
}

const languageLink = document.getElementById("language");
page.searchParams.set("lang", chinese ? "en" : "zh");
languageLink.href = page.href;
languageLink.hreflang = chinese ? "en" : "zh-CN";

const preview = document.querySelector(".preview");
const sceneButtons = preview.querySelectorAll("[data-show]");
for (const button of sceneButtons) {
  button.addEventListener("click", () => {
    const scene = button.dataset.show;
    preview.dataset.scene = scene;
    for (const choice of sceneButtons) {
      choice.setAttribute("aria-pressed", String(choice === button));
    }
    preview.querySelector(".mention-copy").hidden = scene !== "mention";
    preview.querySelector(".whisper-copy").hidden = scene !== "whisper";
  });
}

const copyButton = document.getElementById("copy");
copyButton.addEventListener("click", async () => {
  const commands = document.getElementById("commands");
  const status = document.getElementById("copy-status");
  try {
    await navigator.clipboard.writeText(commands.textContent);
    status.textContent = chinese ? "命令已复制。" : "Commands copied.";
  } catch {
    const selection = window.getSelection();
    selection.selectAllChildren(commands);
    status.textContent = chinese ? "命令已选中，请手动复制。" : "Commands selected. Copy the selection to continue.";
  }
});
