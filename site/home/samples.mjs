// Files are relative to this folder. Set width and height so the image can load lazily.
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
    image.decoding = "async";
    const source = new URL(sample.file, import.meta.url);
    if (Number.isInteger(sample.width) && sample.width > 0 &&
        Number.isInteger(sample.height) && sample.height > 0) {
      image.width = sample.width;
      image.height = sample.height;
      image.loading = "lazy";
      image.src = source;
    } else {
      // Older entries have just a caption. Read their size before showing the image.
      image.src = source;
      try {
        await image.decode();
      } catch {
        continue;
      }
      image.width = image.naturalWidth;
      image.height = image.naturalHeight;
      image.loading = "lazy";
    }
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
