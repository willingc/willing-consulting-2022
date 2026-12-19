// Runs the query from ?q= on /search/ (the navbar search box submits there).
// Loaded as a module after pagefind-component-ui.js, so PagefindComponents
// is defined; getInstance creates the shared "default" instance if needed.
const q = new URLSearchParams(window.location.search).get("q");
if (q) {
  window.PagefindComponents.getInstanceManager().getInstance("default").triggerSearch(q);
}
