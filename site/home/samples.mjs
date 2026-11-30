// Each entry uses { file, alt, size }. Files are relative to this folder.
const gallery = document.querySelector("#home-samples");

async function showSamples() {
  const response = await fetch(new URL("./samples.json", import.meta.url));
  if (!response.ok) return;
  const samples = await response.json();
  if (!Array.isArray(samples)) return;

  const figures = document.createDocumentFragment();
  for (const sample of samples) {
    if (!sample || typeof sample.file !== "string" ||
        !/^(?:[\w-]+\/)*[\w-][\w.-]*\.(?:avif|gif|jpe?g|png|webp)$/i.test(sample.file) ||
        typeof sample.alt !== "string" || !sample.alt.trim() ||
        typeof sample.size !== "string" || !sample.size.trim()) continue;

    const figure = document.createElement("figure");
    const image = document.createElement("img");
    image.alt = sample.alt;
    image.loading = "lazy";
    image.decoding = "async";
    image.src = new URL(sample.file, import.meta.url);
    const caption = document.createElement("figcaption");
    caption.textContent = sample.size;
    figure.append(image, caption);
    figures.append(figure);
  }

  if (!figures.childElementCount) return;
  gallery.querySelector(".home-gallery").append(figures);
  gallery.hidden = false;
}

showSamples().catch(() => {
  // A missing or unreadable list leaves the gallery hidden.
});
