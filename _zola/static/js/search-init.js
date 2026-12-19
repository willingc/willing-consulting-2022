// Pagefind search UI on /search/. Runs the query from ?q= (the navbar
// search box submits there).
var ui = new PagefindUI({ element: "#search", showSubResults: true, showImages: false });
var q = new URLSearchParams(window.location.search).get("q");
if (q) ui.triggerSearch(q);
