// Render <pre class="mermaid"> diagrams. Loaded (deferred, after
// mermaid.min.js) only on pages with extra.mermaid = true.
mermaid.initialize({ startOnLoad: false, theme: "neutral" });
mermaid.run({ querySelector: "pre.mermaid" });
