// Image lightbox, like Quarto's `lightbox: true`: every image in the page
// content opens full size. Figures (the figure component) already link to
// the original; other images get a link added here. Loaded (deferred, after
// glightbox.min.js) only on pages whose content has images.
document.querySelectorAll(".content img").forEach(function (img) {
  if (img.closest("a")) return;
  var a = document.createElement("a");
  a.href = img.currentSrc || img.src;
  a.className = "glightbox";
  a.setAttribute("data-gallery", "page");
  img.parentNode.insertBefore(a, img);
  a.appendChild(img);
});
document.querySelectorAll(".content figure > a[href]").forEach(function (a) {
  a.classList.add("glightbox");
  if (!a.dataset.gallery) a.setAttribute("data-gallery", "page");
  var cap = a.parentNode.querySelector("figcaption");
  if (cap) a.setAttribute("data-description", cap.textContent);
});
GLightbox({ selector: ".glightbox", loop: false, closeEffect: "zoom", openEffect: "zoom" });
